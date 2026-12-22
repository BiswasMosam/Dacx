"""
PhoneTest starts the real PC half (main.build) on 127.0.0.1 with a fake PC,
and talks to it the way Dacx Mobile does: pair first, then one JSON message
per tap, each with an id that comes back on its reply.
"""

import contextlib
import io
import json
import tempfile

from websockets.sync.client import connect

import main
from tests import DacxTest
from tests.fakes import FakePc


class PhoneTest(DacxTest):
    def make_pc(self) -> FakePc:
        """The PC this test class starts with. Override for another one."""
        return FakePc()

    def prepare(self, user_data: str):
        """Write settings (deck.json, a Spotify link) before the PC starts."""

    def setUp(self):
        super().setUp()
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.user_data = self.enterContext(tempfile.TemporaryDirectory())
        self.prepare(self.user_data)
        self.pc = self.enterContext(self.make_pc())
        self.server, self.actions, self.spotify, self.deck, self.keys = main.build(
            self.user_data, port=0, host="127.0.0.1")
        self.server.start_background()
        self.assertTrue(self.server.wait_ready(), "the PC's server never started")
        self.addCleanup(self.server.stop)
        self._next_id = 0

    def connect(self, **kwargs):
        # Entered as a context manager: websockets 17 warns when it is not.
        return self.enterContext(
            connect(f"ws://127.0.0.1:{self.server.port}", open_timeout=5, **kwargs))

    def send(self, ws, msg: dict) -> dict:
        ws.send(json.dumps(msg))
        return json.loads(ws.recv(timeout=5))

    def pair(self):
        ws = self.connect()
        reply = self.send(ws, {"type": "auth", "code": self.server.pairing_code,
                               "name": "Test phone"})
        self.assertEqual(reply["type"], "auth_ok", reply)
        return ws

    def ask(self, ws, type_: str, **args) -> dict:
        """One tap: a command with a fresh id. Its reply must carry that id."""
        self._next_id += 1
        reply = self.send(ws, {"type": type_, **args, "id": self._next_id})
        self.assertEqual(reply.get("id"), self._next_id, reply)
        return reply
