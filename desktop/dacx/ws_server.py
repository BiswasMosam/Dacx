"""
Async WebSocket server running in a daemon thread.
Handles pairing (6-digit code) then routes commands to registered callbacks.
"""

import asyncio
import json
import secrets
import socket
import threading
import uuid
from typing import Callable, Optional

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed


class WsServer:
    def __init__(self, port: int = 9876, host: str = "0.0.0.0"):
        # Port 0 asks the system for any free port (the tests do, on
        # 127.0.0.1); self.port holds the real one once the server is up.
        self.port = port
        self.host = host
        self.pairing_code: str = self._gen_code()
        self._clients: dict[str, dict] = {}   # id → {ws, name, ip}
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._stopping: Optional[asyncio.Future] = None

        # Callbacks — set from main.py before start_background()
        self.on_command:    Optional[Callable] = None
        self.on_connect:    Optional[Callable] = None
        self.on_disconnect: Optional[Callable] = None

    # ── Public helpers ────────────────────────────────────────────────────────

    @staticmethod
    def _gen_code() -> str:
        return str(secrets.randbelow(900_000) + 100_000)

    @staticmethod
    def _local_ip() -> str:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "127.0.0.1"

    def get_info(self) -> dict:
        return {"ip": self._local_ip(), "port": self.port, "code": self.pairing_code}

    def get_clients(self) -> list:
        return [
            {"id": c["id"], "name": c["name"], "ip": c["ip"]}
            for c in self._clients.values()
        ]

    def refresh_code(self) -> str:
        self.pairing_code = self._gen_code()
        return self.pairing_code

    # ── Broadcast to all connected clients ───────────────────────────────────

    def broadcast(self, msg: dict):
        if not self._loop:
            return
        data = json.dumps(msg)

        async def _send():
            dead = []
            for cid, c in list(self._clients.items()):
                ws: ServerConnection = c["ws"]
                try:
                    await ws.send(data)
                except Exception:
                    dead.append(cid)
            for cid in dead:
                self._clients.pop(cid, None)

        asyncio.run_coroutine_threadsafe(_send(), self._loop)

    # ── Connection handler ────────────────────────────────────────────────────

    async def _handle(self, ws: ServerConnection):
        ip = ws.remote_address[0] if ws.remote_address else "unknown"
        client_id: Optional[str] = None
        authed = False

        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    await ws.send(json.dumps({"type": "error", "message": "bad_json"}))
                    continue

                # ── Pairing handshake ─────────────────────────────────────
                if not authed:
                    if msg.get("type") != "auth" or msg.get("code") != self.pairing_code:
                        await ws.send(json.dumps({"type": "auth_fail", "reason": "wrong_code"}))
                        break

                    client_id = str(uuid.uuid4())
                    authed = True
                    info = {"id": client_id, "name": msg.get("name", "Mobile"), "ip": ip}
                    self._clients[client_id] = {**info, "ws": ws}
                    await ws.send(json.dumps({
                        "type": "auth_ok", "clientId": client_id, "host": socket.gethostname(),
                    }))

                    if self.on_connect:
                        threading.Thread(
                            target=self.on_connect, args=(info,), daemon=True
                        ).start()
                    continue

                # ── Authenticated command ─────────────────────────────────
                # The client's "id" is echoed so it can match replies to requests.
                if self.on_command:
                    loop = asyncio.get_running_loop()
                    req_id = msg.get("id")
                    try:
                        result = await loop.run_in_executor(None, self.on_command, msg)
                        await ws.send(json.dumps({"type": "result", **(result or {}), "id": req_id}))
                    except Exception as e:
                        await ws.send(json.dumps({"type": "error", "message": str(e), "id": req_id}))

        except ConnectionClosed:
            pass
        finally:
            if client_id:
                self._clients.pop(client_id, None)
                if self.on_disconnect:
                    threading.Thread(
                        target=self.on_disconnect, args=(client_id,), daemon=True
                    ).start()

    # ── Server lifecycle ──────────────────────────────────────────────────────

    async def _serve(self):
        async with serve(self._handle, self.host, self.port) as server:
            self.port = server.sockets[0].getsockname()[1]
            self._stopping = asyncio.get_running_loop().create_future()
            self._ready.set()
            print(f"[Dacx] WS server on {self._local_ip()}:{self.port}  code={self.pairing_code}")
            await self._stopping

    def start_background(self):
        def _run():
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            try:
                self._loop.run_until_complete(self._serve())
            finally:
                self._loop.close()

        self._thread = threading.Thread(target=_run, daemon=True, name="dacx-ws")
        self._thread.start()

    def wait_ready(self, timeout: float = 5.0) -> bool:
        """True once the server is listening (and self.port is the real one)."""
        return self._ready.wait(timeout)

    def stop(self, timeout: float = 5.0):
        """Closes the server and every connection, and waits for its thread.
        The app never calls this (the server lives as long as the process);
        the tests do, so their ports and threads don't pile up."""
        if self._loop and self._stopping:
            self._loop.call_soon_threadsafe(
                lambda: self._stopping.done() or self._stopping.set_result(None)
            )
        if self._thread:
            self._thread.join(timeout)
