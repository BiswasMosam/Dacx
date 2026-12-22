"""
One Dacx at a time: a second start (the desktop shortcut while Dacx sits in
the tray) shows the first one's window and leaves. Uses a real Windows event
under a name of its own, so a Dacx running on this PC is never touched.
"""

import os
import threading
import time

from dacx import single
from tests import DacxTest


class OneCopy(DacxTest):
    def setUp(self):
        super().setUp()
        self.name = f"Local\\DacxTest.{os.getpid()}.{time.perf_counter_ns()}"
        self.first = single.claim(name=self.name)
        self.shown = threading.Event()
        single.listen(self.first, self.shown.set)

    def test_the_first_copy_runs(self):
        self.assertTrue(self.first)

    def test_a_second_start_shows_the_first_window_and_leaves(self):
        self.assertIsNone(single.claim(name=self.name))
        self.assertTrue(self.shown.wait(2), "the running Dacx was never asked to show itself")

    def test_every_later_start_shows_it_again(self):
        for _ in range(2):
            self.shown.clear()
            self.assertIsNone(single.claim(name=self.name))
            self.assertTrue(self.shown.wait(2))

    def test_a_second_start_at_sign_in_leaves_quietly(self):
        self.assertIsNone(single.claim(show=False, name=self.name))
        self.assertFalse(self.shown.wait(0.3), "a start at sign-in popped the window up")
