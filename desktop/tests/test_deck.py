"""
The deck, kept on the PC (Dacx-plan B1 and B2), driven the way the phone
drives it: it asks for the deck, then presses keys by id. Underneath is a
fake PC with fake windows, a fake microphone and a fake keyboard.
"""

import base64
import contextlib
import ctypes
import io
import json
import os
import sys
import tempfile
import threading
import time
from unittest import mock

from dacx.deck import Deck, clean_key, combo_text
from tests import DacxTest
from tests.fakes import FakePc
from tests.phone import PhoneTest

CTRL, SHIFT, ALT, WIN = 0x11, 0x10, 0x12, 0x5B
KEYUP, EXTENDED = 0x0002, 0x0001


def write_deck(user_data: str, *slots):
    with open(os.path.join(user_data, "deck.json"), "w") as f:
        json.dump({"v": 1, "slots": list(slots)}, f)


class StartingDeck(PhoneTest):
    def test_a_new_pc_has_the_starting_set_in_order(self):
        ws = self.pair()
        deck = self.ask(ws, "deck", action="get")
        labels = [k["label"] for k in deck["slots"]]
        self.assertEqual(labels, ["Media", "Spotify", "Chrome", "VS Code", "Explorer",
                                  "Mute mic", "Screenshot", "Brightness", "Lock", "Trackpad"])

    def test_the_phone_is_never_told_a_path(self):
        # It could only ever send back what it was told; it is told ids.
        ws = self.pair()
        for k in self.ask(ws, "deck", action="get")["slots"]:
            self.assertNotIn("path", k)
            self.assertNotIn("keys", k)

    def test_an_unchanged_deck_is_answered_with_its_rev_alone(self):
        # The phone asks every 4 seconds; icons and labels go once.
        ws = self.pair()
        first = self.ask(ws, "deck", action="get")
        again = self.ask(ws, "deck", action="get", rev=first["rev"])
        self.assertNotIn("slots", again)
        self.deck.put(12, {"kind": "pc", "action": "screen_off"})
        self.assertEqual(json.loads(ws.recv(timeout=2))["type"], "deck_changed")
        changed = self.ask(ws, "deck", action="get", rev=first["rev"])
        self.assertEqual(changed["slots"][12]["label"], "Screen off")

    def test_the_phone_says_how_it_lays_the_deck_out(self):
        ws = self.pair()
        self.ask(ws, "deck", action="get", cols=3, rows=7)
        self.assertEqual(self.deck.phone_grid, (3, 7))


class KeptDeck(DacxTest):
    def setUp(self):
        super().setUp()
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.dir = self.enterContext(tempfile.TemporaryDirectory())

    def test_a_changed_deck_is_there_after_a_restart(self):
        Deck(self.dir).move(0, 12)
        slots = Deck(self.dir).slots()
        self.assertIsNone(slots[0])
        self.assertEqual(slots[12]["id"], "media")

    def test_a_deck_file_that_cannot_be_read_is_kept_aside_not_lost(self):
        with open(os.path.join(self.dir, "deck.json"), "w") as f:
            f.write("{ his deck, half written")
        deck = Deck(self.dir)
        self.assertEqual(deck.slots()[0]["id"], "media")
        with open(os.path.join(self.dir, "deck.json.broken")) as f:
            self.assertIn("his deck", f.read())

    def test_media_cannot_be_on_the_deck_twice(self):
        deck = Deck(self.dir)
        with self.assertRaisesRegex(ValueError, "already on the deck"):
            deck.put(10, {"kind": "page", "page": "media"})

    def test_dragging_a_key_onto_another_swaps_them(self):
        deck = Deck(self.dir)
        deck.move(0, 1)
        self.assertEqual([k["id"] for k in deck.slots()[:2]], ["spotify", "media"])

    def test_a_key_saved_purple_turns_orange(self):
        # Orange replaced violet as the Dacx colour on 22 Dec 2026.
        with open(os.path.join(self.dir, "deck.json"), "w") as f:
            json.dump({"slots": [{"id": "media", "kind": "page", "page": "media",
                                  "label": "Media", "color": "violet"}]}, f)
        self.assertEqual(Deck(self.dir).slots()[0]["color"], "orange")


class Shortcuts(DacxTest):
    def test_a_shortcut_is_held_modifiers_first_whatever_order_it_was_recorded_in(self):
        k = clean_key({"kind": "shortcut", "keys": [0x4D, SHIFT, CTRL]})
        self.assertEqual(k["keys"], [SHIFT, CTRL, 0x4D])
        self.assertEqual(k["label"], "Shift+Ctrl+M")

    def test_a_shortcut_needs_one_key_besides_the_modifiers(self):
        for keys in ([CTRL, SHIFT], [CTRL, 0x41, 0x42], [], [CTRL, 300]):
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                clean_key({"kind": "shortcut", "keys": keys})

    def test_keys_read_the_way_the_keyboard_says_them(self):
        self.assertEqual(combo_text([CTRL, ALT, 0x2E]), "Ctrl+Alt+Delete")
        self.assertEqual(combo_text([WIN, 0x25]), "Win+Left")
        self.assertEqual(combo_text([0x7B]), "F12")


