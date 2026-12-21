"""
Who may use this PC.

A phone pairs once, with the 6-digit code on the PC's screen. The PC answers
with a long random key, keeps only the key's hash, and shows a new code, so a
code is only ever good for one phone. From then on the phone signs in with its
key, across restarts of either side.

Until 22 Dec 2026 the code was the only secret. It was made fresh at every
start, so the phone had to pair again every morning (F4), and wrong guesses
were never slowed: all 900,000 codes could be tried in about 17 minutes (F2).
Now five wrong codes in a row lock pairing, for longer each time.

A phone from before keys (Dacx Mobile 0.2.0) still pairs with the code and
reconnects with it until the code changes: at a restart, as it always did,
and now also when another phone pairs or a lock starts.
"""

import hashlib
import hmac
import json
import math
import os
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

WRONG_CODES_ALLOWED = 5          # in a row, then pairing locks
FIRST_LOCK_SECONDS = 30          # doubles with each lock in a row
LONGEST_LOCK_SECONDS = 15 * 60

OK, WRONG, LOCKED = "ok", "wrong", "locked"


def _new_code() -> str:
    return str(secrets.randbelow(900_000) + 100_000)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def tidy_name(name) -> str:
    """A phone's name comes from the phone: printable, short, never empty."""
    text = "".join(ch for ch in str(name or "") if ch.isprintable()).strip()
    return text[:40] or "Phone"


class Pairing:
    def __init__(self, path: Optional[str], clock: Callable[[], float] = time.monotonic):
        self.path = path            # phones.json; None keeps phones in memory only
        self.clock = clock
        self.code = _new_code()
        self.on_code_changed: Optional[Callable[[], None]] = None
        self._wrong = 0             # wrong codes since the last lock or pairing
        self._locks = 0             # locks in a row
        self._locked_until = 0.0
        self._mutex = threading.Lock()   # the server's thread pairs; the window forgets
        # pc_id: this PC, for a paired phone that looks for it on the network
        # when its saved address stops answering. Not a secret: the PC tells
        # anyone who asks. Kept in phones.json from the first pairing on.
        self.pc_id, self._phones = self._load()

    # ── The code on the screen ────────────────────────────────────────────────

    def check_code(self, code) -> tuple[str, int]:
        """OK, WRONG or LOCKED, and the seconds left when locked. While locked
        even the right code is refused, so the wait can't be used to guess."""
        now = self.clock()
        if now < self._locked_until:
            return LOCKED, math.ceil(self._locked_until - now)
        if isinstance(code, str) and hmac.compare_digest(code.encode(), self.code.encode()):
            self._wrong = self._locks = 0
            return OK, 0
        self._wrong += 1
        if self._wrong >= WRONG_CODES_ALLOWED:
            self._locked_until = now + min(FIRST_LOCK_SECONDS * 2 ** self._locks,
                                           LONGEST_LOCK_SECONDS)
            self._locks += 1
            self._wrong = 0
            # A new code as well, so guesses made before a lock count for
            # nothing after it.
            self.new_code()
        return WRONG, 0

    def new_code(self):
        self.code = _new_code()
        if self.on_code_changed:
            self.on_code_changed()

    # ── Phones with keys ──────────────────────────────────────────────────────

    def add_phone(self, name) -> tuple[str, str]:
        """For a phone that just gave the right code: its id and its key. The
        key leaves this function once, in the reply; only its hash is kept."""
        key = secrets.token_urlsafe(32)
        phone = {"id": uuid.uuid4().hex[:12], "name": tidy_name(name),
                 "keyHash": _hash(key), "pairedAt": _now(), "lastSeen": _now()}
        with self._mutex:
            self._phones.append(phone)
            self._save()
        self.new_code()
        return phone["id"], key

    def check_key(self, key) -> Optional[dict]:
        """The phone this key belongs to, or None."""
        if not isinstance(key, str) or not key:
            return None
        wanted = _hash(key)
        with self._mutex:
            for phone in self._phones:
                if hmac.compare_digest(phone["keyHash"], wanted):
                    phone["lastSeen"] = _now()
                    self._save()
                    return dict(phone)
        return None

    def phones(self) -> list[dict]:
        with self._mutex:
            return [{k: p[k] for k in ("id", "name", "pairedAt", "lastSeen")}
                    for p in self._phones]

    def forget(self, phone_id: str) -> bool:
        with self._mutex:
            before = len(self._phones)
            self._phones = [p for p in self._phones if p["id"] != phone_id]
            if len(self._phones) == before:
                return False
            self._save()
            return True

    # ── phones.json ───────────────────────────────────────────────────────────

    def _load(self) -> tuple[str, list]:
        fresh = secrets.token_hex(8)
        if not self.path:
            return fresh, []
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            pc_id = data.get("pc")
            phones = [p for p in data.get("phones", [])
                      if isinstance(p, dict) and p.get("id") and p.get("keyHash")]
            # A file from before ids gets one here. It is on disk before any
            # phone hears it: a phone learns it only at a pairing or a key
            # sign-in, and both save the file.
            return (pc_id if isinstance(pc_id, str) and pc_id else fresh), phones
        except FileNotFoundError:
            return fresh, []
        except Exception:
            # An unreadable file lets no phone in. Each pairs again with the
            # code, and the next pairing writes a good file.
            return fresh, []

    def _save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"pc": self.pc_id, "phones": self._phones}, f, indent=2)
        os.replace(tmp, self.path)   # never a half-written file
