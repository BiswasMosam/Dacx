"""
One message from the phone, one call on the PC.

A key is pressed by its id and looked up in the PC's own deck, so nothing the
phone sends is ever run as a path, a command line or a key combination.
"""


class Router:
    def __init__(self, actions, media, spotify, keys):
        self._actions = actions
        self._media = media
        self._spotify = spotify
        self._keys = keys

    def __call__(self, msg: dict) -> dict:
        t = msg.get("type")
        if t == "press":      return self._keys.press(msg.get("keyId"))
        if t == "deck":       return self._keys.handle_deck(msg)
        if t == "volume":     return self._actions.handle_volume(msg)
        if t == "brightness": return self._actions.handle_brightness(msg)
        if t == "launch":     return self._keys.launch(msg.get("appId", ""))
        if t == "media":      return self._media.handle(msg)
        if t == "spotify":    return self._spotify.handle(msg)
        if t == "get_state":
            return {
                "volume":     self._actions.get_volume(),
                "brightness": self._actions.get_brightness(),
                "spotify":    self._spotify.get_status(),
            }
        raise ValueError(f"Unknown command: {t}")
