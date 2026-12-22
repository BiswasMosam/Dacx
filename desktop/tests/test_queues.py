"""
Each kind of command waits only for its own kind (ADR 0034, 22 Dec 2026).
Until then a phone's commands ran one after another, so a Spotify that took
four seconds to answer held up the Lock key for four seconds, and one that
didn't answer at all held up every key for twenty.

Everything here goes through the phone's own connection.
"""

import json
import threading
import time

from websockets.exceptions import ConnectionClosed

from tests.phone import PhoneTest


class Slow:
    """Stands in for a call that takes its time: it starts, then waits to be
    let go. Records what it was asked, in order."""

    def __init__(self, test, answer):
        self.answer, self.asked = answer, []
        self.started, self._go = threading.Event(), threading.Event()
        test.addCleanup(self._go.set)

    def __call__(self, *args):
        self.asked.append(args)
        self.started.set()
        self._go.wait(5)
        return self.answer(*args)

    def let_go(self):
        self._go.set()


class Queues(PhoneTest):
    def tell(self, ws, id_: int, type_: str, **args):
        """One command, sent without waiting for its answer, as the phone does."""
        ws.send(json.dumps({"type": type_, **args, "id": id_}))

    def heard(self, ws, timeout=3) -> dict:
        return json.loads(ws.recv(timeout=timeout))

    def test_keys_do_not_wait_for_spotify(self):
        slow = self.spotify.get_status = Slow(self, lambda: {"connected": True, "playing": False})
        ws = self.pair()
        self.tell(ws, 1, "spotify", action="status")
        self.assertTrue(slow.started.wait(5))
        others = [("press", {"keyId": "lock"}), ("volume", {"action": "set", "value": 15}),
                  ("brightness", {"action": "set", "value": 60}), ("media", {"action": "state"}),
                  ("deck", {"action": "get"})]
        for i, (type_, args) in enumerate(others, 2):
            self.tell(ws, i, type_, **args)
            self.assertEqual(self.heard(ws)["id"], i, f"{type_} waited for Spotify")
        self.assertEqual((self.pc.locked, self.pc.volume, self.pc.brightness), (1, 15, 60))
        slow.let_go()
        self.assertEqual(self.heard(ws)["id"], 1)

    def test_commands_of_one_kind_keep_their_order(self):
        # The knob's last turn has to be the one that stands.
        slow = self.actions.set_volume = Slow(self, lambda level: {"volume": level})
        ws = self.pair()
        for i in range(1, 6):
            self.tell(ws, i, "volume", action="set", value=i * 10)
        self.assertTrue(slow.started.wait(5))
        time.sleep(0.2)
        self.assertEqual(slow.asked, [(10,)])        # the rest wait their turn
        slow.let_go()
        self.assertEqual([self.heard(ws)["volume"] for _ in range(5)], [10, 20, 30, 40, 50])
        self.assertEqual([a for a, in slow.asked], [10, 20, 30, 40, 50])

    def test_two_ordinary_keys_keep_their_order(self):
        slow = self.keys.pc_action = Slow(self, lambda action, k: {"done": action})
        ws = self.pair()
        self.tell(ws, 1, "press", keyId="shot")
        self.assertTrue(slow.started.wait(5))
        self.tell(ws, 2, "press", keyId="lock")
        time.sleep(0.2)
        self.assertEqual([a for a, _ in slow.asked], ["screenshot"])
        slow.let_go()
        self.assertEqual([self.heard(ws)["done"] for _ in range(2)], ["screenshot", "lock"])

    def test_a_key_still_waiting_when_the_phone_leaves_is_not_pressed(self):
        # The phone has already said it lost the PC: locking it later would be
        # a surprise.
        gone = threading.Event()
        self.server.on_disconnect = lambda client_id: gone.set()
        slow = self.keys.pc_action = Slow(self, lambda action, k: {"done": action})
        ws = self.pair()
        self.tell(ws, 1, "press", keyId="shot")
        self.assertTrue(slow.started.wait(5))
        self.tell(ws, 2, "press", keyId="lock")
        ws.close()
        self.assertTrue(gone.wait(5), "the PC didn't notice the phone leave while a key was busy")
        slow.let_go()
        time.sleep(0.3)
        self.assertEqual([a for a, _ in slow.asked], ["screenshot"])
        # And the PC goes on: the next phone's keys work.
        self.assertEqual(self.ask(self.pair(), "press", keyId="lock")["done"], "lock")

    def test_the_server_stops_while_a_command_is_still_running(self):
        slow = self.spotify.get_status = Slow(self, lambda: None)
        ws = self.pair()
        self.tell(ws, 1, "spotify", action="status")
        self.assertTrue(slow.started.wait(5))
        before = time.monotonic()
        self.server.stop()
        self.assertLess(time.monotonic() - before, 3)
        self.assertFalse(self.server._thread.is_alive())
        with self.assertRaises(ConnectionClosed):
            ws.recv(timeout=3)

    def test_a_message_that_is_no_command_is_refused_and_the_link_kept(self):
        ws = self.pair()
        for text in ("[1, 2]", "7", '"lock"', "null"):
            ws.send(text)
            self.assertEqual(self.heard(ws), {"type": "error", "message": "bad_json"}, text)
        self.assertEqual(self.ask(ws, "volume", action="set", value=33)["volume"], 33)
