"""
Live keys (Dacx-plan E2, 22 Dec 2026): a key whose face is a reading from the
PC. The phone asks for every reading on its deck in one message, every two
seconds while the deck is on screen.
"""

from unittest import mock

import dacx.live as live
from dacx.deck import clean_key
from tests import DacxTest
from tests.phone import PhoneTest
from tests.test_deck import write_deck
from tests.test_sound_out import HP, MON1, PLUGGED


def live_key(key_id, reading, **more):
    return {"id": key_id, "kind": "live", "reading": reading, "label": "", "color": "plain", **more}


class LiveKeys(PhoneTest):
    def prepare(self, user_data):
        write_deck(user_data,
                   live_key("temp", "gpu_temp"), live_key("gpu", "gpu_load"),
                   live_key("cpu", "cpu"), live_key("ram", "ram"), live_key("time", "clock"),
                   {"id": "mic", "kind": "pc", "action": "mute_mic", "label": "Mute mic", "color": "plain"})

    def readings(self, ws):
        return self.ask(ws, "deck", action="live")["live"]

    def test_each_live_key_gets_its_reading_in_one_message(self):
        ws = self.pair()
        self.assertEqual(self.readings(ws), {
            "temp": {"text": "56", "unit": "°C", "level": 0.56},
            "gpu": {"text": "37", "unit": "%", "level": 0.37},
            "cpu": {"text": "25", "unit": "%", "level": 0.25},
            "ram": {"text": "48", "unit": "%", "level": 0.48},
            "time": {"text": "9:05", "unit": "PM"},
        })

    def test_the_clock_follows_windows_24_hours(self):
        self.pc.clock24 = True
        ws = self.pair()
        self.assertEqual(self.readings(ws)["time"], {"text": "21:05"})

    def test_midnight_and_noon_on_a_12_hour_clock(self):
        ws = self.pair()
        self.keys.live.FRESH = 0
        self.pc.clock = (0, 7)
        self.assertEqual(self.readings(ws)["time"], {"text": "12:07", "unit": "AM"})
        self.pc.clock = (12, 0)
        self.assertEqual(self.readings(ws)["time"], {"text": "12:00", "unit": "PM"})

    def test_a_pc_without_an_nvidia_card_has_no_gpu_reading_and_the_rest_still_read(self):
        self.pc.gpu = None
        ws = self.pair()
        r = self.readings(ws)
        self.assertIsNone(r["temp"])
        self.assertIsNone(r["gpu"])
        self.assertEqual(r["ram"]["text"], "48")

    def test_a_reading_that_fails_is_none_and_the_others_still_come(self):
        ws = self.pair()
        with mock.patch.object(live, "_memory_load", side_effect=OSError("no")):
            r = self.readings(ws)
        self.assertIsNone(r["ram"])
        self.assertEqual(r["cpu"]["text"], "25")

    def test_the_cpu_is_how_busy_the_cores_were_since_the_last_ask(self):
        ws = self.pair()
        self.keys.live.FRESH = 0
        self.assertEqual(self.readings(ws)["cpu"]["text"], "25")
        self.pc.cpu = 0.9
        self.assertEqual(self.readings(ws)["cpu"]["text"], "90")

    def test_readings_out_of_range_stay_on_the_bar(self):
        self.pc.gpu = (104, 100)
        ws = self.pair()
        self.assertEqual(self.readings(ws)["temp"], {"text": "100", "unit": "°C", "level": 1.0})

    def test_two_phones_asking_at_once_share_one_reading(self):
        calls = []
        self.pc.gpu = (60, 10)
        with mock.patch.object(live, "_gpu_reading", lambda: calls.append(1) or (60, 10)):
            a, b = self.pair(), self.pair()
            self.readings(a)
            self.readings(b)
        self.assertEqual(len(calls), 1)

    def test_the_deck_does_not_change_when_a_reading_does(self):
        ws = self.pair()
        rev = self.ask(ws, "deck", action="get")["rev"]
        self.keys.live.FRESH = 0
        self.pc.gpu = (80, 99)
        self.readings(ws)
        self.assertEqual(set(self.ask(ws, "deck", action="get", rev=rev)), {"rev", "id", "type"})

    def test_the_phone_is_told_the_reading_a_key_shows_and_nothing_to_run(self):
        ws = self.pair()
        keys = self.ask(ws, "deck", action="get")["slots"]
        self.assertEqual(keys[0], {"id": "temp", "kind": "live", "reading": "gpu_temp",
                                   "label": "GPU temp", "color": "plain"})

    def test_pressing_a_live_key_reads_it_and_does_nothing_else(self):
        ws = self.pair()
        r = self.ask(ws, "press", keyId="ram")
        self.assertEqual(r["live"]["text"], "48")
        self.assertEqual((self.pc.started, self.pc.keys, self.pc.switched), ([], [], []))


class SoundOutputShowsWhereTheSoundGoes(PhoneTest):
    def prepare(self, user_data):
        write_deck(user_data, {"id": "out", "kind": "pc", "action": "sound_out",
                               "label": "Sound", "outputs": [HP, MON1]})

    def make_pc(self):
        from tests.fakes import FakePc
        return FakePc(outputs=PLUGGED, output=HP)

    def test_its_reading_is_the_playing_output_and_a_press_changes_it_at_once(self):
        ws = self.pair()
        self.assertEqual(self.ask(ws, "deck", action="live")["live"], {"out": {"text": "Headphones"}})
        self.ask(ws, "press", keyId="out")
        # Asked again straight after the press: not the name from before it.
        self.assertEqual(self.ask(ws, "deck", action="live")["live"], {"out": {"text": "L24i-4A _1"}})

    def test_the_names_are_read_once_not_every_two_seconds(self):
        ws = self.pair()
        self.keys.live.FRESH = 0
        lists = []
        real = live.actions._list_outputs
        with mock.patch.object(live.actions, "_list_outputs", lambda: lists.append(1) or real()):
            for _ in range(4):
                self.ask(ws, "deck", action="live")
        self.assertEqual(len(lists), 1)

    def test_nothing_playing_is_none(self):
        self.pc.output = None
        ws = self.pair()
        self.assertEqual(self.ask(ws, "deck", action="live")["live"], {"out": None})


class LiveKeyKept(DacxTest):
    def test_a_live_key_is_named_after_its_reading(self):
        self.assertEqual(clean_key(live_key("a", "cpu"))["label"], "CPU")
        self.assertEqual(clean_key(live_key("a", "clock", label="Time"))["label"], "Time")

    def test_an_unknown_reading_is_refused(self):
        with self.assertRaisesRegex(ValueError, "reading"):
            clean_key(live_key("a", "fan_speed"))

    def test_short_output_names(self):
        self.assertEqual(live.short_output("Headphones (XinYi)"), "Headphones")
        self.assertEqual(live.short_output("L24i-4A _2 (NVIDIA High Definition Audio)"), "L24i-4A _2")
        self.assertEqual(live.short_output("Speakers"), "Speakers")
