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
from customtkinter.windows.widgets.scaling import ScalingTracker

import dacx.app_window as app_window
import dacx.apps as apps
from dacx import keyface as kf
from dacx.app_window import AppWindow
from dacx.ws_server import WsServer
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
    start_menu: list = []
    # Mosam's screen: 1920 x 1080 with a taskbar along the bottom.
    screen, work = (1920, 1080), (0, 0, 1920, 1032)
    scale = 1.0             # what Windows says the screen is set to

    def prepare(self, user_data):
        with open(os.path.join(user_data, "deck.json"), "w", encoding="utf-8") as f:
            json.dump({"v": 1, "slots": self.main_deck, "decks": self.app_decks}, f)

    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(apps, "start_menu", lambda: self.start_menu))
        self.enterContext(mock.patch.object(AppWindow, "TYPED_MS", 80))
        self.enterContext(mock.patch.object(app_window, "_screen", lambda: (self.screen, self.work)))
        self.enterContext(mock.patch.object(ScalingTracker, "get_window_dpi_scaling", lambda w: self.scale))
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
        # CustomTkinter's own, kept for the whole process.
        ScalingTracker.update_loop_running = False
        ScalingTracker.widget_scaling = ScalingTracker.window_scaling = 1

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

    def key_box(self, slot: int) -> tuple:
        """Where a key is on the canvas as it was drawn: x, y and its size, in pixels."""
        cv = self.win._cv
        drawn = [i for i in cv.find_all() if cv.type(i) == "image"][slot]
        x, y = cv.coords(drawn)
        return x, y, int(self.win.tk.call("image", "width", cv.itemcget(drawn, "image")))

    def middle(self, slot: int) -> tuple:
        x, y, size = self.key_box(slot)
        return round(x + size / 2), round(y + size / 2)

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

    def text_box(self, start: str, cv=None) -> tuple:
        """The box round the first text drawn on a canvas that starts with this."""
        cv = cv or self.win._cv
        return cv.bbox(next(i for i in cv.find_all()
                            if cv.type(i) == "text" and cv.itemcget(i, "text").startswith(start)))

    def click_tab(self, deck: str):
        x0, y0, x1, y1 = self.text_box(deck.upper())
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
        self.click_tab("Hades")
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
        self.click_tab("Hades")
        self.type_name("Hades II")
        self.click_tab("Celeste")               # at once
        self.type_name("Mountain")
        self.saved()
        self.click_tab("Main")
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


