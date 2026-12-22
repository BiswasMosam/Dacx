"""
The desktop tests never touch the real PC.

Before any test runs, everything that reaches outside this process is replaced
by a trap: starting a program, pressing a key, the speakers, the screen
brightness, the microphone, the Windows media session, Spotify, the browser,
the registry, the tray, and the PC's windows, its lock and its screen. A trap records
what was tried and raises. A test that needs one of them swaps in a fake for
its own duration (fakes.FakePc); anything it forgets lands in a trap.

Why the record as well as the raise: another project's suite once started a
real program because a patch stopped biting after the code moved (24 Nov 2026), and
Dacx's own get_volume() catches every error and answers 50. A trap that only
raised would be swallowed and the test would pass. DacxTest fails any test
that reached a trap, caught or not.

Run from desktop/:  python -m unittest discover -s tests -t . -v
"""

import ctypes
import os
import sys


def _own_desktop():
    """Gives this run a Windows desktop of its own, one that is never shown:
    the windows test_window.py opens don't flash up over what the person at
    this PC is doing, or take the keyboard from it, or from another run.

    It has to come before the imports below: pycaw's gives this thread a hidden
    window, and a thread that has one can't change desktops (error 170)."""
    user32 = ctypes.WinDLL("user32")
    user32.CreateDesktopW.restype = ctypes.c_void_p
    user32.SetThreadDesktop.argtypes = [ctypes.c_void_p]
    everything = 0x10000000     # GENERIC_ALL
    desktop = user32.CreateDesktopW(f"dacx-tests-{os.getpid()}", None, None, 0, everything, None)
    if desktop:                 # without one the windows are seen, no more
        user32.SetThreadDesktop(desktop)


if sys.platform == "win32":
    _own_desktop()

import asyncio  # noqa: E402,F401  before the Popen trap: asyncio subclasses Popen on import
import subprocess  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

import spotipy  # noqa: E402
import spotipy.oauth2  # noqa: E402

import dacx.actions as actions  # noqa: E402
import dacx.apps as apps  # noqa: E402
import dacx.favicon as favicon  # noqa: E402
import dacx.keys as keys  # noqa: E402
import dacx.live as live  # noqa: E402
import dacx.media_ctrl as media_ctrl  # noqa: E402

TRAPPED: list[str] = []


class RealPcCall(Exception):
    """A test reached the real PC."""


def _trap(what: str):
    def trap(*args, **kwargs):
        TRAPPED.append(what)
        raise RealPcCall(f"a test reached the real PC: {what}")
    return trap


class _TrappedSessionManager:
    """Stands in for winrt's GlobalSystemMediaTransportControlsSessionManager.
    A winrt type can't be patched in place, so the module's name for it is."""
    request_async = staticmethod(_trap("the media session"))


