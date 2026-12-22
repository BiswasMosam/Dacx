"""
The Sound output key (Dacx-plan E1, 22 Dec 2026): each press moves the sound
to the next output in the key's list. The outputs below are the ones plugged
in on Mosam's PC that day.
"""

from dacx.deck import clean_key, public_key
from tests import DacxTest
from tests.fakes import FakePc
from tests.phone import PhoneTest
from tests.test_deck import write_deck

MON1, STEAM, HP, MON2 = "{mon1}", "{steam}", "{xinyi}", "{mon2}"
PLUGGED = [(MON1, "L24i-4A _1 (NVIDIA High Definition Audio)"),
           (STEAM, "Speakers (Steam Streaming Speakers)"),
           (HP, "Headphones (XinYi)"),
           (MON2, "L24i-4A _2 (NVIDIA High Definition Audio)")]


class SoundOutputKey(PhoneTest):
    outputs = [HP, MON1]

    def prepare(self, user_data):
        write_deck(user_data, {"id": "out", "kind": "pc", "action": "sound_out",
                               "label": "Sound", "outputs": self.outputs})

    def make_pc(self):
        return FakePc(outputs=PLUGGED, output=HP)

    def press(self, ws):
        return self.ask(ws, "press", keyId="out")

    def test_each_press_moves_to_the_next_output_in_its_list(self):
        ws = self.pair()
        self.assertEqual(self.press(ws)["output"], "L24i-4A _1 (NVIDIA High Definition Audio)")
        self.assertEqual(self.press(ws)["output"], "Headphones (XinYi)")
        self.assertEqual(self.pc.switched, [MON1, HP])

    def test_from_an_output_not_in_its_list_it_goes_to_the_first(self):
        self.pc.output = MON2
        ws = self.pair()
        self.press(ws)
        self.assertEqual(self.pc.switched, [HP])

    def test_an_unplugged_output_is_skipped(self):
        self.pc.outputs = [o for o in PLUGGED if o[0] != MON1]
        ws = self.pair()
        self.press(ws)
        self.assertEqual(self.pc.switched, [])            # the headphones are all that's left
        self.assertEqual(self.pc.output, HP)

    def test_none_plugged_says_so_and_switches_nothing(self):
        self.pc.outputs = [o for o in PLUGGED if o[0] not in (HP, MON1)]
        ws = self.pair()
        self.assertIn("plugged in", self.press(ws)["message"])
        self.assertEqual(self.pc.switched, [])


class SoundOutputKeyWithNoList(SoundOutputKey):
    outputs = []

    def test_each_press_moves_to_the_next_output_in_its_list(self):
        # Every real output in turn; Steam's virtual speakers are skipped.
        ws = self.pair()
        for _ in range(3):
            self.press(ws)
        self.assertEqual(self.pc.switched, [MON2, MON1, HP])

    def test_from_an_output_not_in_its_list_it_goes_to_the_first(self):
        self.pc.output = STEAM
        ws = self.pair()
        self.press(ws)
        self.assertEqual(self.pc.switched, [MON1])

    def test_an_unplugged_output_is_skipped(self):
        self.pc.outputs = [o for o in PLUGGED if o[0] != MON2]
        ws = self.pair()
        self.press(ws)
        self.assertEqual(self.pc.switched, [MON1])

    def test_none_plugged_says_so_and_switches_nothing(self):
        self.pc.outputs = [o for o in PLUGGED if o[0] == STEAM]
        ws = self.pair()
        self.assertIn("plugged in", self.press(ws)["message"])
        self.assertEqual(self.pc.switched, [])


class SoundOutputSaved(DacxTest):
    def test_the_list_is_kept_once_each_and_checked(self):
        k = clean_key({"kind": "pc", "action": "sound_out", "outputs": [HP, MON1, HP]})
        self.assertEqual(k["outputs"], [HP, MON1])
        for bad in ("x", [1], [HP] * 9 + ["a"], [""]):
            with self.assertRaises(ValueError):
                clean_key({"kind": "pc", "action": "sound_out", "outputs": bad})

    def test_the_phone_is_not_told_the_pcs_device_ids(self):
        k = clean_key({"kind": "pc", "action": "sound_out", "outputs": [HP]})
        self.assertNotIn("outputs", public_key(k))
        self.assertEqual(public_key(k)["action"], "sound_out")
