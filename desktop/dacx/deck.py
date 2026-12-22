"""
The deck: lists of keys, kept on the PC in deck.json. It took over
apps.json on 23 Dec 2026, and an apps.json left by an older Dacx becomes the
first deck's app keys.

Beside the main deck, each app deck follows one or more programs (ADR 0032):
while one of them is in front, the phones are shown that deck (follow.py).
The main deck stays in "slots", where an older Dacx reads it.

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
from .favicon import clean_url, site_name
from .live import READINGS

PAGES = {"media": "Media", "spotify": "Spotify", "trackpad": "Trackpad"}
PC_ACTIONS = {"mute_mic": "Mute mic", "screenshot": "Screenshot",
              "lock": "Lock", "screen_off": "Screen off", "sound_out": "Sound output"}
KINDS = ("page", "app", "pc", "shortcut", "brightness", "live", "steps", "link")
# What a shortcut key can draw in place of its combination (keyface.py, and
# deck_screen.dart on the phone).
SHORTCUT_GLYPHS = frozenset((
    "add", "close", "undo", "back", "forward", "prev", "next", "reload", "search", "star",
    "download", "upload", "globe", "private", "full", "mic", "headset", "call", "up", "down",
    "emoji", "pin", "keyboard", "play", "stop", "heart", "shuffle", "repeat", "queue", "vol_down",
    "vol_up", "record", "stream", "leave", "scene", "save", "video", "share", "terminal", "code",
    "sidebar", "split", "folder", "inbox"))
# A Steps key (Dacx-plan E3): up to 8 steps, run in order on one press. The
# waits stay under the phone's 8 s wait for an answer, so it hears how it went.
STEP_KINDS = ("app", "pc", "shortcut", "wait")
MAX_STEPS = 8
WAIT_MS = (100, 5000)
MAX_WAIT_MS = 6000
# Sticky-note colours (docs/standards: the canvas look). "plain" is the dark key.
COLORS = ("plain", "orange", "yellow", "pink", "green", "blue")
MAX_SLOTS = 60
MAIN = "main"            # the main deck's id
MAX_DECKS = 8            # app decks, besides the main one
MAX_DECK_APPS = 8        # programs one deck follows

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
        {"id": "trackpad", "kind": "page", "page": "trackpad", "label": "Trackpad", "color": "plain"},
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
        # A ready-made key's (ready.py): its picture, and the app it is for.
        if k.get("glyph") in SHORTCUT_GLYPHS:
            out["glyph"] = k["glyph"]
        if isinstance(k.get("app"), str) and 0 < len(k["app"].strip()) < 500:
            out["app"] = k["app"].strip()
    elif kind == "link":
        out["url"] = clean_url(k.get("url"))
        # The browser it opens in; without one, the PC's own choice.
        if isinstance(k.get("app"), str) and 0 < len(k["app"].strip()) < 500:
            out["app"] = k["app"].strip()
        out["label"] = label or site_name(out["url"])[:24]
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


def icon_token(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:12]


def switch_cell(slots: list, cells: int) -> int:
    """Where an app deck's Main key goes in a grid of so many cells: the last
    one, or the last empty one, or over the last key when none is empty. The
    phone works it out the same way (deck_screen.dart)."""
    for i in range(cells - 1, -1, -1):
        if i >= len(slots) or slots[i] is None:
            return i
    return cells - 1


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
        if k.get("glyph"):
            out["glyph"] = k["glyph"]
    elif k["kind"] == "link":
        out["icon"] = icon_token(k["url"])     # the address stays on the PC
    elif k["kind"] == "app":
        # The phone caches icons by this token; a new program is a new token.
        out["icon"] = icon_token(k["path"].lower())
        out["missing"] = find_program(k["path"]) is None
    return out


class Deck:
    def __init__(self, user_data: Optional[str]):
        self._path = os.path.join(user_data, "deck.json") if user_data else None
        self._lock = threading.Lock()
        self._slots, self._decks = self._load(user_data)
        # The deck the phones are shown: the main one, or an app deck's id.
        self.active = MAIN
        # The app deck left for the main one from the phone, while its program
        # is still in front: it doesn't come back by itself until that changes.
        self._left: Optional[str] = None
        # The grid of the phone that last asked, so the PC window can show
        # the deck as that phone lays it out.
        self.phone_grid: tuple[int, int] = (6, 3)
        self.on_changed: Optional[Callable[[], None]] = None

    # ── Keeping it ────────────────────────────────────────────────────────────

    def _load(self, user_data: Optional[str]) -> tuple:
        if self._path:
            try:
                with open(self._path, encoding="utf-8") as f:
                    data = json.load(f)
                return self._clean_all(data.get("slots"), data.get("decks") or [])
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
        slots = self._clean_slots(starting_deck(apps), set())
        self._save(slots, [])
        return slots, []

    @classmethod
    def _clean_all(cls, slots, decks) -> tuple:
        """The main deck and the app decks, with every key id used once
        across all of them (a press is looked up in every deck)."""
        if not isinstance(decks, list):
            raise ValueError("decks must be a list")
        seen: set = set()
        main = cls._clean_slots(slots, seen)
        out, ids = [], {MAIN}
        for d in decks[:MAX_DECKS]:
            meta = clean_deck(d)
            while meta["id"] in ids:
                meta["id"] = _new_id()
            ids.add(meta["id"])
            meta["slots"] = cls._clean_slots(d.get("slots") or [], seen)
            out.append(meta)
        return main, out

    @staticmethod
    def _clean_slots(slots, seen: set) -> list:
        """seen: the ids other decks use; this deck's are added to it. A
        Media or Spotify key may sit on every deck, but on each only once."""
        if not isinstance(slots, list):
            raise ValueError("slots must be a list")
        out, pages = [], set()
        for s in slots[:MAX_SLOTS]:
            if s is None:
                out.append(None)
                continue
            k = clean_key(s)
            if k["kind"] == "page":
                if k["id"] in pages:         # a second Media key: drop it
                    k = None
                else:
                    pages.add(k["id"])
            else:
                while k["id"] in seen:
                    k["id"] = _new_id()
                seen.add(k["id"])
            out.append(k)
        while out and out[-1] is None:
            out.pop()
        return out

    def _save(self, slots: list, decks: list):
        if not self._path:
            return
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"v": 1, "slots": slots, "decks": decks}, f, indent=2)
        os.replace(tmp, self._path)

    def tell(self):
        """Has the phones ask again: an icon arrived."""
        self._changed()

    def _changed(self):
        if self.on_changed:
            self.on_changed()

    # ── Reading ───────────────────────────────────────────────────────────────

    def _slots_of(self, deck: str) -> list:
        """Under the lock. ValueError for a deck that has gone."""
        if deck == MAIN:
            return self._slots
        for d in self._decks:
            if d["id"] == deck:
                return d["slots"]
        raise ValueError("That deck has been deleted")

    def slots(self, deck: str = MAIN) -> list:
        with self._lock:
            return copy.deepcopy(self._slots_of(deck))

    def shown(self) -> list:
        """The slots of the deck the phones are shown."""
        with self._lock:
            try:
                return copy.deepcopy(self._slots_of(self.active))
            except ValueError:
                return copy.deepcopy(self._slots)

    def key(self, key_id) -> Optional[dict]:
        """A key from any deck, the one shown first: a key pressed as the deck
        changes still does what its face said."""
        with self._lock:
            shown = self._shown_unlocked()
            for slots in [shown, self._slots] + [d["slots"] for d in self._decks]:
                k = next((k for k in slots if k and k["id"] == key_id), None)
                if k:
                    return copy.deepcopy(k)
            return None

    def _shown_unlocked(self) -> list:
        try:
            return self._slots_of(self.active)
        except ValueError:
            return self._slots

    def decks(self) -> list:
        """Each deck's id, name and the programs it follows, main first."""
        with self._lock:
            return [{"id": MAIN, "name": "Main", "apps": []}] + [
                {"id": d["id"], "name": d["name"], "apps": list(d["apps"])} for d in self._decks]

    def has_app_decks(self) -> bool:
        return bool(self._decks)

    def public(self) -> dict:
        with self._lock:
            name = next((d["name"] for d in self._decks if d["id"] == self.active), None)
            deck = {"id": self.active if name else MAIN, "name": name or "Main"}
            # The deck the phone can go to by itself: the main one from an app
            # deck, and back again.
            back = next((d["name"] for d in self._decks if d["id"] == self._left), None)
            switch = ({"id": MAIN, "name": "Main"} if name else
                      {"id": self._left, "name": back} if back else None)
        slots = [public_key(k) if k else None for k in self.shown()]
        rev = hashlib.sha1(json.dumps([deck, switch, slots], sort_keys=True).encode()).hexdigest()[:12]
        return {"rev": rev, "deck": deck, "switch": switch, "slots": slots}

    # ── Which deck the phones are shown ───────────────────────────────────────

    def deck_for(self, program: str) -> str:
        """The first app deck that follows this program, or the main one."""
        with self._lock:
            for d in self._decks:
                if any(same_program(program, a) for a in d["apps"]):
                    return d["id"]
        return MAIN

    def show(self, deck: str):
        """The program in front has this deck: shows it to the phones, who are
        told only if something changed. A deck the phone left stays left until
        another program has been in front."""
        with self._lock:
            if deck != MAIN and not any(d["id"] == deck for d in self._decks):
                deck = MAIN
            if self._left and deck == self._left:
                return
            if deck == self.active and not self._left:
                return
            self._left = None
            self.active = deck
        self._changed()

    def switch(self, deck):
        """The phone's own move: to the main deck, or back to the one it left."""
        with self._lock:
            if deck == self.active:
                return
            if deck == MAIN:
                self._left, self.active = self.active, MAIN
            elif deck and deck == self._left:
                self._left, self.active = None, deck
            else:
                raise ValueError("That deck's app isn't in front on your PC")
        self._changed()

    def back_to(self, program: str):
        """An app's key was pressed: its deck, if the phone had left it, returns."""
        if self._left and self.deck_for(program) == self._left:
            self.switch(self._left)

    # ── Changing ──────────────────────────────────────────────────────────────

    def set_slots(self, slots: list, deck: str = MAIN):
        with self._lock:
            target = self._slots_of(deck)
            others: set = set()
            for s in [self._slots] + [d["slots"] for d in self._decks]:
                if s is not target:
                    others.update(k["id"] for k in s if k and k["kind"] != "page")
            clean = self._clean_slots(slots, others)
            if deck == MAIN:
                self._slots = clean
            else:
                next(d for d in self._decks if d["id"] == deck)["slots"] = clean
            self._save(self._slots, self._decks)
            shown = deck == self.active
        if shown:
            self._changed()

    def put(self, index: int, key: Optional[dict], deck: str = MAIN) -> Optional[dict]:
        """Puts a key in slot index (None empties it) and returns it as kept."""
        if not 0 <= index < MAX_SLOTS:
            raise ValueError("No such slot")
        slots = self.slots(deck)
        slots += [None] * (index + 1 - len(slots))
        slots[index] = clean_key(key) if key else None
        if key:
            # A key keeps its id when edited; the same page can't be on twice.
            others = [s for i, s in enumerate(slots) if s and i != index]
            if slots[index]["kind"] == "page" and any(s["id"] == slots[index]["id"] for s in others):
                raise ValueError(f"{PAGES[slots[index]['page']]} is already on the deck")
        self.set_slots(slots, deck)
        kept = self.slots(deck)
        return kept[index] if index < len(kept) else None

    def move(self, src: int, dst: int, deck: str = MAIN):
        """Drag a key from one slot to another; the two swap."""
        slots = self.slots(deck)
        n = max(src, dst) + 1
        if not (0 <= src < MAX_SLOTS and 0 <= dst < MAX_SLOTS):
            raise ValueError("No such slot")
        slots += [None] * (n - len(slots))
        slots[src], slots[dst] = slots[dst], slots[src]
        self.set_slots(slots, deck)

    def add_keys(self, new: list, deck: str) -> int:
        """Puts keys in the first empty slots. Returns how many."""
        slots = self.slots(deck)
        added = 0
        for k in new:
            i = next((i for i, s in enumerate(slots) if s is None), len(slots))
            if i >= MAX_SLOTS:
                break
            slots[i:i + 1] = [clean_key(k)]
            added += 1
        if added:
            self.set_slots(slots, deck)
        return added

    def add_deck(self, name: str, program: str) -> str:
        """A new, empty deck that follows one program. Returns its id."""
        with self._lock:
            if len(self._decks) >= MAX_DECKS:
                raise ValueError(f"Dacx keeps up to {MAX_DECKS} app decks")
            taken = next((d for d in self._decks
                          if any(same_program(program, a) for a in d["apps"])), None)
            if taken:
                raise ValueError(f"{taken['name']} already follows that program")
            meta = clean_deck({"id": None, "name": name, "apps": [program]})
            meta["slots"] = []
            self._decks.append(meta)
            self._save(self._slots, self._decks)
            return meta["id"]

    def edit_deck(self, deck: str, name: Optional[str] = None, apps: Optional[list] = None):
        """Renames a deck, or changes the programs it follows."""
        with self._lock:
            d = next((d for d in self._decks if d["id"] == deck), None)
            if d is None:
                raise ValueError("That deck has been deleted")
            for other in self._decks:
                if other is not d and apps and any(
                        same_program(p, a) for p in apps for a in other["apps"]):
                    raise ValueError(f"{other['name']} already follows that program")
            meta = clean_deck({"id": d["id"], "name": d["name"] if name is None else name,
                               "apps": d["apps"] if apps is None else apps})
            d.update(meta)
            self._save(self._slots, self._decks)
            shown = deck in (self.active, self._left) and name is not None
        if shown:
            self._changed()             # the phone shows the deck's name

    def remove_deck(self, deck: str):
        with self._lock:
            self._decks = [d for d in self._decks if d["id"] != deck]
            self._save(self._slots, self._decks)
            was_shown = deck in (self.active, self._left)
            if was_shown:
                self.active, self._left = MAIN, None
        if was_shown:
            self._changed()


def clean_deck(d) -> dict:
    """An app deck's id, name and programs, as they may be kept."""
    if not isinstance(d, dict):
        raise ValueError("A deck must be an object")
    deck_id = d.get("id")
    if not (isinstance(deck_id, str) and _ID.match(deck_id)) or deck_id == MAIN:
        deck_id = _new_id()
    apps = d.get("apps")
    if (not isinstance(apps, list) or not 1 <= len(apps) <= MAX_DECK_APPS
            or not all(isinstance(a, str) and 0 < len(a.strip()) < 500 for a in apps)):
        raise ValueError(f"A deck follows 1 to {MAX_DECK_APPS} programs")
    apps = list(dict.fromkeys(a.strip() for a in apps))
    name = str(d.get("name") or "").strip()[:24] or os.path.splitext(os.path.basename(apps[0]))[0][:24]
    return {"id": deck_id, "name": name or "App", "apps": apps}


def same_program(running: str, wanted: str) -> bool:
    """A program on a deck's list, by its path or, as for app keys, its file
    name: a Store app's folder changes with each update."""
    return (os.path.normcase(running) == os.path.normcase(wanted)
            or os.path.basename(running).lower() == os.path.basename(wanted).lower())
