"""
Asked by Mosam on 22 Dec 2026: a way back to the main deck, close an app with
a double tap, ready-made keys for common apps, web pages with their icons, and
the phone as a trackpad. Driven the way the phone drives them.
"""

import base64
import io
import json
import os
import time
from unittest import mock

from PIL import Image

from dacx import keyface, ready
from dacx.deck import MAIN, SHORTCUT_GLYPHS, clean_key, switch_cell
from dacx.favicon import clean_url, fetch, site_name
from dacx.follow import Follow
from tests import DacxTest
from tests.fakes import FakePc
from tests.phone import PhoneTest

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
NOTEPAD = r"C:\Windows\notepad.exe"
CTRL, W = 0x11, 0x57


def picture(color=(255, 0, 0, 255), size=32) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (size, size), color).save(out, "PNG")
    return out.getvalue()


class AppControls(PhoneTest):
    def setUp(self):
        super().setUp()
        self.chrome = self.deck.add_deck("Chrome", CHROME)
        self.ws = self.pair()

    def until(self, what, seconds=3):
        end = time.monotonic() + seconds
        while not what():
            self.assertLess(time.monotonic(), end, "never happened")
            time.sleep(0.01)

    def ask(self, ws, type_, **args):
        """As PhoneTest's, past any deck_changed on the way."""
        self._next_id += 1
        ws.send(json.dumps({"type": type_, **args, "id": self._next_id}))
        while True:
            reply = json.loads(ws.recv(timeout=5))
            if reply.get("id") == self._next_id:
                return reply

    def in_front(self, program):
        f = Follow(self.deck, front=lambda: program)
        f.step()
        f.step()

    def shown(self):
        got = self.ask(self.ws, "deck", action="get")
        return got["deck"]["id"], got["switch"]


class WayBack(AppControls):
    def test_an_app_deck_offers_main_and_stays_left_while_its_app_is_in_front(self):
        self.assertEqual(self.shown(), (MAIN, None))
        self.in_front(CHROME)
        self.assertEqual(self.shown(), (self.chrome, {"id": MAIN, "name": "Main"}))
        self.ask(self.ws, "deck", action="show", deck=MAIN)
        for _ in range(3):
            self.in_front(CHROME)
        self.assertEqual(self.shown(), (MAIN, {"id": self.chrome, "name": "Chrome"}))

    def test_and_goes_back_again(self):
        self.in_front(CHROME)
        self.ask(self.ws, "deck", action="show", deck=MAIN)
        self.ask(self.ws, "deck", action="show", deck=self.chrome)
        self.assertEqual(self.shown()[0], self.chrome)
        self.in_front(CHROME)
        self.assertEqual(self.shown()[0], self.chrome)

    def test_another_program_in_between_brings_the_app_deck_back_next_time(self):
        self.in_front(CHROME)
        self.ask(self.ws, "deck", action="show", deck=MAIN)
        self.in_front(NOTEPAD)
        self.assertEqual(self.shown(), (MAIN, None))
        self.in_front(CHROME)
        self.assertEqual(self.shown()[0], self.chrome)

    def test_the_apps_own_key_brings_its_deck_back(self):
        self.pc.windows = [(7, CHROME)]
        self.deck.put(20, {"id": "c", "kind": "app", "path": CHROME})
        self.in_front(CHROME)
        self.ask(self.ws, "deck", action="show", deck=MAIN)
        with mock.patch("dacx.keys.find_program", lambda p: p):
            self.ask(self.ws, "press", keyId="c")
        self.assertEqual(self.shown()[0], self.chrome)

    def test_a_deck_whose_app_is_not_in_front_is_refused(self):
        self.assertEqual(self.ask(self.ws, "deck", action="show", deck=self.chrome)["type"], "error")
        self.assertEqual(self.ask(self.ws, "deck", action="show", deck="nope")["type"], "error")

    def test_deleting_a_deck_that_was_left_takes_its_way_back_with_it(self):
        self.in_front(CHROME)
        self.ask(self.ws, "deck", action="show", deck=MAIN)
        self.deck.remove_deck(self.chrome)
        self.assertEqual(self.shown(), (MAIN, None))

    def test_the_main_key_takes_the_last_empty_cell(self):
        k = {}
        self.assertEqual(switch_cell([], 18), 17)
        self.assertEqual(switch_cell([k] * 17, 18), 17)
        self.assertEqual(switch_cell([k] * 4 + [None] + [k] * 13, 18), 4)
        self.assertEqual(switch_cell([k] * 20, 18), 17)


