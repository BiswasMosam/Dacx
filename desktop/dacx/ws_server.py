"""
Async WebSocket server running in a daemon thread.
Signs a phone in (its key, or the 6-digit code), then routes commands to
registered callbacks. Beside it, on the same port number over UDP, it tells a
phone that is looking for it where it is. Both are described in
docs/protocol.md.
"""

import asyncio
import contextlib
import json
import socket
import threading
import uuid
from typing import Callable, Optional

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from . import pairing as pairing_rules
from .pairing import Pairing, tidy_name

# 1 was the code alone, every time (Dacx Mobile 0.2.0, which sends no "v").
# 2: the code once, then a key per phone; a phone can look for its PC.
PROTOCOL = 2


class _Finder(asyncio.DatagramProtocol):
    """Answers a phone that broadcasts {"type": "find"} on the network."""

    def __init__(self, answer: Callable[[bytes], Optional[bytes]]):
        self._answer = answer
        self._transport: Optional[asyncio.DatagramTransport] = None

    def connection_made(self, transport):
        self._transport = transport

    def datagram_received(self, data, addr):
        reply = self._answer(data)
        if reply and self._transport:
            self._transport.sendto(reply, addr)

    def error_received(self, exc):
        # An answer to a phone that stopped listening comes back as "port
        # unreachable". Python's Windows loop swallows that one and keeps
        # listening (tests/test_find.py); nothing else is expected here.
        pass


