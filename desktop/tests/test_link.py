"""
The link as the PC side runs it: pairing, replies matched to taps, and errors
that don't cost the connection.

The phone's own tests (mobile/test/link_test.dart) run against a fake server
written in Dart. Until 22 Dec 2026 nothing tested the real one.
"""

import importlib
import json
import socket
import threading
import warnings

from websockets.exceptions import ConnectionClosed

from tests import DacxTest
from tests.phone import PhoneTest


class Pairing(PhoneTest):
    def test_the_right_code_pairs_and_names_the_pc(self):
        ws = self.connect()
        reply = self.send(ws, {"type": "auth", "code": self.server.pairing_code, "name": "Pixel"})
        self.assertEqual(reply["type"], "auth_ok")
        self.assertTrue(reply["clientId"])
        # The phone's rail shows this name, and the PC window lists the phone.
        self.assertEqual(reply["host"], socket.gethostname())
        self.assertEqual([c["name"] for c in self.server.get_clients()], ["Pixel"])

    def test_a_wrong_code_is_refused_and_the_link_closed(self):
        ws = self.connect()
        wrong = "000000" if self.server.pairing_code != "000000" else "111111"
        reply = self.send(ws, {"type": "auth", "code": wrong, "name": "Pixel"})
        self.assertEqual(reply, {"type": "auth_fail", "reason": "wrong_code"})
        with self.assertRaises(ConnectionClosed):
            ws.recv(timeout=5)
        self.assertEqual(self.server.get_clients(), [])

    def test_a_command_before_pairing_does_nothing(self):
        # Anyone on the WiFi can open the port. Without the code, nothing runs.
        ws = self.connect()
        reply = self.send(ws, {"type": "volume", "action": "set", "value": 0, "id": 1})
        self.assertEqual(reply["type"], "auth_fail")
        self.assertEqual(self.pc.volume, 40)

    def test_the_pc_window_hears_a_phone_come_and_go(self):
        came, went = threading.Event(), threading.Event()
        self.server.on_connect = lambda info: came.set()
        self.server.on_disconnect = lambda client_id: went.set()
        ws = self.pair()
        self.assertTrue(came.wait(5))
        ws.close()
        self.assertTrue(went.wait(5))
        self.assertEqual(self.server.get_clients(), [])


class Replies(PhoneTest):
    def test_each_reply_carries_the_id_of_its_tap(self):
        # The phone matches replies to taps by id; a reply without one leaves
        # the tap waiting until it times out after 8 seconds.
        ws = self.pair()
        first = self.ask(ws, "volume", action="set", value=20)
        second = self.ask(ws, "volume", action="set", value=25)
        self.assertEqual(second["id"], first["id"] + 1)
        self.assertEqual(second["volume"], 25)

    def test_an_unknown_command_answers_an_error_and_keeps_the_link(self):
        ws = self.pair()
        reply = self.ask(ws, "dance")
        self.assertEqual(reply["type"], "error")
        self.assertIn("Unknown command", reply["message"])
        self.assertEqual(self.ask(ws, "volume", action="set", value=33)["volume"], 33)

    def test_a_broken_message_keeps_the_link(self):
        ws = self.pair()
        ws.send("{not json")
        self.assertEqual(json.loads(ws.recv(timeout=5)), {"type": "error", "message": "bad_json"})
        self.assertEqual(self.ask(ws, "media", action="state")["type"], "result")


class Library(DacxTest):
    def test_the_server_uses_no_deprecated_websockets_api(self):
        # 18 Dec 2026 (F6): the server imported websockets' legacy server
        # class, deprecated since websockets 14 and due to be removed, which
        # would stop the PC side from starting at all.
        import dacx.ws_server as ws_server
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            importlib.reload(ws_server)
        deprecated = [str(w.message) for w in seen
                      if issubclass(w.category, DeprecationWarning) and "websockets" in str(w.message)]
        self.assertEqual(deprecated, [])