def _install():
    traps = [
        mock.patch("subprocess.Popen", _trap("started a program")),
        mock.patch("os.startfile", _trap("opened a file"), create=True),
        mock.patch("webbrowser.open", _trap("opened the browser")),
        mock.patch("webbrowser.open_new_tab", _trap("opened the browser")),
        mock.patch.object(media_ctrl, "_SessionManager", _TrappedSessionManager),
        # Reading the windows changes nothing, but a test that read the real
        # ones would pass or fail with whatever is open on this PC.
        mock.patch.object(keys, "top_windows", _trap("looked at the PC's windows")),
        mock.patch.object(keys, "front_program", _trap("looked at the window in front")),
        mock.patch.object(keys, "default_browser", _trap("asked for the default browser")),
        mock.patch.object(favicon, "_get", _trap("asked a web page for its icon")),
        # The Start menu's apps and their icons: read-only, but what this PC
        # has installed must not decide a test.
        mock.patch.object(actions, "_list_outputs", _trap("read the sound outputs")),
        mock.patch.object(actions, "_default_output", _trap("read the sound outputs")),
        mock.patch.object(actions, "_set_default_output", _trap("switched the sound output")),
        mock.patch.object(apps, "start_menu", _trap("read the Start menu")),
        # Live keys: what this PC's card, cores and clock say must not decide a test.
        mock.patch.object(live, "_gpu_reading", _trap("read the GPU")),
        mock.patch.object(live, "_cpu_times", _trap("read the CPU")),
        mock.patch.object(live, "_memory_load", _trap("read the memory")),
        mock.patch.object(live, "_clock_24h", _trap("read the clock's format")),
        mock.patch.object(live, "_now", _trap("read the clock")),
        mock.patch.object(apps, "shell_icon", _trap("read a Start menu icon")),
        mock.patch.object(spotipy.Spotify, "_internal_call", _trap("called Spotify")),
        mock.patch.object(spotipy.oauth2.SpotifyOAuth, "get_access_token", _trap("asked Spotify for a token")),
        mock.patch.object(spotipy.oauth2.SpotifyOAuth, "refresh_access_token", _trap("asked Spotify for a token")),
    ]
    if sys.platform == "win32":
        import winreg
        user32 = ctypes.windll.user32
        traps += [
            mock.patch.object(user32, "keybd_event", _trap("pressed a key"), create=True),
            mock.patch.object(user32, "mouse_event", _trap("moved the mouse"), create=True),
            mock.patch.object(user32, "SendInput", _trap("pressed a key"), create=True),
            mock.patch.object(user32, "SetForegroundWindow", _trap("brought a window forward")),
            mock.patch.object(user32, "BringWindowToTop", _trap("brought a window forward")),
            mock.patch.object(user32, "ShowWindow", _trap("brought a window forward")),
            mock.patch.object(user32, "AttachThreadInput", _trap("brought a window forward")),
            mock.patch.object(user32, "LockWorkStation", _trap("locked the PC")),
            mock.patch.object(user32, "PostMessageW", _trap("turned the screen off")),
            # Start with Windows writes here; a test that forgot its fake
            # registry would make Dacx start at the next sign-in.
            mock.patch.object(winreg, "SetValueEx", _trap("changed the registry")),
            mock.patch.object(winreg, "DeleteValue", _trap("changed the registry")),
        ]
    try:
        import pystray
        traps += [
            mock.patch.object(pystray.Icon, "run", _trap("put an icon in the tray")),
            mock.patch.object(pystray.Icon, "run_detached", _trap("put an icon in the tray")),
        ]
    except ImportError:
        pass
    try:
        from pycaw.pycaw import AudioUtilities
        traps += [
            mock.patch.object(AudioUtilities, "GetSpeakers", _trap("used the speakers")),
            mock.patch.object(AudioUtilities, "GetMicrophone", _trap("used the microphone")),
        ]
    except ImportError:
        pass   # without pycaw the real volume and mic can't be reached either
    try:
        import screen_brightness_control as sbc
        traps += [
            mock.patch.object(sbc, "get_brightness", _trap("read the brightness")),
            mock.patch.object(sbc, "set_brightness", _trap("set the brightness")),
        ]
    except ImportError:
        pass
    for t in traps:
        t.start()   # for the life of the test run, never stopped


# The real functions a trap replaces, for the tests that drive them on a fake
# Windows of their own (test_decks.FrontProgram), against a server of their own
# on this PC (test_spotify), or with a program of their own (test_keys).
_real = {"front_program": keys.front_program,
         "popen": subprocess.Popen,
         "spotify_call": spotipy.Spotify._internal_call,
         "spotify_token": spotipy.oauth2.SpotifyOAuth.get_access_token,
         "spotify_refresh": spotipy.oauth2.SpotifyOAuth.refresh_access_token}
_install()


class DacxTest(unittest.TestCase):
    """Every desktop test derives from this. A test that reached a trap fails,
    even if the code under test caught the trap's error."""

    def setUp(self):
        super().setUp()
        TRAPPED.clear()
        self.addCleanup(self._no_real_pc_calls)

    def _no_real_pc_calls(self):
        hits = sorted(set(TRAPPED))
        TRAPPED.clear()
        if hits:
            self.fail("reached the real PC: " + "; ".join(hits))
