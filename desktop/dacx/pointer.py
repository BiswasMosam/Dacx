"""
The phone as a trackpad (ADR 0035): it moves the pointer by so many pixels,
clicks, holds a button down and lets it go, and scrolls. Moves go through
Windows' own pointer speed, as a mouse's do.

A button held for a drag is let go when the phone that held it drops, or the
PC would be left dragging.
"""

import ctypes
import threading

MOVE = 0x0001
_BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
WHEEL, HWHEEL = 0x0800, 0x1000
MOST = 2000          # pixels, or wheel units, in one message


def _amount(msg: dict, name: str) -> int:
    v = msg.get(name, 0)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        raise ValueError(f"{name} must be a number")
    return int(max(-MOST, min(MOST, v)))


def _send(flags: int, dx: int = 0, dy: int = 0, data: int = 0):
    ctypes.windll.user32.mouse_event(flags, dx, dy, data, 0)


class Pointer:
    def __init__(self):
        self._held: list = []
        self._lock = threading.Lock()

    def handle(self, msg: dict) -> dict:
        a = msg.get("action")
        if a in ("move", "scroll"):
            dx, dy = _amount(msg, "dx"), _amount(msg, "dy")
            if a == "move":
                if dx or dy:
                    _send(MOVE, dx, dy)
            else:
                if dy:
                    _send(WHEEL, data=dy)
                if dx:
                    _send(HWHEEL, data=dx)
            return {}
        button = msg.get("button", "left")
        if button not in _BUTTONS:
            raise ValueError(f"Unknown mouse button: {button}")
        down, up = _BUTTONS[button]
        with self._lock:
            if a == "click":
                _send(down)
                _send(up)
            elif a == "down":
                if button not in self._held:
                    self._held.append(button)
                    _send(down)
            elif a == "up":
                if button in self._held:
                    self._held.remove(button)
                    _send(up)
            else:
                raise ValueError(f"Unknown pointer action: {a}")
        return {}

    def release(self):
        """Lets go of every button still held."""
        with self._lock:
            for button in self._held:
                _send(_BUTTONS[button][1])
            self._held.clear()