class Closing(AppControls):
    def setUp(self):
        super().setUp()
        self.deck.put(20, {"id": "c", "kind": "app", "path": CHROME})
        self.enterContext(mock.patch("dacx.keys.find_program", lambda p: p))

    def test_the_second_press_closes_every_window_of_the_app_and_no_other(self):
        self.pc.windows = [(7, CHROME), (8, NOTEPAD), (9, CHROME)]
        self.assertIn("focused", self.ask(self.ws, "press", keyId="c"))
        self.assertEqual(self.pc.closing, [])
        self.assertEqual(self.ask(self.ws, "press", keyId="c", twice=True)["closed"], 2)
        self.assertEqual(self.pc.closing, [7, 9])

    def test_two_quick_presses_on_a_closed_app_open_it_and_leave_it_open(self):
        self.ask(self.ws, "press", keyId="c")
        self.pc.windows = [(7, CHROME)]
        self.assertIn("opened", self.ask(self.ws, "press", keyId="c", twice=True))
        self.assertEqual((self.pc.closing, len(self.pc.started)), ([], 1))

    def test_an_app_that_windows_protects_says_so(self):
        self.pc.windows, self.pc.protected = [(7, CHROME)], {7}
        self.assertIn("wouldn't let", self.ask(self.ws, "press", keyId="c", twice=True)["message"])

    def test_twice_means_nothing_to_other_keys(self):
        self.ask(self.ws, "press", keyId="lock", twice=True)
        self.assertEqual(self.pc.locked, 1)


class ReadyMade(AppControls):
    def setUp(self):
        super().setUp()
        self.deck.put(0, {"id": "shut", "kind": "shortcut", "keys": [CTRL, W], "label": "Close tab",
                          "glyph": "close", "app": CHROME}, deck=self.chrome)

    def test_it_types_into_its_app(self):
        self.pc.in_front = CHROME
        self.assertEqual(self.ask(self.ws, "press", keyId="shut")["sent"], "shut")
        self.assertEqual([k for k, _ in self.pc.keys], [CTRL, W, W, CTRL])
        self.assertEqual(self.pc.front, [])

    def test_it_brings_its_app_forward_first(self):
        self.pc.windows, self.pc.in_front = [(7, CHROME)], NOTEPAD
        self.ask(self.ws, "press", keyId="shut")
        self.assertEqual(self.pc.front, [7])
        self.assertTrue(self.pc.keys)

    def test_it_types_nowhere_when_its_app_is_closed_or_stays_behind(self):
        self.pc.windows, self.pc.in_front = [(8, NOTEPAD)], NOTEPAD
        self.assertIn("isn't open", self.ask(self.ws, "press", keyId="shut")["message"])
        self.pc.windows, self.pc.stubborn = [(7, CHROME)], True
        with mock.patch.object(FakePc, "_attach_thread_input", lambda *a: 0), \
                mock.patch("ctypes.windll.user32.AttachThreadInput", lambda *a: 0):
            self.assertIn("wouldn't bring", self.ask(self.ws, "press", keyId="shut")["message"])
        self.assertEqual(self.pc.keys, [])

    def test_the_phone_gets_the_picture_and_not_the_program(self):
        self.in_front(CHROME)
        k = self.ask(self.ws, "deck", action="get")["slots"][0]
        self.assertEqual((k["glyph"], k["combo"]), ("close", "Ctrl+W"))
        self.assertNotIn(CHROME, json.dumps(k))

    def test_every_ready_made_key_is_one_the_deck_keeps_and_both_sides_can_draw(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "..", "mobile", "lib", "screens",
                               "deck_screen.dart"), encoding="utf-8") as f:
            phone = f.read()
        self.assertEqual(set(keyface.SHORTCUTS), set(SHORTCUT_GLYPHS))
        self.assertEqual([g for g in SHORTCUT_GLYPHS if f"'{g}': Icons." not in phone], [])
        for app in ready.APPS:
            first = [r for r in app.keys if r.first]
            self.assertLessEqual(len(first), 17, app.name)      # and Main, on an 18-key phone
            self.assertEqual(len({r.keys for r in app.keys}), len(app.keys), app.name)
            for r in app.keys:
                k = clean_key(ready.key_of(app, r, "x.exe"))
                self.assertEqual((k["keys"], k["label"], k.get("glyph")), (list(r.keys), r.label, r.glyph))
                self.assertEqual("app" in k, not app.everywhere)

    def test_added_keys_fill_the_empty_slots(self):
        self.deck.put(2, {"id": "x", "kind": "pc", "action": "lock"}, deck=self.chrome)
        a, b = ({"kind": "shortcut", "keys": [n], "label": str(n)} for n in (65, 66))
        self.assertEqual(self.deck.add_keys([a, b], self.chrome), 2)
        self.assertEqual([k["label"] for k in self.deck.slots(self.chrome)],
                         ["Close tab", "65", "Lock", "66"])


