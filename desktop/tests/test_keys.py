"""
What each key on the phone does on the PC, driven through the real server and
the real wiring in main.build(), with a fake PC underneath.
"""

import json
import os
import time
from unittest import mock

import spotipy

from dacx.spotify_ctrl import SCOPE
from tests import _real
from tests.fakes import FakePc, FakeSession
from tests.phone import PhoneTest

VK_NEXT, KEYUP = 0xB0, 0x0002


class Knob(PhoneTest):
    def test_turning_the_knob_sets_the_volume(self):
        ws = self.pair()
        self.assertEqual(self.ask(ws, "volume", action="set", value=30)["volume"], 30)
        self.assertEqual(self.pc.volume, 30)

    def test_the_volume_stays_between_0_and_100(self):
        # A turn can overshoot, and Windows refuses a level outside the range,
        # which would show the phone an error instead of moving the knob.
        ws = self.pair()
        self.assertEqual(self.ask(ws, "volume", action="set", value=140)["volume"], 100)
        self.assertEqual(self.ask(ws, "volume", action="set", value=-5)["volume"], 0)
        self.assertEqual(self.pc.volume, 0)

    def test_a_quick_tap_mutes_and_a_second_unmutes(self):
        ws = self.pair()
        self.assertTrue(self.ask(ws, "volume", action="mute")["muted"])
        self.assertTrue(self.pc.endpoint.muted)
        self.assertFalse(self.ask(ws, "volume", action="mute")["muted"])


class KnobAt37(PhoneTest):
    def make_pc(self):
        return FakePc(volume=37)

    def test_the_knob_shows_the_real_volume_not_the_fallback(self):
        # Sept 2026: an old pycaw call failed quietly and every reading was the
        # fallback, 50. The knob looked fine and was always wrong.
        ws = self.pair()
        self.assertEqual(self.ask(ws, "media", action="state")["volume"], 37)


class MediaKeys(PhoneTest):
    def make_pc(self):
        return FakePc(session=FakeSession(title="Numb", artist="Linkin Park", playing=True))

    def test_pause_pauses_and_never_toggles(self):
        # The keyboard's media key only toggles, so a Pause built on it would
        # start music that was already paused. The media session can't.
        ws = self.pair()
        self.ask(ws, "media", action="pause")
        reply = self.ask(ws, "media", action="pause")
        self.assertEqual(self.pc.session.calls, ["pause", "pause"])
        self.assertFalse(reply["session"]["playing"])
        self.assertEqual(self.pc.keys, [])

    def test_now_playing_comes_from_the_media_session(self):
        ws = self.pair()
        reply = self.ask(ws, "media", action="state")
        self.assertEqual(reply["session"], {
            "app": "Spotify.exe", "title": "Numb", "artist": "Linkin Park", "playing": True,
        })
        self.assertEqual((reply["volume"], reply["muted"]), (40, False))


class MediaKeysWithNothingOpen(PhoneTest):
    def test_the_keyboard_media_key_is_pressed_instead(self):
        ws = self.pair()
        reply = self.ask(ws, "media", action="next")
        self.assertEqual(self.pc.keys, [(VK_NEXT, 0), (VK_NEXT, KEYUP)])
        self.assertIsNone(reply["session"])


class Brightness(PhoneTest):
    def test_every_screen_follows_the_knob(self):
        # Found 22 Dec 2026: only the main monitor changed, the second stayed.
        self.pc.screens[:] = [95, 50]
        ws = self.pair()
        self.assertEqual(self.ask(ws, "brightness", action="set", value=60)["brightness"], 60)
        self.assertEqual(self.pc.screens, [60, 60])
        self.ask(ws, "brightness", action="up", step=10)
        self.assertEqual(self.pc.screens, [70, 70])

    def test_brightness_is_set_and_kept_in_range(self):
        ws = self.pair()
        self.assertEqual(self.ask(ws, "brightness", action="set", value=55)["brightness"], 55)
        self.assertEqual(self.ask(ws, "brightness", action="up", step=60)["brightness"], 100)
        self.assertEqual(self.pc.brightness, 100)