class ScreenAt(WindowTest):
    """Windows' display scaling. CustomTkinter makes its own widgets bigger to
    match, but the deck, the rail and the App picker are plain Tk canvases:
    until 22 Dec 2026 they stayed small, in a corner of a window grown for them."""
    main_deck = [shortcut("a", "One", CTRL, 0x31), shortcut("b", "Two", CTRL, 0x32),
                 {"id": "app", "kind": "app", "label": "Hades", "path": HADES, "color": "plain"}]
    app_decks = [{"id": "d1", "name": "Hades", "apps": [HADES], "slots": [shortcut("c", "Dash", 0x20)]}]
    start_menu = [("Celeste", "Celeste", CELESTE), ("Hades", "Hades", HADES)]
    screen, work = (3840, 2160), (0, 0, 3840, 2064)     # room for the window at 200 %

    def at(self, scale: float):
        """The window opened again on a screen set to this."""
        self.close_window()
        self.scale = scale
        self.win = AppWindow(self.server, self.actions, self.spotify, self.deck, self.keys)
        _kept.append(self.win)
        self.live(0.1)

    def shape(self) -> dict:
        """What the window looks like, each part in pixels."""
        w = self.win
        first, last = self.key_box(0), self.key_box(17)
        title, sub = self.text_box("MAIN  6"), self.text_box("as your phone")
        return {"window": (w.winfo_width(), w.winfo_height()),
                "rail": (w._rail.winfo_width(), w._rail.winfo_height()),
                "deck": (w._cv.winfo_x(), w._cv.winfo_width(), w._cv.winfo_height()),
                "panel": (w._panel.winfo_x(), w._panel.winfo_height()),
                "first key": first, "last key": last,
                "title": (title[0], title[1], title[2] - title[0]), "beside it": (sub[0], sub[2] - sub[0])}

    def test_the_whole_window_grows_with_the_screens_scale(self):
        normal = self.shape()
        for scale in (1.25, 1.5, 2.0):
            self.at(scale)
            for part, sizes in self.shape().items():
                for now, before in zip(sizes, normal[part]):
                    # Letters come in whole pixels: a line of 40 may be a few off.
                    slack = 0.06 * before * scale if part in ("title", "beside it") else 2
                    self.assertAlmostEqual(now, before * scale, delta=max(3, slack), msg=f"{part} at {scale}")

    def test_keys_and_tabs_are_clicked_where_they_are_drawn(self):
        self.at(1.5)
        for slot in (0, 1, 17):
            self.click(slot)
            self.assertEqual(self.win._sel, slot)
        self.drag(0, 7)
        self.assertEqual(self.names(), [None, "Two", "Hades", None, None, None, None, "One"])
        self.click_tab("Hades")
        self.assertEqual(self.win._edit, "d1")

    def test_moved_to_another_screen_while_it_runs(self):
        self.click(0)
        normal = self.shape()
        self.scale = 1.5                        # CustomTkinter looks ten times a second
        self.until(lambda: self.win._cv.winfo_width() > normal["deck"][1], "the deck never grew")
        self.live(0.05)
        moved = self.shape()
        self.at(1.5)
        self.click(0)
        self.assertEqual(moved, self.shape())   # as if it had opened there
        self.assertEqual(self.win._sel, 0)

    def picker(self) -> tuple:
        """The App picker of the third key: its canvas, how tall it is, and how
        big it draws its first app and that app's name."""
        self.click(2)
        cv = self.win._picker["cv"]
        self.until(lambda: self.win._apps is not None and cv.find_withtag("tile"), "no apps came")
        self.live(0.05)
        x0, y0, x1, y1 = cv.coords(self.win._picker["rects"][0])
        name = self.text_box("Celeste", cv)
        return cv, (cv.winfo_width(), cv.winfo_height(), x1 - x0, y1 - y0, name[3] - name[1])

    def test_the_app_picker_grows_too_and_is_clicked_where_it_is_drawn(self):
        _, normal = self.picker()
        self.at(1.5)
        cv, now = self.picker()
        for grown, before in zip(now, normal):
            self.assertAlmostEqual(grown, before * 1.5, delta=3)
        x0, y0, x1, y1 = self.text_box("Celeste", cv)
        x, y = (x0 + x1) // 2, (y0 + y1) // 2 - round(cv.canvasy(0))
        for event in ("<Motion>", "<ButtonPress-1>"):
            cv.event_generate(event, x=x, y=y, when="now")
        self.assertEqual(self.deck.slots()[2]["path"], CELESTE)


class WhereItOpens(WindowTest):
    def box(self) -> tuple:
        w = self.win
        return w.winfo_x(), w.winfo_y(), w.winfo_width(), w.winfo_height()

    def test_in_the_middle_of_the_screen(self):
        self.assertEqual(self.box(), (400, 210, 1120, 660))


class OnAScaledLaptop(WhereItOpens):
    """1920 x 1080 at 150 %, what most laptops come set to."""
    scale, work = 1.5, (0, 0, 1920, 1008)

    def test_in_the_middle_of_the_screen(self):
        # Centred it would reach 27 px under the taskbar.
        self.assertEqual(self.box(), (120, 18, 1680, 990))


class OnASmallScreen(WhereItOpens):
    """1366 x 768 at 125 %: the window is 1400 x 825 there, and can't be resized."""
    scale, screen, work = 1.25, (1366, 768), (0, 0, 1366, 708)

    def test_in_the_middle_of_the_screen(self):
        x, y, w, h = self.box()
        self.assertTrue(0 <= x and x + w <= 1366 and 0 <= y and y + h <= 708, self.box())
        self.assertGreater(h, 700)              # no smaller than it has to be
        self.click(17)
        self.assertEqual(self.win._sel, 17)