class TwoShortcutsAtOnce(PhoneTest):
    def prepare(self, user_data):
        write_deck(user_data, {"id": "a", "kind": "shortcut", "keys": [CTRL, SHIFT, 0x4D]},
                   {"id": "b", "kind": "shortcut", "keys": [ALT, 0x54]})

    def test_they_are_typed_one_after_the_other(self):
        # Two phones, or a Steps key and a shortcut: Ctrl+Shift+M and Alt+T
        # mixed together would be neither.
        typed, press = [], self.pc._keybd_event

        def slowly(vk, scan, flags, extra):
            time.sleep(0.01)
            typed.append((vk, bool(flags & KEYUP)))
            press(vk, scan, flags, extra)
        with mock.patch.object(ctypes.windll.user32, "keybd_event", slowly):
            first, second = self.pair(), self.pair()
            for ws, key in ((first, "a"), (second, "b")):
                ws.send(json.dumps({"type": "press", "keyId": key, "id": 1}))
            self.assertEqual({json.loads(ws.recv(timeout=5))["sent"] for ws in (first, second)}, {"a", "b"})
        a = [(CTRL, False), (SHIFT, False), (0x4D, False), (0x4D, True), (SHIFT, True), (CTRL, True)]
        b = [(ALT, False), (0x54, False), (0x54, True), (ALT, True)]
        self.assertIn(typed, (a + b, b + a))


class AppKeyWindows(PhoneTest):
    """An app key opens its program, or brings its window forward."""

    def prepare(self, user_data):
        self.tool = os.path.join(user_data, "Tool.exe")
        open(self.tool, "wb").close()
        write_deck(user_data, {"id": "tool", "kind": "app", "label": "Tool", "path": self.tool})

    def make_pc(self):
        return FakePc()

    def test_a_closed_app_is_opened(self):
        ws = self.pair()
        self.assertEqual(self.ask(ws, "press", keyId="tool")["opened"], "tool")
        self.assertEqual(self.pc.started, [self.tool])

    def test_an_open_app_is_brought_forward_and_not_opened_again(self):
        self.pc.windows = [(101, r"C:\Other\Editor.exe"), (202, self.tool)]
        ws = self.pair()
        self.assertEqual(self.ask(ws, "press", keyId="tool")["focused"], "tool")
        self.assertEqual((self.pc.front, self.pc.started), ([202], []))

    def test_a_minimised_app_is_restored_too(self):
        self.pc.windows = [(202, self.tool)]
        self.pc.minimised = {202}
        ws = self.pair()
        self.ask(ws, "press", keyId="tool")
        self.assertEqual((self.pc.restored, self.pc.front), ([202], [202]))

    def test_windows_refusing_a_background_app_is_got_round(self):
        # Windows lets only the app last used take the front; Dacx is in the
        # tray. It joins the front app's input for the switch, then leaves.
        self.pc.windows = [(202, self.tool)]
        self.pc.stubborn = True
        ws = self.pair()
        self.ask(ws, "press", keyId="tool")
        self.assertEqual(self.pc.front, [202])
        self.assertFalse(self.pc.joined, "Dacx stayed joined to the front app's input")

    def test_a_store_app_running_from_its_package_counts_as_open(self):
        # Spotify from the Store runs from WindowsApps under a versioned folder,
        # never from the alias in %LOCALAPPDATA% its key points at.
        self.pc.windows = [(303, r"C:\Program Files\WindowsApps\SpotifyAB_1.2\Tool.exe")]
        ws = self.pair()
        self.ask(ws, "press", keyId="tool")
        self.assertEqual((self.pc.front, self.pc.started), ([303], []))


class MissingApp(PhoneTest):
    def prepare(self, user_data):
        write_deck(user_data, {"id": "gone", "kind": "app", "label": "Gone",
                               "path": os.path.join(user_data, "Gone.exe")})

    def test_says_so_and_starts_nothing(self):
        ws = self.pair()
        reply = self.ask(ws, "press", keyId="gone")
        self.assertIn("Gone isn't at", reply["message"])
        self.assertEqual(self.pc.started, [])

    def test_the_phone_sees_it_is_missing(self):
        ws = self.pair()
        self.assertTrue(self.ask(ws, "deck", action="get")["slots"][0]["missing"])


class PressingByIdOnly(PhoneTest):
    def test_a_path_or_a_combination_from_the_phone_does_nothing(self):
        ws = self.pair()
        for key_id in (r"C:\Windows\System32\cmd.exe", "cmd.exe", ["ctrl", "alt", "del"], None):
            with self.subTest(key_id=key_id):
                reply = self.ask(ws, "press", keyId=key_id)
                self.assertEqual(reply["type"], "error")
        self.assertEqual((self.pc.started, self.pc.keys), ([], []))


