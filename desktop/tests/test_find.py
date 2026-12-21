"""
The phone finds its PC (Dacx plan A3). The phone keeps the PC's address, and
the router can hand the PC a new one, after which the phone tried the old
address forever (found by reading the code, 18 Dec 2026). Now a phone whose
saved address stops answering asks the network, and the PC answers with its
id and port.
"""

import json
import os
import socket
import time

import main
from tests.phone import PhoneTest

FIND = json.dumps({"type": "find", "v": 2}).encode()


class Finding(PhoneTest):
    def look(self, payload: bytes, wait: float = 2.0):
        """One datagram to the PC, the way the phone sends it. The answer, or None."""
        s = self.enterContext(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        s.settimeout(wait)
        s.sendto(payload, ("127.0.0.1", self.server.find_port))
        try:
            return json.loads(s.recvfrom(2048)[0])
        except TimeoutError:
            return None

    def test_the_pc_answers_with_the_id_and_port_it_gave_at_pairing(self):
        paired = self.send(self.connect(), {"type": "auth", "code": self.server.pairing_code,
                                            "name": "Pixel", "v": 2})
        again = self.send(self.connect(), {"type": "auth", "key": paired["key"], "v": 2})
        here = self.look(FIND)
        self.assertEqual(here["type"], "here")
        self.assertEqual(here["port"], self.server.port)
        self.assertEqual(here["pc"], paired["pc"])
        self.assertEqual(again["pc"], paired["pc"])

    def test_its_id_stays_the_same_after_the_pc_restarts(self):
        self.send(self.connect(), {"type": "auth", "code": self.server.pairing_code, "v": 2})
        pc_id = self.look(FIND)["pc"]
        self.server.stop()

        server, _, _ = main.build(self.user_data, port=0, host="127.0.0.1")
        server.start_background()
        self.assertTrue(server.wait_ready())
        self.addCleanup(server.stop)
        self.server = server
        self.assertEqual(self.look(FIND)["pc"], pc_id)

    def test_a_pc_paired_before_ids_keeps_the_id_it_gives_out(self):
        # phones.json as Dacx wrote it before ids (A2, 22 Dec 2026): phones, no "pc".
        paired = self.send(self.connect(), {"type": "auth", "code": self.server.pairing_code, "v": 2})
        self.server.stop()
        path = os.path.join(self.user_data, "phones.json")
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
        del old["pc"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(old, f)

        ids = []
        for _ in range(2):          # two starts of the PC
            server, _, _ = main.build(self.user_data, port=0, host="127.0.0.1")
            server.start_background()
            self.assertTrue(server.wait_ready())
            self.server = server
            ids.append(self.send(self.connect(), {"type": "auth", "key": paired["key"], "v": 2})["pc"])
            self.assertEqual(self.look(FIND)["pc"], ids[-1])
            server.stop()
        self.assertEqual(ids[0], ids[1])

    def test_anything_else_gets_no_answer(self):
        for junk in (b"", b"\xff\xfe junk", b"{not json", b'["find"]',
                     json.dumps({"type": "auth", "code": "123456"}).encode()):
            self.assertIsNone(self.look(junk, wait=0.3), junk)
        self.assertEqual(self.look(FIND)["type"], "here")

    def test_a_phone_that_stops_listening_does_not_stop_the_answers(self):
        # Windows hands the PC an error for an answer that found nobody.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as gone:
            gone.sendto(FIND, ("127.0.0.1", self.server.find_port))
        time.sleep(0.3)
        self.assertEqual(self.look(FIND)["type"], "here")
