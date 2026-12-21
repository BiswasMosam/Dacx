"""
The icon in the tray. Dacx lives there: closing the window hides it, the phone
still reaches the PC, and Quit is in this menu. Start with Windows is a tick in
the same menu.
"""

import os
from typing import Callable, Optional

import pystray
from PIL import Image

from . import autostart

ICON = os.path.join(os.path.dirname(__file__), "assets", "dacx.ico")


def menu(open_window: Callable[[], None], pair_phone: Callable[[], None],
         quit_app: Callable[[], None], startup=autostart) -> pystray.Menu:
    """The tray's menu. Its actions run on the tray's own thread: the callers
    hand the work to the window's thread. A click on the icon is Open."""
    def toggle(icon, item):
        try:
            startup.disable() if startup.is_enabled() else startup.enable()
        except OSError as e:
            print(f"[Dacx] Can't change Start with Windows: {e}")

    return pystray.Menu(
        pystray.MenuItem("Open", lambda icon, item: open_window(), default=True),
        pystray.MenuItem("Pair a phone", lambda icon, item: pair_phone()),
        pystray.MenuItem("Start with Windows", toggle, checked=lambda item: startup.is_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", lambda icon, item: quit_app()),
    )


def start(open_window: Callable[[], None], pair_phone: Callable[[], None],
          quit_app: Callable[[], None]) -> Optional[pystray.Icon]:
    """Puts Dacx in the tray, or returns None if it couldn't. Its thread keeps
    the process alive until stop() is called on it."""
    try:
        icon = pystray.Icon("Dacx", Image.open(ICON), "Dacx", menu(open_window, pair_phone, quit_app))
        icon.run_detached()
        return icon
    except Exception as e:
        print(f"[Dacx] No tray icon: {e}")
        return None
