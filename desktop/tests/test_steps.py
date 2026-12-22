"""
Steps keys (Dacx-plan E3, 22 Dec 2026): one press runs up to eight steps in
order, each an app, a PC action, a shortcut or a wait.
"""

import json
import os
import threading

from dacx.deck import clean_key
from tests import DacxTest
from tests.phone import PhoneTest
from tests.test_deck import write_deck

CTRL, SHIFT, M, T = 0x11, 0x10, 0x4D, 0x54


def steps_key(key_id, *steps, **more):
    return {"id": key_id, "kind": "steps", "label": "", "color": "plain", "steps": list(steps), **more}


class StepsKey(PhoneTest):
    def prepare(self, user_data):
        self.tool = os.path.join(user_data, "Tool.exe")
        open(self.tool, "wb").close()
        gone = os.path.join(user_data, "Gone.exe")
        write_deck(user_data,
                   steps_key("meet", {"kind": "app", "path": self.tool, "label": "Tool"},
                             {"kind": "wait", "ms": 1500},
                             {"kind": "shortcut", "keys": [CTRL, SHIFT, M]},
                             {"kind": "pc", "action": "lock"}),
                   steps_key("broken", {"kind": "shortcut", "keys": [CTRL, T]},
                             {"kind": "app", "path": gone, "label": "Gone"},
                             {"kind": "pc", "action": "lock"}))

    def test_a_press_runs_every_step_in_order(self):
        ws = self.pair()
        reply = self.ask(ws, "press", keyId="meet")
        self.assertEqual((reply["ran"], reply["steps"]), ("meet", 4))
        self.assertEqual(self.pc.log, [("start", self.tool), ("wait", 1.5),
                                       ("key", M), ("key", SHIFT), ("key", CTRL), ("lock",)])

    def test_an_app_already_open_is_brought_forward_not_started_again(self):
        self.pc.windows = [(501, self.tool)]
        ws = self.pair()
        self.ask(ws, "press", keyId="meet")
        self.assertEqual(self.pc.front, [501])
        self.assertEqual(self.pc.started, [])

    def test_a_step_that_fails_stops_the_rest_and_says_which(self):
        ws = self.pair()
        reply = self.ask(ws, "press", keyId="broken")
        self.assertEqual(reply["type"], "error")
        self.assertTrue(reply["message"].startswith("Step 2 of 3: Gone isn't at"), reply["message"])
        self.assertEqual(self.pc.log, [("key", T), ("key", CTRL)])     # step 3 never ran
        self.assertEqual(self.pc.locked, 0)

    def test_a_second_press_while_it_runs_is_refused(self):
        ws = self.pair()
        second = []

        def press_again():
            try:
                self.keys.press("meet")
            except RuntimeError as e:
                second.append(str(e))
        self.pc.on_wait = press_again
        self.assertEqual(self.ask(ws, "press", keyId="meet")["ran"], "meet")
        self.assertEqual(second, ["Steps is still running"])
        self.assertEqual(self.pc.locked, 1)
        # Once it is done, it runs again.
        self.pc.on_wait = None
        self.assertEqual(self.ask(ws, "press", keyId="meet")["ran"], "meet")

    def test_a_double_tap_on_the_phone_runs_it_once(self):
        # Until 22 Dec 2026 a phone's second press waited its turn behind the
        # first, so it was never refused: it ran every step again.
        waiting, go_on = threading.Event(), threading.Event()
        self.addCleanup(go_on.set)

        def wait():
            waiting.set()
            go_on.wait(5)
        self.pc.on_wait = wait
        ws = self.pair()
        ws.send(json.dumps({"type": "press", "keyId": "meet", "id": 1}))
        self.assertTrue(waiting.wait(5))
        ws.send(json.dumps({"type": "press", "keyId": "meet", "id": 2}))
        refused = json.loads(ws.recv(timeout=3))
        self.assertEqual((refused["id"], refused["type"], refused["message"]),
                         (2, "error", "Steps is still running"))
        go_on.set()
        ran = json.loads(ws.recv(timeout=5))
        self.assertEqual((ran["id"], ran["ran"]), (1, "meet"))
        self.assertEqual(self.pc.locked, 1)

    def test_other_keys_answer_while_it_waits(self):
        waiting, go_on = threading.Event(), threading.Event()
        self.addCleanup(go_on.set)

        def wait():
            waiting.set()
            go_on.wait(5)
        self.pc.on_wait = wait
        ws = self.pair()
        ws.send(json.dumps({"type": "press", "keyId": "meet", "id": 1}))
        self.assertTrue(waiting.wait(5))
        for id_, msg in ((2, {"type": "volume", "action": "set", "value": 10}),
                         (3, {"type": "press", "keyId": "broken"})):
            ws.send(json.dumps({**msg, "id": id_}))
            self.assertEqual(json.loads(ws.recv(timeout=3))["id"], id_)
        self.assertEqual(self.pc.volume, 10)
        go_on.set()
        self.assertEqual(json.loads(ws.recv(timeout=5))["ran"], "meet")

    def test_the_phone_is_told_how_many_steps_and_nothing_to_run(self):
        ws = self.pair()
        key = self.ask(ws, "deck", action="get")["slots"][0]
        self.assertEqual(key, {"id": "meet", "kind": "steps", "label": "Steps", "color": "plain",
                               "count": 4})

    def test_a_key_saved_in_the_pc_window_keeps_its_steps_and_reaches_the_phone(self):
        ws = self.pair()
        self.deck.put(2, steps_key("new", {"kind": "wait", "ms": 300},
                                   {"kind": "shortcut", "keys": [M, CTRL], "color": "pink"}))
        self.assertEqual(json.loads(ws.recv(timeout=5)), {"type": "deck_changed"})
        with open(os.path.join(self.user_data, "deck.json")) as f:
            kept = json.load(f)["slots"][2]
        self.assertEqual(kept["steps"], [{"kind": "wait", "ms": 300},
                                         {"kind": "shortcut", "label": "Ctrl+M", "keys": [CTRL, M]}])
        self.ask(ws, "press", keyId="new")
        self.assertEqual(self.pc.log, [("wait", 0.3), ("key", M), ("key", CTRL)])


