"""
Start with Windows: one value under this user's Run key, which starts this copy
of Dacx hidden in the tray when they sign in. No admin rights needed.
"""

import os
import sys

try:
    import winreg
except ImportError:          # not Windows: nothing starts with it
    winreg = None

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Dacx"
MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")


def command() -> str:
    """What Windows runs at sign-in: this copy, straight to the tray."""
    if getattr(sys, "frozen", False):            # Dacx.exe
        return f'"{sys.executable}" --tray'
    exe = sys.executable
    windowless = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(windowless):
        exe = windowless                          # no console window at sign-in
    return f'"{exe}" "{MAIN}" --tray'


def _stored():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, NAME)
    except OSError:
        return None
    return value if isinstance(value, str) else None


def is_enabled() -> bool:
    """On only when the entry starts this copy. One left by a copy that moved,
    or by the script before Dacx.exe, shows as off, and ticking it points it
    here. Paths on Windows ignore case."""
    if winreg is None:
        return False
    value = _stored()
    return value is not None and value.casefold() == command().casefold()


def enable():
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command())


def disable():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, NAME)
    except FileNotFoundError:
        pass                                      # already off
