"""
Dacx Desktop: entry point.
Builds the services, wires the phone's messages to them, and opens the window
with its icon in the tray. "--tray" (how Windows starts it at sign-in) opens
nothing: Dacx waits in the tray.

Importing this file starts nothing: the tests import it and call build() with
the PC's real parts (volume, keys, programs, the media session) swapped for
fakes.
"""

import ctypes
import os
import sys

from dacx.ws_server import WsServer
from dacx.actions import Actions
from dacx.spotify_ctrl import SpotifyCtrl
from dacx.media_ctrl import MediaCtrl
from dacx.deck import Deck
from dacx.keys import Keys
from dacx.follow import Follow
from dacx.pairing import Pairing
from dacx.pointer import Pointer
from dacx.router import Router

# ── Config ────────────────────────────────────────────────────────────────────
from dacx import settings

USER_DATA = settings.user_data()      # %APPDATA%\Dacx, or DACX_HOME
PORT = settings.port()                # 9876, or DACX_PORT


def build(user_data: str, port: int = 9876, host: str = "0.0.0.0"):
    """Everything but the window: the server, and what each message does."""
    actions = Actions()
    spotify = SpotifyCtrl(user_data)
    media   = MediaCtrl(actions)
    deck    = Deck(user_data)
    server  = WsServer(port, host, Pairing(os.path.join(user_data, "phones.json")))
    keys    = Keys(deck, actions, icon_dir=os.path.join(user_data, "favicons"))
    pointer = Pointer()
    router  = Router(actions, media, spotify, keys, pointer)
    server.on_command, server.queue_of = router, router.queue_of
    server.on_gone = pointer.release      # a phone that dropped mid-drag
    # An edit in the PC window shows on the phones at once, not at their next poll.
    deck.on_changed = lambda: server.broadcast({"type": "deck_changed"})
    return server, actions, spotify, deck, keys


def main():
    import customtkinter as ctk
    from dacx import single, tray
    from dacx.app_window import AppWindow

    # Already running (in the tray, say): show that one and leave. At sign-in
    # (--tray) a second copy leaves without showing anything.
    first = single.claim(show="--tray" not in sys.argv[1:], name=single.name_for(PORT))
    if first is None:
        return

    # Dacx.exe's first start: bring the settings Store Python kept (F7).
    if not os.environ.get("DACX_HOME"):
        moved = settings.adopt_store_python(USER_DATA)
        if moved:
            print(f"[Dacx] Settings brought over from {moved}")
    os.makedirs(USER_DATA, exist_ok=True)
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")

    # Its own taskbar identity, so Windows shows the Dacx icon and doesn't
    # group the window under python.exe.
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BiswasMosam.Dacx")
    except Exception:
        pass

    server, actions, spotify, deck, keys = build(USER_DATA, PORT)
    server.start_background()
    # A deck per app: the window in front picks the deck the phones show.
    follow = Follow(deck)
    follow.start()

    root = AppWindow(server, actions, spotify, deck, keys, start_hidden="--tray" in sys.argv[1:])

    def on_window(fn):
        """Runs fn on the window's thread. The server's threads call this, and
        a phone can drop while Dacx quits, after the window has gone (found
        22 Dec 2026): then there is nothing left to show it on."""
        try:
            root.after(0, fn)
        except RuntimeError:
            pass

    server.on_connect    = lambda info: on_window(lambda: root.on_client_connected(info))
    server.on_disconnect = lambda cid: on_window(lambda: root.on_client_disconnected(cid))
    # The trackpad sends a hundred messages a second and the window shows none.
    server.on_activity   = lambda phone, msg, reply: msg.get("type") == "pointer" or on_window(
        lambda: root.phone_pressed(phone, msg, reply))
    # A phone used the code (it is good for one phone) or wrong codes locked
    # pairing: either way the window shows the new code and QR.
    server.pairing.on_code_changed = lambda: on_window(root.show_pairing_code)
    # Another start of Dacx (the desktop shortcut) brings this window back.
    single.listen(first, lambda: on_window(root.show_window))

    # The tray's menu runs on the tray's thread; the window does the work.
    icon = tray.start(open_window=lambda: root.after(0, root.show_window),
                      pair_phone=lambda: root.after(0, root.show_pairing),
                      quit_app=lambda: root.after(0, root.quit))
    if icon:
        root.close_to_tray = True
    else:
        root.no_tray()

    try:
        root.mainloop()
    finally:
        # The tray's thread would keep the process alive.
        if icon:
            icon.stop()
        follow.stop()
        server.stop()
    root.destroy()


if __name__ == "__main__":
    main()