class StepsKeyKept(DacxTest):
    def refused(self, *steps, match):
        with self.assertRaisesRegex(ValueError, match):
            clean_key(steps_key("a", *steps))

    def test_one_to_eight_steps(self):
        self.refused(match="1 to 8")
        wait = {"kind": "wait", "ms": 100}
        self.refused(*[wait] * 9, match="1 to 8")
        self.assertEqual(len(clean_key(steps_key("a", *[wait] * 8))["steps"]), 8)

    def test_a_step_is_an_app_a_pc_action_a_shortcut_or_a_wait(self):
        self.refused({"kind": "page", "page": "media"}, match="A step is")
        self.refused({"kind": "steps", "steps": []}, match="A step is")
        self.refused("lock", match="A step is")

    def test_each_step_is_checked_like_a_key(self):
        self.refused({"kind": "app", "path": ""}, match="needs a program")
        self.refused({"kind": "pc", "action": "format_disk"}, match="Unknown PC action")
        self.refused({"kind": "shortcut", "keys": [CTRL]}, match="exactly one key")

    def test_waits_stay_short_enough_for_the_phone_to_hear_how_it_went(self):
        self.refused({"kind": "wait", "ms": 50}, match="0.1 to 5 seconds")
        self.refused({"kind": "wait", "ms": 5001}, match="0.1 to 5 seconds")
        self.refused({"kind": "wait", "ms": True}, match="0.1 to 5 seconds")
        self.refused({"kind": "wait", "ms": 4000}, {"kind": "wait", "ms": 2500}, match="more than 6 seconds")

    def test_a_step_keeps_only_what_it_needs(self):
        k = clean_key(steps_key("a", {"kind": "pc", "action": "mute_mic", "id": "x", "color": "pink"}))
        self.assertEqual(k["steps"], [{"kind": "pc", "label": "Mute mic", "action": "mute_mic"}])
        self.assertEqual(k["label"], "Steps")
