"""
Dacx lives in the tray and can start with Windows (Dacx plan A4). Before this
the PC half started only by hand, so after a restart the phone had nothing to
reach until someone opened Dacx (18 Dec 2026).

The registry is a fake here: a test that wrote the real Run key would make
Dacx start at the next sign-in, and tests/__init__.py traps that.
"""

import os
import sys
import tempfile
from unittest import mock

import pystray

from dacx import autostart, tray
from tests import DacxTest


class FakeWinreg:
    """The few winreg calls autostart makes, on a dict."""
    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self):
        self.keys = {autostart.RUN_KEY}
        self.values = {}

    class _Key:
        def __init__(self, path):
            self.path = path

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def OpenKey(self, hive, path, reserved=0, access=0):
        if path not in self.keys:
            raise FileNotFoundError(path)
        return self._Key(path)

    def CreateKeyEx(self, hive, path, reserved=0, access=0):
        self.keys.add(path)
        return self._Key(path)

    def QueryValueEx(self, key, name):
        if (key.path, name) not in self.values:
            raise FileNotFoundError(name)
        return self.values[(key.path, name)], self.REG_SZ

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[(key.path, name)] = value

    def DeleteValue(self, key, name):
        if (key.path, name) not in self.values:
            raise FileNotFoundError(name)
        del self.values[(key.path, name)]


class StartWithWindows(DacxTest):
    def setUp(self):
        super().setUp()
        self.reg = FakeWinreg()
        self.enterContext(mock.patch.object(autostart, "winreg", self.reg))

    def stored(self):
        return self.reg.values.get((autostart.RUN_KEY, "Dacx"))

    def test_on_starts_this_copy_straight_to_the_tray(self):
        self.assertFalse(autostart.is_enabled())
        autostart.enable()
        self.assertEqual(self.stored(), autostart.command())
        self.assertIn(f'"{autostart.MAIN}"', self.stored())
        self.assertTrue(os.path.exists(autostart.MAIN))
        self.assertTrue(self.stored().endswith(" --tray"))
        self.assertTrue(autostart.is_enabled())

    def test_it_starts_without_a_console_window(self):
        with tempfile.TemporaryDirectory() as d:
            for exe in ("python.exe", "pythonw.exe"):
                open(os.path.join(d, exe), "w").close()
            with mock.patch.object(sys, "executable", os.path.join(d, "python.exe")):
                self.assertTrue(autostart.command().startswith(f'"{os.path.join(d, "pythonw.exe")}" '))

    def test_dacx_exe_starts_itself(self):
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", r"C:\Apps\Dacx\Dacx.exe"):
            self.assertEqual(autostart.command(), r'"C:\Apps\Dacx\Dacx.exe" --tray')

    def test_an_entry_left_by_another_copy_shows_as_off_until_ticked(self):
        self.reg.values[(autostart.RUN_KEY, "Dacx")] = r'"C:\Old\pythonw.exe" "C:\Old\main.py" --tray'
        self.assertFalse(autostart.is_enabled())
        autostart.enable()
        self.assertTrue(autostart.is_enabled())

    def test_the_case_of_a_path_does_not_matter(self):
        self.reg.values[(autostart.RUN_KEY, "Dacx")] = autostart.command().upper()
        self.assertTrue(autostart.is_enabled())

    def test_off_removes_the_entry_and_off_twice_is_fine(self):
        autostart.enable()
        autostart.disable()
        autostart.disable()
        self.assertIsNone(self.stored())
        self.assertFalse(autostart.is_enabled())


class FakeStartup:
    def __init__(self, on=False, fails=False):
        self.on, self.fails, self.calls = on, fails, []

    def is_enabled(self):
        return self.on

    def enable(self):
        self.calls.append("enable")
        if self.fails:
            raise PermissionError("denied")
        self.on = True

    def disable(self):
        self.calls.append("disable")
        self.on = False


class TrayMenu(DacxTest):
    def make(self, startup):
        self.done = []
        return tray.menu(lambda: self.done.append("open"), lambda: self.done.append("pair"),
                         lambda: self.done.append("quit"), startup=startup)

    def item(self, menu, text):
        return next(i for i in menu.items if i.text == text)

    def test_it_reads_open_pair_start_with_windows_quit(self):
        menu = self.make(FakeStartup())
        self.assertEqual([i.text for i in menu.items],
                         ["Open", "Pair a phone", "Start with Windows", pystray.Menu.SEPARATOR.text, "Quit"])

    def test_a_click_on_the_icon_opens_the_window(self):
        menu = self.make(FakeStartup())
        menu(None)                           # what pystray does on a click
        self.assertEqual(self.done, ["open"])

    def test_each_item_does_its_own_thing(self):
        menu = self.make(FakeStartup())
        for text in ("Pair a phone", "Quit", "Open"):
            self.item(menu, text)(None)
        self.assertEqual(self.done, ["pair", "quit", "open"])

    def test_start_with_windows_is_a_tick_that_flips(self):
        startup = FakeStartup()
        menu = self.make(startup)
        item = self.item(menu, "Start with Windows")
        self.assertFalse(item.checked)
        item(None)
        self.assertTrue(item.checked)
        item(None)
        self.assertFalse(item.checked)
        self.assertEqual(startup.calls, ["enable", "disable"])

    def test_a_registry_that_says_no_does_not_break_the_menu(self):
        startup = FakeStartup(fails=True)
        menu = self.make(startup)
        with mock.patch("builtins.print"):
            self.item(menu, "Start with Windows")(None)
        self.assertFalse(self.item(menu, "Start with Windows").checked)
