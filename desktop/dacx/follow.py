"""
A deck per app (Dacx-plan E4, ADR 0032): while a program that has its own
deck is in front, the phones are shown that deck; any other program shows the
main deck. Dacx's own window and Windows' surfaces (desktop, taskbar, Start,
Alt+Tab) change nothing, so editing a game's deck doesn't flip the phone away.

A program must be in front for two reads in a row (0.3 s apart) before the
deck changes, so Alt+Tab doesn't swap the deck at every window it passes.
Nothing is read while there are no app decks.
"""

import threading
from typing import Callable, Optional

from . import keys
from .deck import Deck


class Follow:
    EVERY = 0.3

    def __init__(self, deck: Deck, front: Optional[Callable[[], Optional[str]]] = None):
        self._deck = deck
        # Looked up at each read, so the tests' trap on keys.front_program holds.
        self._front = front or (lambda: keys.front_program())
        self._seen: Optional[str] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def step(self):
        """One read of the window in front."""
        if not self._deck.has_app_decks():
            self._seen = None
            return
        program = self._front()
        if program is None:                 # Dacx or Windows itself: keep the deck
            self._seen = None
            return
        if program == self._seen:
            self._deck.show(self._deck.deck_for(program))
        self._seen = program

    def _run(self):
        while not self._stop.wait(self.EVERY):
            try:
                self.step()
            except Exception as e:          # a window that closed mid-read
                print(f"[Dacx] follow: {e!r}")

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True, name="dacx-follow")
        self._thread.start()

    def stop(self):
        self._stop.set()
