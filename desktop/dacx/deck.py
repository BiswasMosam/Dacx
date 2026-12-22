"""
The deck: one list of keys, kept on the PC in deck.json. It took over
apps.json on 23 Dec 2026, and an apps.json left by an older Dacx becomes the
first deck's app keys.

The phone draws what the PC sends and, when a key is pressed, sends back only
that key's id. A path or a key combination never comes from the phone, so
nothing it sends is ever run as one.

A slot is a key or None (an empty slot). Slots are in reading order: the
phone lays them out in whatever grid fits its screen.
"""

import copy
import hashlib
import json
import os
import re
import threading
import uuid
from typing import Callable, Optional

from .actions import default_apps, find_program
from .live import READINGS

PAGES = {"media": "Media", "spotify": "Spotify"}
PC_ACTIONS = {"mute_mic": "Mute mic", "screenshot": "Screenshot",
              "lock": "Lock", "screen_off": "Screen off", "sound_out": "Sound output"}
KINDS = ("page", "app", "pc", "shortcut", "brightness", "live", "steps")
# A Steps key (Dacx-plan E3): up to 8 steps, run in order on one press. The
# waits stay under the phone's 8 s wait for an answer, so it hears how it went.
STEP_KINDS = ("app", "pc", "shortcut", "wait")
MAX_STEPS = 8
WAIT_MS = (100, 5000)
MAX_WAIT_MS = 6000
# Sticky-note colours (docs/standards: the canvas look). "plain" is the dark key.
COLORS = ("plain", "orange", "yellow", "pink", "green", "blue")
MAX_SLOTS = 60

MODIFIERS = {0x10: "Shift", 0x11: "Ctrl", 0x12: "Alt", 0x5B: "Win",
             0xA0: "Shift", 0xA1: "Shift", 0xA2: "Ctrl", 0xA3: "Ctrl",
             0xA4: "Alt", 0xA5: "Alt", 0x5C: "Win"}
