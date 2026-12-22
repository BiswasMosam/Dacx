"""
A deck per app (Dacx-plan E4, ADR 0032), driven the way the phone drives it:
the PC reads the window in front (a fake list here), picks the deck, tells
the phone, and the phone asks for it and presses keys by id.
"""

import json
import os
from unittest import mock

from dacx import keys
from dacx.deck import MAIN, Deck
from dacx.follow import Follow
from tests import DacxTest, _real
from tests.phone import PhoneTest

HADES = r"C:\Games\Hades\Hades.exe"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
CALC_OLD = (r"C:\Program Files\WindowsApps\Microsoft.WindowsCalculator_11.2405.0_x64__8wekyb3d8bbwe"
            r"\CalculatorApp.exe")
CALC_NEW = (r"C:\Program Files\WindowsApps\Microsoft.WindowsCalculator_11.2502.0_x64__8wekyb3d8bbwe"
            r"\CalculatorApp.exe")
DASH = {"id": "dash", "kind": "shortcut", "keys": [0x20], "label": "Dash"}


class Front:
    """The window in front, read after read: each step() takes the next."""

    def __init__(self, *programs):
        self.programs = list(programs)
        self.reads = 0

    def __call__(self):
        self.reads += 1
        return self.programs.pop(0) if self.programs else None


class DeckPerApp(PhoneTest):
    def setUp(self):
        super().setUp()
        self.hades = self.deck.add_deck("Hades", HADES)
        self.deck.put(0, DASH, deck=self.hades)
        self.deck.put(1, {"kind": "page", "page": "media"}, deck=self.hades)

    def follow(self, *programs) -> Follow:
        f = Follow(self.deck, front=Front(*programs))
        for _ in programs:
            f.step()
        return f

    def told(self, ws, timeout=1.0) -> bool:
        """Whether the PC told this phone the deck changed."""
        try:
            return json.loads(ws.recv(timeout=timeout))["type"] == "deck_changed"
        except TimeoutError:
            return False

    def test_a_program_in_front_shows_its_deck_and_the_phone_is_told(self):
        ws = self.pair()
        before = self.ask(ws, "deck", action="get")
        self.assertEqual(before["deck"], {"id": MAIN, "name": "Main"})
        self.follow(HADES, HADES)
        self.assertTrue(self.told(ws))
        # The phone asks with the rev it has, as it always does, and gets the new deck.
        now = self.ask(ws, "deck", action="get", rev=before["rev"])
        self.assertEqual(now["deck"], {"id": self.hades, "name": "Hades"})
        self.assertEqual([k["label"] for k in now["slots"]], ["Dash", "Media"])

    def test_a_program_passed_on_the_way_does_not_change_the_deck(self):
        # Alt+Tab: Hades is in front for one read only.
        ws = self.pair()
        self.follow(HADES, CHROME)
        self.assertEqual(self.deck.active, MAIN)
        self.assertFalse(self.told(ws, timeout=0.5))

    def test_any_other_program_brings_the_main_deck_back(self):
        self.follow(HADES, HADES, CHROME, CHROME)
        self.assertEqual(self.deck.active, MAIN)

    def test_dacx_or_windows_in_front_keeps_the_deck(self):
        # front_program() says None for Dacx's own window, the desktop, Start, Alt+Tab.
        self.follow(HADES, HADES, None, None, None)
        self.assertEqual(self.deck.active, self.hades)
        # A program after the shell still needs two reads.
        self.follow(None, CHROME)
        self.assertEqual(self.deck.active, self.hades)

    def test_a_store_app_keeps_its_deck_after_an_update_moves_its_folder(self):
        calc = self.deck.add_deck("Calculator", CALC_OLD)
        self.follow(CALC_NEW, CALC_NEW)
        self.assertEqual(self.deck.active, calc)

    def test_a_key_pressed_as_the_deck_changes_still_does_what_it_said(self):
        ws = self.pair()
        self.follow(HADES, HADES, CHROME, CHROME)
        self.assertEqual(self.deck.active, MAIN)
        self.assertTrue(self.told(ws) and self.told(ws))      # to Hades, and back
        reply = self.ask(ws, "press", keyId="dash")
        self.assertEqual(reply["sent"], "dash")
        self.assertIn((0x20, 0), self.pc.keys)

    def test_an_edit_on_a_deck_not_shown_does_not_disturb_the_phone(self):
        ws = self.pair()
        self.deck.put(5, {"kind": "pc", "action": "lock"}, deck=self.hades)
        self.assertFalse(self.told(ws, timeout=0.5))
        self.follow(HADES, HADES)
        self.assertTrue(self.told(ws))
        self.deck.put(6, {"kind": "pc", "action": "screen_off"}, deck=self.hades)
        self.assertTrue(self.told(ws))

    def test_live_readings_are_for_the_deck_shown(self):
        self.deck.put(2, {"kind": "live", "reading": "ram"}, deck=self.hades)
        ram = self.deck.slots(self.hades)[2]["id"]
        self.assertNotIn(ram, self.keys.readings())
        self.follow(HADES, HADES)
        self.assertEqual(self.keys.readings()[ram]["text"], "48")

    def test_deleting_the_deck_shown_brings_the_main_deck_back(self):
        ws = self.pair()
        self.follow(HADES, HADES)
        self.assertTrue(self.told(ws))
        self.deck.remove_deck(self.hades)
        self.assertTrue(self.told(ws))
        self.assertEqual(self.ask(ws, "deck", action="get")["deck"]["id"], MAIN)
        # Its program now shows the main deck.
        self.follow(HADES, HADES)
        self.assertEqual(self.deck.active, MAIN)

    def test_renaming_the_deck_shown_reaches_the_phone(self):
        ws = self.pair()
        self.follow(HADES, HADES)
        self.told(ws)
        self.deck.edit_deck(self.hades, name="Hades II")
        self.assertTrue(self.told(ws))
        self.assertEqual(self.ask(ws, "deck", action="get")["deck"]["name"], "Hades II")

    def test_one_program_one_deck(self):
        with self.assertRaises(ValueError):
            self.deck.add_deck("Hades again", HADES.lower())
        chrome = self.deck.add_deck("Chrome", CHROME)
        with self.assertRaises(ValueError):
            self.deck.edit_deck(chrome, apps=[CHROME, HADES])

    def test_nothing_is_read_while_there_are_no_app_decks(self):
        self.deck.remove_deck(self.hades)
        front = Front(CHROME, CHROME)
        f = Follow(self.deck, front=front)
        f.step()
        f.step()
        self.assertEqual(front.reads, 0)