class StartedBeforeTheWifi(WindowTest):
    """Dacx starts with Windows, often before the WiFi is up. The address and
    the QR code it had then led a phone nowhere until the panel was opened again."""
    address = "127.0.0.1"

    def setUp(self):
        self.enterContext(mock.patch.object(WsServer, "_local_ip", lambda server: self.address))
        self.qr = self.enterContext(mock.patch.object(app_window.qrcode, "make", wraps=app_window.qrcode.make))
        super().setUp()

    def test_the_window_shows_the_address_the_pc_has_now(self):
        def shown():
            return any(w.cget("text").startswith(f"{self.address} :") for w in self.all(ctk.CTkLabel))
        self.assertTrue(shown())
        self.address = "192.168.1.20"
        self.until(shown, "the window kept the old address")
        self.until(lambda: self.qr.call_args.args[0].startswith("dacx://192.168.1.20:"),
                   "the QR code kept the old address")


class ReadyMadeAndLinks(WindowTest):
    """Ready-made keys and web pages, set up in the window (22 Dec 2026)."""
    CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    app_decks = [{"id": "d1", "name": "Chrome", "apps": [CHROME],
                  "slots": [shortcut("a", "Mine", CTRL, 0x54)]}]

    def test_a_decks_panel_adds_the_keys_it_does_not_have_yet(self):
        self.click_tab("Chrome")
        self.button("Add 7 keys").invoke()          # Ctrl+T is on the deck already, as Mine
        self.assertEqual(self.names("d1"), ["Mine", "Close tab", "Reopen tab", "Previous tab", "Next tab",
                                            "Reload", "Back", "Forward"])
        self.assertEqual(self.deck.slots("d1")[1]["app"], self.CHROME)
        self.assertNotIn("Add 7 keys", [b.cget("text") for b in self.all(ctk.CTkButton)])

    def test_any_one_of_them_goes_in_an_empty_slot(self):
        self.click_tab("Chrome")
        self.click(4)
        self.button("Shortcut").invoke()
        self.button("Bookmark").invoke()
        self.assertEqual(self.deck.slots("d1")[4]["keys"], [CTRL, 0x44])

    def test_a_new_deck_for_a_known_app_starts_full(self):
        discord = r"C:\Users\x\AppData\Local\Discord\app-1.0\Discord.exe"
        self.enterContext(mock.patch.object(AppWindow, "_open_programs", lambda w: [(discord, "Discord")]))
        self.enterContext(mock.patch.object(apps, "icon_of", lambda *a: None))
        self.click_tab("+ App deck")
        self.live()
        self.button("  Discord").invoke()
        self.assertEqual(self.names(self.win._edit)[:2], ["Mute", "Deafen"])

    def test_a_web_page_typed_on_a_browsers_deck_opens_in_that_browser(self):
        self.click_tab("Chrome")
        self.click(2)
        self.button("Link").invoke()
        entry = next(self.all(ctk.CTkEntry))
        entry.insert(0, "not a page")
        self.button("Save").invoke()
        self.assertIn("isn't a web address", self.win._err.cget("text"))
        self.assertEqual(self.names("d1"), ["Mine"])
        entry.delete(0, "end")
        entry.insert(0, "github.com")
        self.button("Save").invoke()
        key = self.deck.slots("d1")[2]
        self.assertEqual((key["url"], key["label"], key["app"]), ("https://github.com", "Github", self.CHROME))

    def test_another_page_renames_the_key_and_keeps_its_colour(self):
        self.click_tab("Chrome")
        self.deck.put(2, {"id": "l", "kind": "link", "url": "https://github.com", "label": "Code",
                          "color": "blue"}, deck="d1")
        self.click(2)
        entry = next(self.all(ctk.CTkEntry))
        entry.delete(0, "end")
        entry.insert(0, "youtube.com")
        self.button("Save").invoke()
        key = self.deck.slots("d1")[2]
        self.assertEqual((key["label"], key["color"], key["id"]), ("Youtube", "blue", "l"))