class AppKeys(PhoneTest):
    def prepare(self, user_data):
        self.tool = os.path.join(user_data, "Tool.exe")
        open(self.tool, "wb").close()
        with open(os.path.join(user_data, "apps.json"), "w") as f:
            json.dump([
                {"id": "tool", "label": "Tool", "path": self.tool},
                {"id": "gone", "label": "Gone", "path": os.path.join(user_data, "Gone.exe")},
            ], f)

    def test_an_app_that_is_there_is_started(self):
        ws = self.pair()
        self.assertEqual(self.ask(ws, "launch", appId="tool")["launched"], "tool")
        self.assertEqual(self.pc.started, [self.tool])

    def test_a_missing_app_says_so_and_starts_nothing(self):
        # 18 Dec 2026 (F5): the shell "started" files that weren't there and
        # the phone heard "launched" while nothing opened.
        ws = self.pair()
        reply = self.ask(ws, "launch", appId="gone")
        self.assertEqual(reply["type"], "error")
        self.assertIn("Gone isn't at", reply["message"])
        self.assertEqual(self.pc.started, [])

    def test_the_phone_cannot_start_a_path(self):
        # The phone names an app by its id; the PC looks the path up itself.
        ws = self.pair()
        reply = self.ask(ws, "launch", appId=r"C:\Windows\System32\cmd.exe")
        self.assertEqual(reply["type"], "error")
        self.assertEqual(self.pc.started, [])


class StartedForReal(PhoneTest):
    """The one test that starts a program: a batch file it wrote itself, in a
    folder named with the signs cmd keeps for its own use."""

    def prepare(self, user_data):
        self.folder = os.path.join(user_data, "Tom & Jerry(x86)^2")
        os.mkdir(self.folder)
        self.tool = os.path.join(self.folder, "tool.cmd")
        with open(self.tool, "w") as f:
            f.write('@cd > "%~dp0started-in.txt"\n')
        with open(os.path.join(user_data, "apps.json"), "w") as f:
            json.dump([{"id": "tool", "label": "Tool", "path": self.tool}], f)

    def test_a_program_opens_from_any_folder_and_in_its_own(self):
        # 22 Dec 2026: cmd cut the path at the &, nothing opened, and the phone
        # heard "opened". What did open started in Dacx's folder, not its own.
        started = []

        def popen(*args, **kwargs):
            started.append(_real["popen"](*args, **kwargs))
            return started[-1]
        ws = self.pair()
        with mock.patch("subprocess.Popen", popen):
            self.assertEqual(self.ask(ws, "press", keyId="tool")["opened"], "tool")
        started[0].wait(10)
        with open(os.path.join(self.folder, "started-in.txt")) as f:
            self.assertEqual(os.path.realpath(f.read().strip()), os.path.realpath(self.folder))


class SpotifyNotLinked(PhoneTest):
    def test_the_phone_is_told_how_to_link_it(self):
        ws = self.pair()
        status = self.ask(ws, "spotify", action="status")
        self.assertEqual((status["authorized"], status["spotify"]), (False, None))
        reply = self.ask(ws, "spotify", action="play")
        self.assertEqual(reply["message"], "Spotify isn't linked. Connect it in Dacx on your PC.")


class SpotifyLinked(PhoneTest):
    def prepare(self, user_data):
        with open(os.path.join(user_data, "spotify.json"), "w") as f:
            json.dump({"clientId": "id", "clientSecret": "secret"}, f)
        with open(os.path.join(user_data, "spotify_token.cache"), "w") as f:
            json.dump({"access_token": "token", "token_type": "Bearer", "expires_in": 3600,
                       "refresh_token": "refresh", "scope": SCOPE,
                       "expires_at": int(time.time()) + 3600}, f)

    def test_a_saved_link_comes_back_when_the_pc_starts(self):
        # spotipy 2.26 deprecates the calls the restore used (22 Dec 2026);
        # the restore swallows errors, so their removal would unlink quietly.
        self.assertTrue(self.spotify.is_connected())

    def test_spotify_errors_reach_the_phone_as_sentences(self):
        no_device = spotipy.SpotifyException(
            404, -1, "Player command failed: No active device found", reason="NO_ACTIVE_DEVICE")
        ws = self.pair()
        with mock.patch.object(spotipy.Spotify, "_internal_call", side_effect=no_device):
            reply = self.ask(ws, "spotify", action="play")
        self.assertEqual(reply["message"], "No active Spotify device. Pick one in Devices.")
