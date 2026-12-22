"""
One message from the phone, one call on the PC.

A key is pressed by its id and looked up in the PC's own deck, so nothing the
phone sends is ever run as a path, a command line or a key combination.
"""

from typing import Optional

# Commands in one queue run in the order they came. Queues don't wait for each
# other, so a Spotify that takes its time never holds up a key (ADR 0034).
_QUEUES = {"press": "keys", "launch": "keys", "deck": "deck", "volume": "volume",
           "brightness": "brightness", "media": "media", "pointer": "pointer",
           "spotify": "spotify", "get_state": "spotify"}      # get_state asks Spotify too


class Router:
    def __init__(self, actions, media, spotify, keys, pointer):
        self._actions = actions
        self._media = media
        self._spotify = spotify
        self._keys = keys
        self._pointer = pointer

    def queue_of(self, msg: dict) -> Optional[str]:
        """The queue a command waits in, or None to start at once: a Steps key,
        whose second press has to be refused while the first still runs, not
        wait and then run every step again."""
        if msg.get("type") == "press" and self._keys.is_steps(msg.get("keyId")):
            return None
        return _QUEUES.get(str(msg.get("type")), "other")

    def __call__(self, msg: dict) -> dict:
        t = msg.get("type")
        if t == "press":      return self._keys.press(msg.get("keyId"), twice=msg.get("twice") is True)
        if t == "pointer":    return self._pointer.handle(msg)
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