class ShortcutKey(PhoneTest):
    def prepare(self, user_data):
        write_deck(user_data,
                   {"id": "meet", "kind": "shortcut", "keys": [CTRL, SHIFT, 0x4D]},
                   {"id": "snap", "kind": "shortcut", "keys": [WIN, 0x25]})

    def test_the_keys_go_down_in_order_and_come_up_in_reverse(self):
        ws = self.pair()
        self.assertEqual(self.ask(ws, "press", keyId="meet")["sent"], "meet")
        self.assertEqual(self.pc.keys, [(CTRL, 0), (SHIFT, 0), (0x4D, 0),
                                        (0x4D, KEYUP), (SHIFT, KEYUP), (CTRL, KEYUP)])

    def test_arrows_and_win_are_sent_as_extended_keys(self):
        # Without the flag, Left arrives as the numpad's 4.
        ws = self.pair()
        self.ask(ws, "press", keyId="snap")
        self.assertEqual(self.pc.keys, [(WIN, EXTENDED), (0x25, EXTENDED),
                                        (0x25, EXTENDED | KEYUP), (WIN, EXTENDED | KEYUP)])


class PcKeys(PhoneTest):
    def prepare(self, user_data):
        write_deck(user_data, *({"id": a, "kind": "pc", "action": a}
                                for a in ("mute_mic", "screenshot", "lock", "screen_off")))

    def test_mute_mic_mutes_and_a_second_press_unmutes(self):
        ws = self.pair()
        self.assertTrue(self.ask(ws, "press", keyId="mute_mic")["micMuted"])
        self.assertTrue(self.pc.mic.muted)
        self.assertFalse(self.ask(ws, "press", keyId="mute_mic")["micMuted"])
        self.assertTrue(self.pc.endpoint.muted is False, "the speakers were muted, not the mic")

    def test_screenshot_is_win_and_print_screen(self):
        ws = self.pair()
        self.ask(ws, "press", keyId="screenshot")
        self.assertEqual(self.pc.keys, [(WIN, EXTENDED), (0x2C, 0),
                                        (0x2C, KEYUP), (WIN, EXTENDED | KEYUP)])

    def test_lock_and_screen_off(self):
        ws = self.pair()
        self.ask(ws, "press", keyId="lock")
        self.ask(ws, "press", keyId="screen_off")
        self.assertEqual((self.pc.locked, self.pc.screen_off), (1, 1))


class NoMicrophone(PhoneTest):
    def make_pc(self):
        return FakePc(mic=False)

    def prepare(self, user_data):
        write_deck(user_data, {"id": "mic", "kind": "pc", "action": "mute_mic"})

    def test_says_there_is_none(self):
        ws = self.pair()
        self.assertEqual(self.ask(ws, "press", keyId="mic")["message"], "This PC has no microphone")


class AppIcons(PhoneTest):
    def prepare(self, user_data):
        # A real program's icon is read from its file; nothing is started.
        write_deck(user_data, {"id": "py", "kind": "app", "label": "Python", "path": sys.executable})

    def test_an_app_key_shows_its_programs_own_icon(self):
        ws = self.pair()
        png = base64.b64decode(self.ask(ws, "deck", action="icon", keyId="py")["png"])
        from PIL import Image
        img = Image.open(io.BytesIO(png))
        self.assertGreaterEqual(img.width, 32)
        # Not an empty square: some of it is drawn, some see-through.
        alpha = img.convert("RGBA").getchannel("A").getextrema()
        self.assertEqual(alpha, (0, 255))


class StoreAppIcon(PhoneTest):
    """Spotify from the Store: its key points at an alias with no icon in it
    (23 Dec 2026, on Mosam's PC), but its running program has one."""

    def prepare(self, user_data):
        self.alias = os.path.join(user_data, "WindowsApps", os.path.basename(sys.executable))
        os.makedirs(os.path.dirname(self.alias))
        open(self.alias, "wb").close()
        write_deck(user_data, {"id": "sp", "kind": "app", "label": "Store app", "path": self.alias})

    def test_the_icon_comes_from_the_running_program(self):
        ws = self.pair()
        self.assertIsNone(self.ask(ws, "deck", action="icon", keyId="sp")["png"])
        self.pc.windows = [(404, sys.executable)]
        self.assertTrue(self.ask(ws, "deck", action="icon", keyId="sp")["png"])


class PressesShowOnThePc(PhoneTest):
    def test_the_window_hears_which_phone_pressed_what(self):
        heard, done = [], threading.Event()
        self.server.on_activity = lambda phone, msg, reply: (heard.append((phone["name"], msg)), done.set())
        ws = self.pair()
        self.ask(ws, "press", keyId="media")
        self.assertTrue(done.wait(2))
        self.assertEqual((heard[0][0], heard[0][1]["keyId"]), ("Test phone", "media"))


class EditsReachThePhone(PhoneTest):
    def test_an_edit_on_the_pc_tells_the_phone_at_once(self):
        # Not at its next poll, four seconds later (Dacx-plan B3: "the phone
        # changes at once").
        ws = self.pair()
        self.deck.put(14, {"kind": "pc", "action": "lock"})
        self.assertEqual(json.loads(ws.recv(timeout=2)), {"type": "deck_changed"})
