"""
Pairing once, for good (Dacx plan A2). Found 18 Dec 2026 by driving the real
server: a new code at every start sent the phone back to pairing every
morning (F4); wrong codes were never slowed, so all 900,000 could be tried in
about 17 minutes (F2); and a web page open in the browser could try them too
(F3).
"""

import hashlib
import logging
import os

from websockets.exceptions import ConnectionClosed, InvalidStatus

import main
from dacx import pairing
from tests.phone import PhoneTest


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Pairing(PhoneTest):
    def setUp(self):
        super().setUp()
        self.clock = FakeClock()
        self.server.pairing.clock = self.clock

    def sign_in(self, **msg) -> tuple:
        """One connection's first message. Returns the reply and the socket."""
        ws = self.connect()
        return self.send(ws, {"type": "auth", "name": "Pixel", **msg}), ws

    def pair_new_phone(self) -> str:
        reply, _ = self.sign_in(code=self.server.pairing_code, v=2)
        self.assertEqual(reply["type"], "auth_ok", reply)
        return reply["key"]

    def phones_file(self) -> str:
        with open(os.path.join(self.user_data, "phones.json"), encoding="utf-8") as f:
            return f.read()

    # ── A key per phone ───────────────────────────────────────────────────────

    def test_a_new_phone_gets_its_own_key_and_the_pc_keeps_only_its_hash(self):
        key = self.pair_new_phone()
        self.assertGreaterEqual(len(key), 40)
        saved = self.phones_file()
        self.assertNotIn(key, saved)
        self.assertIn(hashlib.sha256(key.encode()).hexdigest(), saved)
        self.assertEqual([p["name"] for p in self.server.pairing.phones()], ["Pixel"])

    def test_the_key_still_works_after_the_pc_restarts(self):
        key = self.pair_new_phone()
        old_code = self.server.pairing_code
        self.server.stop()

        # The same settings folder, a new process: a new code, the same phones.
        server, _, _ = main.build(self.user_data, port=0, host="127.0.0.1")
        server.start_background()
        self.assertTrue(server.wait_ready())
        self.addCleanup(server.stop)
        self.server = server
        self.assertNotEqual(server.pairing_code, old_code)
        reply, ws = self.sign_in(key=key, v=2)
        self.assertEqual(reply["type"], "auth_ok")
        self.assertNotIn("key", reply)
        self.assertEqual(self.ask(ws, "volume", action="set", value=12)["volume"], 12)

    def test_a_code_pairs_one_phone_only(self):
        code = self.server.pairing_code
        self.pair_new_phone()
        self.assertNotEqual(self.server.pairing_code, code)
        reply, _ = self.sign_in(code=code, v=2)
        self.assertEqual(reply, {"type": "auth_fail", "reason": "wrong_code"})

    def test_a_made_up_key_gets_nothing(self):
        self.pair_new_phone()
        reply, _ = self.sign_in(key="x" * 43, v=2)
        self.assertEqual(reply, {"type": "auth_fail", "reason": "unknown_phone"})

    def test_a_forgotten_phone_is_cut_off_and_refused(self):
        key = self.pair_new_phone()
        reply, ws = self.sign_in(key=key, v=2)
        phone_id = self.server.get_clients()[0]["phone"]

        self.assertTrue(self.server.forget_phone(phone_id))
        with self.assertRaises(ConnectionClosed):
            ws.recv(timeout=5)
        reply, _ = self.sign_in(key=key, v=2)
        self.assertEqual(reply["reason"], "unknown_phone")
        self.assertNotIn(phone_id, self.phones_file())

    def test_the_phones_name_is_tidied_before_it_is_kept(self):
        reply, _ = self.sign_in(code=self.server.pairing_code, v=2, name="Pix\x1b[31mel\n" + "7" * 80)
        self.assertEqual(reply["type"], "auth_ok")
        name = self.server.pairing.phones()[0]["name"]
        self.assertTrue(name.isprintable())
        self.assertLessEqual(len(name), 40)

    # ── Dacx Mobile 0.2.0, which knows no keys ────────────────────────────────

    def test_an_old_phone_pairs_and_reconnects_with_the_code(self):
        code = self.server.pairing_code
        first, _ = self.sign_in(code=code)
        self.assertEqual(first["type"], "auth_ok")
        self.assertNotIn("key", first)
        again, _ = self.sign_in(code=code)     # the WiFi blinked
        self.assertEqual(again["type"], "auth_ok")
        self.assertEqual(self.server.pairing_code, code)
        self.assertEqual(self.server.pairing.phones(), [])

    # ── Wrong codes ───────────────────────────────────────────────────────────

    def test_five_wrong_codes_lock_pairing_even_for_the_right_code(self):
        code = self.server.pairing_code
        wrong = str((int(code) + 1) % 900_000 + 100_000)
        for _ in range(pairing.WRONG_CODES_ALLOWED):
            self.assertEqual(self.sign_in(code=wrong, v=2)[0]["reason"], "wrong_code")
        reply, _ = self.sign_in(code=self.server.pairing_code, v=2)
        self.assertEqual(reply, {"type": "auth_fail", "reason": "locked",
                                 "retryAfter": pairing.FIRST_LOCK_SECONDS})

        # After the wait, only the new code on the screen pairs.
        self.clock.now += pairing.FIRST_LOCK_SECONDS + 1
        self.assertNotEqual(self.server.pairing_code, code)
        self.assertEqual(self.sign_in(code=code, v=2)[0]["reason"], "wrong_code")
        self.assertEqual(self.sign_in(code=self.server.pairing_code, v=2)[0]["type"], "auth_ok")

    def test_each_lock_in_a_row_lasts_twice_as_long(self):
        waits = []
        for _ in range(3):
            for _ in range(pairing.WRONG_CODES_ALLOWED):
                self.sign_in(code="000000", v=2)
            waits.append(self.sign_in(code="000000", v=2)[0]["retryAfter"])
            self.clock.now += waits[-1] + 1
        self.assertEqual(waits, [30, 60, 120])

    def test_guessing_every_code_now_takes_years(self):
        # Measured 18 Dec: 1,000 guesses in 1.15 s. Now 5 guesses per lock,
        # and the code changes at every lock.
        guesses = [g for g in (f"{100_000 + n}" for n in range(61))
                   if g != self.server.pairing_code][:60]
        answers = [self.sign_in(code=g, v=2)[0]["reason"] for g in guesses]
        self.assertEqual(answers.count("wrong_code"), pairing.WRONG_CODES_ALLOWED)
        self.assertEqual(answers.count("locked"), 60 - pairing.WRONG_CODES_ALLOWED)

    # ── Browsers ──────────────────────────────────────────────────────────────

    def test_a_web_page_cannot_connect(self):
        # Browsers always send an Origin header; the phone's socket sends none.
        # websockets 16 logs each refusal as an error with a traceback; 17.4,
        # which CI installed on 22 Dec 2026, logged no error. So the log is
        # silenced here, not asserted.
        log = logging.getLogger("websockets.server")
        self.addCleanup(log.setLevel, log.level)
        log.setLevel(logging.CRITICAL + 1)
        with self.assertRaises(InvalidStatus) as refused:
            self.connect(origin="https://example.com")
        self.assertEqual(refused.exception.response.status_code, 403)
        self.server.stop()   # a late log line is dropped before the level comes back

    # ── The file ──────────────────────────────────────────────────────────────

    def test_an_unreadable_phones_file_lets_no_phone_in(self):
        key = self.pair_new_phone()
        with open(os.path.join(self.user_data, "phones.json"), "w") as f:
            f.write("{not json")
        fresh = pairing.Pairing(os.path.join(self.user_data, "phones.json"))
        self.assertIsNone(fresh.check_key(key))
        self.assertEqual(fresh.phones(), [])
