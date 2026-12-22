"""
The PC window itself: the real AppWindow over the real PC half, on a Windows
desktop that is never shown (tests/__init__.py). What a person does with the
mouse and the keyboard is done to its own buttons, fields and canvas.
"""

import ctypes
import json
import os
import time
from ctypes import wintypes
from unittest import mock

import customtkinter as ctk

import dacx.apps as apps
from dacx import keyface as kf
from dacx.app_window import AppWindow
from tests.phone import PhoneTest

CTRL, SHIFT, ALT = 0x11, 0x10, 0x12
HADES = r"C:\Games\Hades\Hades.exe"
CELESTE = r"C:\Games\Celeste\Celeste.exe"

# FakePc stands in for some of ctypes.windll.user32; this one is Windows' own.
_user32 = ctypes.WinDLL("user32")
_user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
WM_CLOSE = 0x0010

# A window's Tcl interpreter has to be freed on the thread that made it, or
# Tcl ends the process. One of Dacx's own threads may be the last to let go of
# a window, so they are all kept until the run is over.
_kept: list = []


class WindowTest(PhoneTest):
    main_deck: list = []
    app_decks: list = []

    def prepare(self, user_data):
        with open(os.path.join(user_data, "deck.json"), "w", encoding="utf-8") as f:
            json.dump({"v": 1, "slots": self.main_deck, "decks": self.app_decks}, f)

    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(apps, "start_menu", lambda: []))
        self.enterContext(mock.patch.object(AppWindow, "TYPED_MS", 80))
        self.win = AppWindow(self.server, self.actions, self.spotify, self.deck, self.keys)
        _kept.append(self.win)
        self.addCleanup(self.close_window)
        self.live(0.1)

    def close_window(self):
        # Its threads may still be at work (the look at Spotify is, more often
        # than not). What they find goes nowhere now.
        self.win._on_tk = lambda fn: None
        self.live(0.01)
        for timer in self.win.tk.splitlist(self.win.tk.call("after", "info")):
            self.win.after_cancel(timer)
        self.win.destroy()

    def live(self, seconds: float = 0.03):
        """Lets the window run: its timers, its drawing, and what its own
        threads hand back to it (they need the real main loop). However slow
        the PC, it has drawn all it had to before this returns."""
        done = self.win.after(round(seconds * 1000), self.win.quit)
        self.win.mainloop()
        self.win.after_cancel(done)
        self.win.update()

    # ── What a person does ────────────────────────────────────────────────────

    def all(self, kind, inside=None):
        for w in (inside or self.win._body).winfo_children():
            if isinstance(w, kind):
                yield w
            yield from self.all(kind, w)

    def button(self, text: str):
        return next(b for b in self.all(ctk.CTkButton) if b.cget("text") == text)

    def colour(self, name: str):
        return next(b for b in self.all(ctk.CTkButton)
                    if b.cget("text") == "" and b.cget("fg_color") == kf.FILLS[name])

    def type_name(self, text: str):
        """Types a new name in the panel's field, letter by letter."""
        entry = next(self.all(ctk.CTkEntry))
        self.focus(entry._entry)
        entry.delete(0, "end")
        for letter in text:
            entry.insert("end", letter)
            entry._entry.event_generate("<KeyRelease>", keysym="a", when="now")

    def middle(self, slot: int) -> tuple:
        """The middle of a slot, in the canvas's own pixels."""
        x, y, size = self.win._rects[slot]
        k = self.win._cv.winfo_width() / (AppWindow.W - AppWindow.RAIL - AppWindow.PANEL)
        return round((x + size / 2) * k), round((y + size / 2) * k)

    def mouse(self, event: str, x: int, y: int):
        self.win._cv.event_generate(event, x=x, y=y, when="now")

    def click(self, slot: int):
        x, y = self.middle(slot)
        self.mouse("<ButtonPress-1>", x, y)
        self.mouse("<ButtonRelease-1>", x, y)

    def drag(self, src: int, dst: int):
        (x0, y0), (x1, y1) = self.middle(src), self.middle(dst)
        self.mouse("<ButtonPress-1>", x0, y0)
        for i in range(1, 6):
            self.mouse("<B1-Motion>", x0 + (x1 - x0) * i // 5, y0 + (y1 - y0) * i // 5)
        self.mouse("<ButtonRelease-1>", x1, y1)

    def click_tab(self, deck: str):
        x0, y0, x1, y1, _ = next(t for t in self.win._tabs if t[4] == deck)
        self.mouse("<ButtonPress-1>", (x0 + x1) // 2, (y0 + y1) // 2)
        self.mouse("<ButtonRelease-1>", (x0 + x1) // 2, (y0 + y1) // 2)

    def until(self, true, otherwise: str):
        end = time.monotonic() + 5
        while not true():
            self.assertLess(time.monotonic(), end, otherwise)
            self.live(0.01)

    def saved(self):
        """Waits until a typed name has been saved."""
        self.until(lambda: self.win._typing is None, "the name was never saved")

    def focus(self, widget):
        """Tk drops a key sent to a part of the window without the keyboard,
        and one just made can't have it before it has been drawn."""
        self.until(widget.winfo_viewable, f"{widget} was never drawn")
        widget.focus_force()
        self.until(lambda: self.win.focus_get() == widget, "the test's window has no keyboard")

    def press(self, keysym: str):
        """A key on the keyboard, with the deck in front."""
        self.focus(self.win._cv)
        self.win._cv.event_generate(f"<KeyPress-{keysym}>", when="now")

    def names(self, deck: str = "main") -> list:
        return [k and k["label"] for k in self.deck.slots(deck)]


def shortcut(key_id: str, label: str, *keys: int, **more) -> dict:
    return {"id": key_id, "kind": "shortcut", "label": label, "keys": list(keys), "color": "plain", **more}


class Names(WindowTest):
    """A name is saved a moment after its last letter. Until 22 Dec 2026
    whatever was clicked next put the old one back, or dropped the new one."""
    main_deck = [shortcut("a", "Old name", CTRL, 0x4D), shortcut("b", "Other", CTRL, 0x4E),
                 {"id": "s", "kind": "steps", "label": "Old steps", "color": "plain",
                  "steps": [{"kind": "wait", "ms": 500}, {"kind": "pc", "action": "lock", "label": "Lock"}]},
                 {"id": "p", "kind": "pc", "action": "sound_out", "label": "Old sound", "color": "plain"}]
    app_decks = [{"id": "d1", "name": "Hades", "apps": [HADES], "slots": [shortcut("c", "Dash", 0x20)]},
                 {"id": "d2", "name": "Celeste", "apps": [CELESTE], "slots": []}]

    def test_a_colour_picked_after_a_new_name_keeps_the_name(self):
        self.click(0)
        self.type_name("At once")
        self.colour("blue").invoke()
        self.assertEqual([self.deck.slots()[0][k] for k in ("label", "color")], ["At once", "blue"])
        self.type_name("After it was saved")
        self.saved()
        self.colour("pink").invoke()
        self.assertEqual([self.deck.slots()[0][k] for k in ("label", "color")], ["After it was saved", "pink"])

    def test_clicking_another_key_at_once_keeps_the_name(self):
        self.click(0)
        self.type_name("New name")
        self.click(1)
        self.saved()
        self.assertEqual(self.names()[:2], ["New name", "Other"])

    def test_dragging_the_key_at_once_keeps_the_name(self):
        self.click(0)
        self.type_name("New name")
        self.drag(0, 6)
        self.saved()
        self.assertEqual(self.names(), [None, "Other", "Old steps", "Old sound", None, None, "New name"])

    def test_opening_another_deck_at_once_keeps_the_name(self):
        self.click(0)
        self.type_name("New name")
        self.click_tab("d1")
        self.saved()
        self.assertEqual((self.names()[0], self.names("d1")), ("New name", ["Dash"]))

    def test_changing_a_step_keeps_a_steps_keys_name(self):
        self.click(2)
        self.type_name("My morning")
        self.saved()
        self.button("+").invoke()               # a longer wait
        self.assertEqual((self.names()[2], self.deck.slots()[2]["steps"][0]["ms"]), ("My morning", 1000))
        self.type_name("My evening")
        self.button("PC action").invoke()       # another step
        self.button("Screenshot").invoke()
        key = self.deck.slots()[2]
        self.assertEqual((key["label"], len(key["steps"])), ("My evening", 3))

    def test_recording_other_keys_keeps_the_name(self):
        self.click(0)
        self.type_name("New name")
        self.saved()
        self.button("Record").invoke()
        self.press("F5")
        key = self.deck.slots()[0]
        self.assertEqual((key["label"], key["keys"]), ("New name", [0x74]))

    def test_ticking_a_sound_output_keeps_the_name(self):
        self.pc.outputs = [("{speakers}", "Speakers"), ("{headphones}", "Headphones")]
        self.pc.output = "{speakers}"
        self.click(3)
        self.type_name("New sound")
        self.saved()
        next(self.all(ctk.CTkCheckBox)).toggle()
        self.assertEqual((self.names()[3], self.deck.slots()[3]["outputs"]), ("New sound", ["{headphones}"]))

    def test_a_name_typed_just_before_the_key_is_removed_is_gone_with_it(self):
        self.click(1)
        self.type_name("New name")
        self.button("Remove key").invoke()
        self.saved()
        self.assertEqual(self.names(), ["Old name", None, "Old steps", "Old sound"])

    def test_a_decks_new_name_is_kept_too(self):
        self.click_tab("d1")
        self.type_name("Hades II")
        self.click_tab("d2")                    # at once
        self.type_name("Mountain")
        self.saved()
        self.click_tab("main")
        self.assertEqual([d["name"] for d in self.deck.decks()], ["Main", "Hades II", "Mountain"])

    def test_a_name_that_cant_be_saved_doesnt_swallow_the_click(self):
        self.click(0)
        self.type_name("New name")
        with mock.patch("os.replace", side_effect=PermissionError("deck.json is open somewhere else")):
            self.click(1)
        self.assertEqual((self.win._sel, self.win._heading.cget("text")), (1, "Other"))

    def test_the_panels_heading_is_the_new_name(self):
        self.click(0)
        self.type_name("New name")
        self.saved()
        self.assertIn("New name", [w.cget("text") for w in self.all(ctk.CTkLabel)])


class RecordingKeys(WindowTest):
    """Delete takes a key off and Esc closes its panel, but not while a
    shortcut is being recorded."""
    main_deck = [shortcut("a", "Mute", CTRL, 0x4D)]

    def record(self, *presses: str):
        self.click(0)
        self.button("Record").invoke()
        for keysym in presses:
            self.press(keysym)

    def test_delete_and_backspace_can_be_recorded(self):
        for keysym, vk in (("Delete", 0x2E), ("BackSpace", 0x08)):
            self.record("Control_L", "Alt_L", keysym)
            self.assertEqual([k and k["keys"] for k in self.deck.slots()], [[CTRL, ALT, vk]], keysym)

    def test_esc_stops_the_recording_and_nothing_else(self):
        self.record("Escape")
        self.assertEqual((self.win._recording, self.win._sel), (False, 0))
        self.assertEqual(self.deck.slots()[0]["keys"], [CTRL, 0x4D])
        self.assertTrue(self.button("Record"))
        self.press("Escape")                    # not recording: closes the panel, as before
        self.assertIsNone(self.win._sel)

    def test_delete_still_takes_a_key_off(self):
        self.click(0)
        self.press("Delete")
        self.assertEqual(self.deck.slots(), [])


class ClosingIt(WindowTest):
    """Close window on the taskbar comes from Windows, not from the window's own
    ✕. Until 22 Dec 2026 it ended Dacx, and the phone lost its deck."""

    def windows_closes_it(self) -> bool:
        """Whether the window ran on after it."""
        _user32.PostMessageW(self.win._hwnd(), WM_CLOSE, 0, 0)
        before = time.monotonic()
        self.live(0.5)
        return time.monotonic() - before > 0.45

    def test_with_a_tray_icon_it_hides_there(self):
        self.win.close_to_tray = True
        ws = self.pair()
        self.assertTrue(self.windows_closes_it())
        self.assertEqual(self.win.state(), "withdrawn")
        self.assertIn("slots", self.ask(ws, "deck", action="get"))

    def test_without_one_it_ends_dacx_the_only_way_out(self):
        self.win.close_to_tray = False
        self.assertFalse(self.windows_closes_it())
        self.assertTrue(self.win.winfo_exists())        # main.py puts it away in order