class Links(AppControls):
    URL = "https://github.com/BiswasMosam"

    def put(self, **more):
        return self.deck.put(20, {"id": "gh", "kind": "link", "url": self.URL, **more})

    def test_it_opens_in_its_browser_which_comes_forward(self):
        self.put(app=CHROME)
        self.pc.windows = [(7, CHROME)]
        with mock.patch("dacx.keys.find_program", lambda p: p):
            self.ask(self.ws, "press", keyId="gh")
        self.assertEqual((self.pc.started, self.pc.front), ([[CHROME, self.URL]], [7]))

    def test_without_one_it_opens_in_the_pcs_own_browser(self):
        self.put()
        self.pc.browser = r"C:\ff\firefox.exe"
        self.ask(self.ws, "press", keyId="gh")
        self.assertEqual(self.pc.started, [[r"C:\ff\firefox.exe", self.URL]])

    def test_its_icon_is_the_pages_own_asked_for_once_and_kept(self):
        self.pc.web = {self.URL: b'<link rel="icon" sizes="16x16" href="/s.png">'
                                 b'<link rel="icon" type="image/svg+xml" href="/v.svg">'
                                 b'<link rel="apple-touch-icon" href="/big.png">',
                       "https://github.com/big.png": picture()}
        self.put()
        slot = self.ask(self.ws, "deck", action="get")["slots"][20]
        self.assertEqual(slot["label"], "Github")
        self.assertNotIn("url", slot)
        self.assertIsNone(self.ask(self.ws, "deck", action="icon", keyId="gh")["png"])
        # The phone is told when it comes, and asks again.
        self.assertEqual(json.loads(self.ws.recv(timeout=5))["type"], "deck_changed")
        png = base64.b64decode(self.ask(self.ws, "deck", action="icon", keyId="gh")["png"])
        self.assertEqual(Image.open(io.BytesIO(png)).getpixel((48, 48)), (255, 0, 0, 255))
        self.assertEqual(self.pc.asked, [self.URL, "https://github.com/big.png"])
        # The next start of Dacx reads it from its folder.
        from dacx.keys import Keys
        again = Keys(self.deck, self.actions, icon_dir=os.path.join(self.user_data, "favicons"))
        self.assertEqual(again.icon(self.deck.key("gh")), png)

    def test_a_page_without_an_icon_is_not_asked_every_four_seconds(self):
        self.put()
        for _ in range(3):
            self.ask(self.ws, "deck", action="icon", keyId="gh")
        self.until(lambda: len(self.pc.asked) >= 3)
        time.sleep(0.05)
        self.assertEqual(len(self.pc.asked), 3)       # the page, favicon.ico, apple-touch-icon.png

    def test_a_dark_icon_gets_a_light_plate(self):
        self.pc.web = {"https://a.com/favicon.ico": picture((10, 10, 10, 255))}
        img = Image.open(io.BytesIO(fetch("https://a.com")))
        self.assertGreater(img.getpixel((48, 4))[0], 200)
        self.assertLess(img.getpixel((48, 48))[0], 30)

    def test_only_web_addresses(self):
        self.assertEqual(clean_url(" github.com "), "https://github.com")
        self.assertEqual(clean_url("http://192.168.1.5:8080/x"), "http://192.168.1.5:8080/x")
        for bad in ("", "hello", "file:///C:/x.exe", "javascript://a.com/%0aalert(1)", "steam://run/1",
                    "https://", 'https://a.com/" --flag', "https://a.com/a b", "https://a.com:x"):
            with self.assertRaises(ValueError, msg=bad):
                clean_url(bad)
        self.assertEqual([site_name("https://" + h) for h in ("www.youtube.com", "docs.google.com",
                                                              "web.whatsapp.com", "192.168.1.5")],
                         ["Youtube", "Docs", "Whatsapp", "192.168.1.5"])


class Trackpad(PhoneTest):
    def test_moves_clicks_and_scrolls(self):
        ws = self.pair()
        self.ask(ws, "pointer", action="move", dx=5, dy=-3)
        self.ask(ws, "pointer", action="click", button="right")
        self.ask(ws, "pointer", action="scroll", dx=0, dy=-120)
        self.assertEqual(self.pc.mouse, [(1, 5, -3, 0), (8, 0, 0, 0), (16, 0, 0, 0), (0x800, 0, 0, -120)])

    def test_a_drag_is_let_go_when_the_phone_drops(self):
        ws = self.pair()
        self.ask(ws, "pointer", action="down")
        self.ask(ws, "pointer", action="down")
        self.assertEqual(self.pc.mouse, [(2, 0, 0, 0)])
        ws.close()
        end = time.monotonic() + 3
        while len(self.pc.mouse) < 2 and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(self.pc.mouse, [(2, 0, 0, 0), (4, 0, 0, 0)])

    def test_nonsense_is_refused_and_a_jump_is_capped(self):
        ws = self.pair()
        for bad in ({"action": "move", "dx": "5"}, {"action": "move", "dx": True},
                    {"action": "click", "button": "x"}, {"action": "fly"}):
            self.assertEqual(self.ask(ws, "pointer", **bad)["type"], "error", bad)
        self.ask(ws, "pointer", action="move", dx=10**9, dy=0)
        self.assertEqual(self.pc.mouse, [(1, 2000, 0, 0)])


class GlyphsDraw(DacxTest):
    def test_each_kind_draws(self):
        for k in ({"kind": "switch", "label": "Main"}, {"kind": "page", "page": "trackpad", "label": "T"},
                  {"kind": "link", "label": "L"}, {"kind": "shortcut", "glyph": "add", "label": "A"}):
            plain = keyface.render({"kind": "?", "label": k["label"]}, 100)
            self.assertNotEqual(keyface.render(k, 100).tobytes(), plain.tobytes(), k)