class WsServer:
    def __init__(self, port: int = 9876, host: str = "0.0.0.0",
                 pairing: Optional[Pairing] = None):
        # Port 0 asks the system for any free port (the tests do, on
        # 127.0.0.1); self.port holds the real one once the server is up.
        self.port = port
        self.host = host
        self.find_port: Optional[int] = None   # UDP, the same number as port
        self.pairing = pairing or Pairing(None)
        self._clients: dict[str, dict] = {}   # id → {ws, name, ip, phone}
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._stopping: Optional[asyncio.Future] = None

        # Callbacks — set from main.py before start_background()
        self.on_command:    Optional[Callable] = None
        # The name of the queue a command waits in, or None to start at once
        # (router.py). Without it a phone's commands run one after another.
        self.queue_of:      Optional[Callable] = None
        self.on_connect:    Optional[Callable] = None
        self.on_disconnect: Optional[Callable] = None
        self.on_gone: Optional[Callable] = None      # the PC half's own; the window has on_disconnect
        # After each command that worked: (the phone, the message, the
        # reply). The PC window shows a phone's presses on its deck.
        self.on_activity:   Optional[Callable] = None

    # ── Public helpers ────────────────────────────────────────────────────────

    @property
    def pairing_code(self) -> str:
        return self.pairing.code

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
        """Who is connected now. "phone" is the paired phone's id, or None for
        a phone from before keys."""
        return [
            {"id": c["id"], "name": c["name"], "ip": c["ip"], "phone": c["phone"]}
            for c in list(self._clients.values())
        ]

    def forget_phone(self, phone_id: str) -> bool:
        """Its key stops working, and its open connection is closed, so the
        phone finds out at once and asks for the code again."""
        forgotten = self.pairing.forget(phone_id)
        if self._loop:
            for c in list(self._clients.values()):
                if c["phone"] == phone_id:
                    asyncio.run_coroutine_threadsafe(c["ws"].close(), self._loop)
        return forgotten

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

    # ── Sign-in ───────────────────────────────────────────────────────────────

    def _sign_in(self, msg: dict, client_id: str) -> tuple[dict, Optional[str]]:
        """The reply to a phone's first message, and the paired phone's id
        when it signed in with a key or was just given one."""
        if msg.get("type") != "auth":
            return {"type": "auth_fail", "reason": "wrong_code"}, None
        ok = {"type": "auth_ok", "clientId": client_id, "host": socket.gethostname(),
              "v": PROTOCOL, "pc": self.pairing.pc_id}

        if "key" in msg:
            phone = self.pairing.check_key(msg.get("key"))
            if phone is None:
                # Forgotten on this PC, or its phones.json was lost.
                return {"type": "auth_fail", "reason": "unknown_phone"}, None
            return ok, phone["id"]

        verdict, wait = self.pairing.check_code(msg.get("code"))
        if verdict == pairing_rules.LOCKED:
            return {"type": "auth_fail", "reason": "locked", "retryAfter": wait}, None
        if verdict != pairing_rules.OK:
            return {"type": "auth_fail", "reason": "wrong_code"}, None

        version = msg.get("v")
        if isinstance(version, int) and version >= 2:
            phone_id, key = self.pairing.add_phone(msg.get("name"))
            return {**ok, "key": key}, phone_id
        # Dacx Mobile 0.2.0 knows no keys and reconnects with the code, so its
        # pairing leaves the code as it is. The code still changes at a restart,
        # as it always did, and now also when another phone pairs or a lock starts.
        return ok, None

    # ── Being found ───────────────────────────────────────────────────────────

    def _answer_find(self, data: bytes) -> Optional[bytes]:
        """The answer to a phone looking for its PC, or None. The phone keeps
        this PC's id from pairing and takes only the answer that carries it."""
        try:
            msg = json.loads(data[:512])
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(msg, dict) or msg.get("type") != "find":
            return None
        return json.dumps({"type": "here", "pc": self.pairing.pc_id, "port": self.port,
                           "host": socket.gethostname(), "v": PROTOCOL}).encode()

    # ── Connection handler ────────────────────────────────────────────────────

    async def _handle(self, ws: ServerConnection):
        ip = ws.remote_address[0] if ws.remote_address else "unknown"
        client_id: Optional[str] = None
        authed = False
        queues: dict[str, asyncio.Lock] = {}
        running: set[asyncio.Task] = set()

        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                    if not isinstance(msg, dict):
                        raise ValueError("not an object")
                except ValueError:
                    await ws.send(json.dumps({"type": "error", "message": "bad_json"}))
                    continue

                # ── Sign-in: the first message ────────────────────────────
                if not authed:
                    new_id = str(uuid.uuid4())
                    reply, phone_id = self._sign_in(msg, new_id)
                    if reply["type"] != "auth_ok":
                        await ws.send(json.dumps(reply))
                        break

                    client_id = new_id
                    authed = True
                    info = {"id": client_id, "name": tidy_name(msg.get("name", "Mobile")),
                            "ip": ip, "phone": phone_id}
                    self._clients[client_id] = {**info, "ws": ws}
                    await ws.send(json.dumps(reply))

                    if self.on_connect:
                        threading.Thread(
                            target=self.on_connect, args=(info,), daemon=True
                        ).start()
                    continue

                # ── Authenticated command ─────────────────────────────────
                if self.on_command:
                    task = asyncio.create_task(self._run(ws, msg, info, queues))
                    running.add(task)
                    task.add_done_callback(running.discard)

        except ConnectionClosed:
            pass
        finally:
            if client_id:
                self._clients.pop(client_id, None)
                if self.on_gone:
                    await asyncio.get_running_loop().run_in_executor(None, self.on_gone)
                if self.on_disconnect:
                    threading.Thread(
                        target=self.on_disconnect, args=(client_id,), daemon=True
                    ).start()
            # What still waits for its turn is dropped: the phone has told its
            # user it lost the PC. A command already at work finishes on its
            # own thread, and its answer has nowhere to go.
            left = list(running)
            for task in left:
                task.cancel()
            await asyncio.gather(*left, return_exceptions=True)

    async def _run(self, ws: ServerConnection, msg: dict, info: dict, queues: dict):
        """One command and its reply. The client's "id" is echoed so it can
        match replies to requests: they can come back in another order than
        the commands went, as each kind of command has a queue of its own."""
        req_id = msg.get("id")
        try:
            queue = self.queue_of(msg) if self.queue_of else "all"
            turn = queues.setdefault(queue, asyncio.Lock()) if queue else contextlib.nullcontext()
            async with turn:
                loop = asyncio.get_running_loop()
                result = await loop.run_in_executor(None, self.on_command, msg) or {}
            reply = json.dumps({"type": "result", **result, "id": req_id})
        except Exception as e:
            result = None
            reply = json.dumps({"type": "error", "message": str(e), "id": req_id})
        try:
            await ws.send(reply)
        except ConnectionClosed:
            return
        if result is not None and self.on_activity:
            try:
                self.on_activity(dict(info), msg, result)
            except Exception as e:   # the window's problem, not the phone's
                print(f"[Dacx] {e!r}")

    # ── Server lifecycle ──────────────────────────────────────────────────────

    async def _serve(self):
        # origins=[None]: only a client that sends no Origin header. Browsers
        # always send one, so a web page can't try codes or keys (F3, 18 Dec
        # 2026); the phone's dart:io socket sends none.
        wanted = self.port
        async with serve(self._handle, self.host, self.port, origins=[None]) as server:
            self.port = server.sockets[0].getsockname()[1]
            loop = asyncio.get_running_loop()
            finder = None
            try:
                # Port 0 (the tests) asks for any free one here too.
                finder, _ = await loop.create_datagram_endpoint(
                    lambda: _Finder(self._answer_find), local_addr=(self.host, wanted))
                self.find_port = finder.get_extra_info("sockname")[1]
            except OSError as e:
                # The phone still reaches a PC whose address hasn't changed.
                print(f"[Dacx] Can't answer phones looking for this PC: {e}")
            self._stopping = loop.create_future()
            self._ready.set()
            print(f"[Dacx] WS server on {self._local_ip()}:{self.port}  code={self.pairing_code}")
            try:
                await self._stopping
            finally:
                if finder:
                    finder.close()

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
        the tests do, so their ports and threads don't pile up. Safe to call
        twice: a stopped server's loop is closed and has nothing to stop."""
        if self._loop and self._stopping and not self._loop.is_closed():
            try:
                self._loop.call_soon_threadsafe(
                    lambda: self._stopping.done() or self._stopping.set_result(None)
                )
            except RuntimeError:
                pass    # it closed between the check and the call
        if self._thread:
            self._thread.join(timeout)