_KEY_NAMES = {
    0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x13: "Pause", 0x14: "Caps Lock",
    0x1B: "Esc", 0x20: "Space", 0x21: "Page Up", 0x22: "Page Down", 0x23: "End",
    0x24: "Home", 0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down",
    0x2C: "Print Screen", 0x2D: "Insert", 0x2E: "Delete",
    0x6A: "Num *", 0x6B: "Num +", 0x6D: "Num -", 0x6E: "Num .", 0x6F: "Num /",
    0x90: "Num Lock", 0x91: "Scroll Lock",
    0xAD: "Mute", 0xAE: "Volume Down", 0xAF: "Volume Up",
    0xB0: "Next Track", 0xB1: "Previous Track", 0xB2: "Stop", 0xB3: "Play/Pause",
    0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/", 0xC0: "`",
    0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
}
_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def key_name(vk: int) -> str:
    if vk in MODIFIERS:
        return MODIFIERS[vk]
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)
    if 0x60 <= vk <= 0x69:
        return f"Num {vk - 0x60}"
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    return _KEY_NAMES.get(vk, f"Key {vk:#04x}")


def combo_text(keys: list) -> str:
    """How a shortcut reads on a key: Ctrl+Shift+M."""
    return "+".join(key_name(vk) for vk in keys)


def _new_id() -> str:
    return uuid.uuid4().hex[:8]


def app_key(label: str, path: str, key_id: Optional[str] = None) -> dict:
    return {"id": key_id or _new_id(), "kind": "app", "label": label, "path": path,
            "color": "plain"}


def starting_deck(apps: Optional[list] = None) -> list:
    """The deck before anyone has changed it (Dacx-plan, block B). An
    apps.json from an older Dacx gives the app keys instead of the defaults."""
    if apps is None:
        apps = [a for a in default_apps() if a["id"] in ("chrome", "vscode", "explorer")]
    return [
        {"id": "media", "kind": "page", "page": "media", "label": "Media", "color": "orange"},
        {"id": "spotify", "kind": "page", "page": "spotify", "label": "Spotify", "color": "green"},
        *(app_key(a.get("label") or "App", a.get("path", ""), a.get("id")) for a in apps),
        {"id": "mic", "kind": "pc", "action": "mute_mic", "label": "Mute mic", "color": "plain"},
        {"id": "shot", "kind": "pc", "action": "screenshot", "label": "Screenshot", "color": "plain"},
        {"id": "bright", "kind": "brightness", "label": "Brightness", "color": "plain"},
        {"id": "lock", "kind": "pc", "action": "lock", "label": "Lock", "color": "plain"},
    ]


def clean_key(k) -> dict:
    """A key as it may be kept, or ValueError saying what is wrong with it."""
    if not isinstance(k, dict):
        raise ValueError("A key must be an object")
    kind = k.get("kind")
    if kind not in KINDS:
        raise ValueError(f"Unknown kind of key: {kind}")
    key_id = k.get("id")
    if kind == "page":
        if k.get("page") not in PAGES:
            raise ValueError(f"Unknown page: {k.get('page')}")
        key_id = k["page"]          # one key per page
    elif not (isinstance(key_id, str) and _ID.match(key_id)) or key_id in PAGES:
        key_id = _new_id()
    color = "orange" if k.get("color") == "violet" else k.get("color")   # violet was the brand colour before 22 Dec
    color = color if color in COLORS else "plain"
    label = str(k.get("label") or "").strip()[:24]
    out = {"id": key_id, "kind": kind, "label": label, "color": color}

    if kind == "page":
        out["page"] = k["page"]
        out["label"] = label or PAGES[k["page"]]
    elif kind == "app":
        path = str(k.get("path") or "").strip()
        if not path:
            raise ValueError("An app key needs a program")
        out["path"] = path
        # A Store app or a game (apps.py) is named by the picker; its id is no name.
        out["label"] = label or ("App" if path.lower().startswith("shell:appsfolder\\")
                                 else os.path.splitext(os.path.basename(path.strip('"')))[0] or "App")
    elif kind == "pc":
        if k.get("action") not in PC_ACTIONS:
            raise ValueError(f"Unknown PC action: {k.get('action')}")
        out["action"] = k["action"]
        if k["action"] == "sound_out":
            # The outputs it moves between, by Windows' id; none means every real one.
            outs = k.get("outputs") or []
            if (not isinstance(outs, list) or len(outs) > 8
                    or not all(isinstance(i, str) and 0 < len(i) < 200 for i in outs)):
                raise ValueError("A sound output key keeps up to 8 outputs")
            out["outputs"] = list(dict.fromkeys(outs))
        out["label"] = label or PC_ACTIONS[k["action"]]
    elif kind == "shortcut":
        keys = k.get("keys")
        if (not isinstance(keys, list) or not 1 <= len(keys) <= 5
                or not all(isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 254 for v in keys)):
            raise ValueError("A shortcut is one to five keys")
        mains = [v for v in keys if v not in MODIFIERS]
        if len(mains) != 1:
            raise ValueError("A shortcut needs exactly one key besides Ctrl, Shift, Alt and Win")
        # Held in order: modifiers first, the key last.
        mods = list(dict.fromkeys(v for v in keys if v in MODIFIERS))
        out["keys"] = mods + mains
        out["label"] = label or combo_text(out["keys"])
    elif kind == "brightness":
        out["label"] = label or "Brightness"
    elif kind == "live":
        if k.get("reading") not in READINGS:
            raise ValueError(f"Unknown reading: {k.get('reading')}")
        out["reading"] = k["reading"]
        out["label"] = label or READINGS[k["reading"]]
    elif kind == "steps":
        steps = k.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
            raise ValueError("A Steps key has 1 to 8 steps")
        out["steps"] = [clean_step(s) for s in steps]
        if sum(s.get("ms", 0) for s in out["steps"]) > MAX_WAIT_MS:
            raise ValueError("The waits add up to more than 6 seconds")
        out["label"] = label or "Steps"
    return out


def clean_step(s) -> dict:
    """One step of a Steps key as it may be kept: a key without its own id
    and colour, or a wait."""
    if not isinstance(s, dict) or s.get("kind") not in STEP_KINDS:
        raise ValueError("A step is an app, a PC action, a shortcut or a wait")
    if s["kind"] == "wait":
        ms = s.get("ms")
        if not (isinstance(ms, int) and not isinstance(ms, bool) and WAIT_MS[0] <= ms <= WAIT_MS[1]):
            raise ValueError("A wait is 0.1 to 5 seconds")
        return {"kind": "wait", "ms": ms}
    step = clean_key({**s, "id": None})
    del step["id"], step["color"]
    return step


def public_key(k: dict) -> dict:
    """What the phone is told about a key: enough to draw it, never a path or
    a combination to send back."""
    out = {"id": k["id"], "kind": k["kind"], "label": k["label"], "color": k["color"]}
    if k["kind"] == "page":
        out["page"] = k["page"]
    elif k["kind"] == "pc":
        out["action"] = k["action"]
    elif k["kind"] == "live":
        out["reading"] = k["reading"]
    elif k["kind"] == "steps":
        out["count"] = len(k["steps"])      # what each step does stays on the PC
    elif k["kind"] == "shortcut":
        out["combo"] = combo_text(k["keys"])
    elif k["kind"] == "app":
        # The phone caches icons by this token; a new program is a new token.
        out["icon"] = hashlib.sha1(k["path"].lower().encode()).hexdigest()[:12]
        out["missing"] = find_program(k["path"]) is None
    return out


class Deck:
    def __init__(self, user_data: Optional[str]):
        self._path = os.path.join(user_data, "deck.json") if user_data else None
        self._lock = threading.Lock()
        self._slots = self._load(user_data)
        # The grid of the phone that last asked, so the PC window can show
        # the deck as that phone lays it out.
        self.phone_grid: tuple[int, int] = (6, 3)
        self.on_changed: Optional[Callable[[], None]] = None

    # ── Keeping it ────────────────────────────────────────────────────────────

    def _load(self, user_data: Optional[str]) -> list:
        if self._path:
            try:
                with open(self._path, encoding="utf-8") as f:
                    return self._clean_slots(json.load(f).get("slots"))
            except FileNotFoundError:
                pass
            except (ValueError, AttributeError, OSError) as e:
                # Never lose his deck quietly: keep the broken file to look at.
                print(f"[Dacx] deck.json can't be read ({e}); starting a new deck")
                try:
                    os.replace(self._path, self._path + ".broken")
                except OSError:
                    pass
        apps = None
        if user_data:
            try:
                with open(os.path.join(user_data, "apps.json"), encoding="utf-8") as f:
                    apps = [a for a in json.load(f) if isinstance(a, dict) and a.get("path")]
            except (OSError, ValueError, TypeError):
                apps = None
        slots = self._clean_slots(starting_deck(apps))
        self._save(slots)
        return slots

    @staticmethod
    def _clean_slots(slots) -> list:
        if not isinstance(slots, list):
            raise ValueError("slots must be a list")
        out, seen = [], set()
        for s in slots[:MAX_SLOTS]:
            if s is None:
                out.append(None)
                continue
            k = clean_key(s)
            while k["id"] in seen:
                if k["kind"] == "page":      # a second Media key: drop it
                    k = None
                    break
                k["id"] = _new_id()
            if k:
                seen.add(k["id"])
            out.append(k)
        while out and out[-1] is None:
            out.pop()
        return out

    def _save(self, slots: list):
        if not self._path:
            return
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"v": 1, "slots": slots}, f, indent=2)
        os.replace(tmp, self._path)

    # ── Reading ───────────────────────────────────────────────────────────────

    def slots(self) -> list:
        with self._lock:
            return copy.deepcopy(self._slots)

    def key(self, key_id) -> Optional[dict]:
        with self._lock:
            k = next((k for k in self._slots if k and k["id"] == key_id), None)
            return copy.deepcopy(k)

    def public(self) -> dict:
        slots = [public_key(k) if k else None for k in self.slots()]
        rev = hashlib.sha1(json.dumps(slots, sort_keys=True).encode()).hexdigest()[:12]
        return {"rev": rev, "slots": slots}

    # ── Changing ──────────────────────────────────────────────────────────────

    def set_slots(self, slots: list):
        clean = self._clean_slots(slots)
        with self._lock:
            self._slots = clean
            self._save(clean)
        if self.on_changed:
            self.on_changed()

    def put(self, index: int, key: Optional[dict]) -> Optional[dict]:
        """Puts a key in slot index (None empties it) and returns it as kept."""
        if not 0 <= index < MAX_SLOTS:
            raise ValueError("No such slot")
        slots = self.slots()
        slots += [None] * (index + 1 - len(slots))
        slots[index] = clean_key(key) if key else None
        if key:
            # A key keeps its id when edited; the same page can't be on twice.
            others = [s for i, s in enumerate(slots) if s and i != index]
            if slots[index]["kind"] == "page" and any(s["id"] == slots[index]["id"] for s in others):
                raise ValueError(f"{PAGES[slots[index]['page']]} is already on the deck")
        self.set_slots(slots)
        return self.slots()[index] if index < len(self.slots()) else None

    def move(self, src: int, dst: int):
        """Drag a key from one slot to another; the two swap."""
        slots = self.slots()
        n = max(src, dst) + 1
        if not (0 <= src < MAX_SLOTS and 0 <= dst < MAX_SLOTS):
            raise ValueError("No such slot")
        slots += [None] * (n - len(slots))
        slots[src], slots[dst] = slots[dst], slots[src]
        self.set_slots(slots)
