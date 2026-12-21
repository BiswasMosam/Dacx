"""
One message from the phone, one call on the PC.

The phone names a type and an action. An app is asked for by its id and looked
up in the PC's own list, so nothing the phone sends is ever run as a path or a
command line.
"""


class Router:
    def __init__(self, actions, media, spotify):
        self._actions = actions
        self._media = media
        self._spotify = spotify

    def __call__(self, msg: dict) -> dict:
        t = msg.get("type")
        if t == "volume":     return self._actions.handle_volume(msg)
        if t == "brightness": return self._actions.handle_brightness(msg)
        if t == "launch":     return self._actions.launch(msg.get("appId", ""))
        if t == "media":      return self._media.handle(msg)
        if t == "spotify":    return self._spotify.handle(msg)
        if t == "get_state":
            return {
                "volume":     self._actions.get_volume(),
                "brightness": self._actions.get_brightness(),
                "spotify":    self._spotify.get_status(),
            }
        raise ValueError(f"Unknown command: {t}")