class DecksKept(DacxTest):
    def setUp(self):
        super().setUp()
        import tempfile
        self.user_data = self.enterContext(tempfile.TemporaryDirectory())
        self.file = os.path.join(self.user_data, "deck.json")

    def test_app_decks_are_kept_and_the_main_deck_stays_where_an_older_dacx_reads_it(self):
        deck = Deck(self.user_data)
        main_labels = [k["label"] for k in deck.slots() if k]
        hades = deck.add_deck("Hades", HADES)
        deck.put(0, DASH, deck=hades)
        again = Deck(self.user_data)
        self.assertEqual([d["name"] for d in again.decks()], ["Main", "Hades"])
        self.assertEqual(again.slots(hades)[0]["label"], "Dash")
        with open(self.file) as f:
            data = json.load(f)
        self.assertEqual([k["label"] for k in data["slots"] if k], main_labels)

    def test_a_file_from_before_app_decks_still_loads(self):
        with open(self.file, "w") as f:
            json.dump({"v": 1, "slots": [{"id": "lock", "kind": "pc", "action": "lock"}]}, f)
        deck = Deck(self.user_data)
        self.assertEqual(deck.decks(), [{"id": MAIN, "name": "Main", "apps": []}])
        self.assertEqual(deck.slots()[0]["label"], "Lock")

    def test_a_key_id_is_used_once_across_every_deck(self):
        # A press is looked up in every deck, so two keys may never share an id.
        with open(self.file, "w") as f:
            json.dump({"v": 1, "slots": [{"id": "lock", "kind": "pc", "action": "lock"}],
                       "decks": [{"id": "d1", "name": "Hades", "apps": [HADES],
                                  "slots": [{"id": "lock", "kind": "pc", "action": "screen_off"},
                                            {"kind": "page", "page": "media"}]}]}, f)
        deck = Deck(self.user_data)
        app_keys = deck.slots("d1")
        self.assertNotEqual(app_keys[0]["id"], "lock")
        self.assertEqual(deck.key("lock")["action"], "lock")
        self.assertEqual(deck.key(app_keys[0]["id"])["action"], "screen_off")
        # A Media key may sit on every deck.
        self.assertEqual(app_keys[1]["id"], "media")
        deck.put(3, {"id": "lock", "kind": "pc", "action": "screenshot"}, deck="d1")
        self.assertNotEqual(deck.slots("d1")[3]["id"], "lock")


class FrontProgram(DacxTest):
    """front_program() on a fake Windows: which window in front counts."""

    def front(self, cls: str, path: str, pid: int = 4242):
        def class_name(hwnd, buf, n):
            buf.value = cls
            return len(cls)

        def thread_pid(hwnd, out):
            out._obj.value = pid
            return 1

        with mock.patch.object(keys._u32, "GetForegroundWindow", lambda: 5), \
                mock.patch.object(keys._u32, "GetAncestor", lambda h, flag: h), \
                mock.patch.object(keys._u32, "GetClassNameW", class_name), \
                mock.patch.object(keys._u32, "GetWindowThreadProcessId", thread_pid), \
                mock.patch.object(keys, "_process_path", lambda p: path):
            return _real["front_program"]()

    def test_a_program_counts(self):
        self.assertEqual(self.front("Chrome_WidgetWin_1", CHROME), CHROME)

    def test_file_explorer_counts_but_alt_tab_and_the_taskbar_do_not(self):
        explorer = r"C:\Windows\explorer.exe"
        self.assertEqual(self.front("CabinetWClass", explorer), explorer)
        self.assertIsNone(self.front("XamlExplorerHostIslandWindow", explorer))
        self.assertIsNone(self.front("Shell_TrayWnd", explorer))

    def test_start_and_search_do_not_count(self):
        self.assertIsNone(self.front("Windows.UI.Core.CoreWindow",
                                     r"C:\Windows\SystemApps\X\StartMenuExperienceHost.exe"))

    def test_dacx_itself_does_not_count(self):
        self.assertIsNone(self.front("Tk", r"C:\Python\python.exe", pid=os.getpid()))

