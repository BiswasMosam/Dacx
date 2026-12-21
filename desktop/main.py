"""
Dacx Desktop: entry point.
Builds the services, wires the phone's messages to them, and opens the window.

Importing this file starts nothing: the tests import it and call build() with
the PC's real parts (volume, keys, programs, the media session) swapped for
fakes.
"""

import ctypes
import os

from dacx.ws_server import WsServer
from dacx.actions import Actions
from dacx.spotify_ctrl import SpotifyCtrl
from dacx.media_ctrl import MediaCtrl
from dacx.pairing import Pairing
from dacx.router import Router

# ── Config ────────────────────────────────────────────────────────────────────
USER_DATA = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Dacx")


def build(user_data: str, port: int = 9876, host: str = "0.0.0.0"):
    """Everything but the window: the server, and what each message does."""
    actions = Actions(user_data)
    spotify = SpotifyCtrl(user_data)
    media   = MediaCtrl(actions)
    server  = WsServer(port, host, Pairing(os.path.join(user_data, "phones.json")))
    server.on_command = Router(actions, media, spotify)
    return server, actions, spotify


def main():
    import customtkinter as ctk
    from dacx.app_window import AppWindow

    os.makedirs(USER_DATA, exist_ok=True)
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")

    # Its own taskbar identity, so Windows shows the Dacx icon and doesn't
    # group the window under python.exe.
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BiswasMosam.Dacx")
    except Exception:
        pass

    server, actions, spotify = build(USER_DATA)
    server.start_background()

    root = AppWindow(server, actions, spotify)

    def _client_connected(info):
        root.after(0, lambda: root.on_client_connected(info))

    def _client_disconnected(cid):
        root.after(0, lambda: root.on_client_disconnected(cid))

    server.on_connect    = _client_connected
    server.on_disconnect = _client_disconnected
    # A phone used the code (it is good for one phone) or wrong codes locked
    # pairing: either way the window shows the new code and QR.
    server.pairing.on_code_changed = lambda: root.after(0, root.show_pairing_code)

    root.mainloop()


if __name__ == "__main__":
    main()
