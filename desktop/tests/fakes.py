"""
A fake PC for the desktop tests: the speakers, the screen, the keyboard, the
programs and the media session, each a recorder in place of the trap that
tests/__init__.py set. Use it as a context manager, or self.enterContext().
"""

import ctypes
import sys
from types import SimpleNamespace
from unittest import mock

import dacx.media_ctrl as media_ctrl

_PLAYING, _PAUSED = 4, 5   # GlobalSystemMediaTransportControlsSessionPlaybackStatus


class FakeEndpoint:
    """IAudioEndpointVolume, as far as Dacx uses it. Like the real one, it
    refuses a level outside 0.0 to 1.0 (E_INVALIDARG)."""

    def __init__(self, level: float, muted: bool):
        self.level = level
        self.muted = muted

    def GetMasterVolumeLevelScalar(self):
        return self.level

    def SetMasterVolumeLevelScalar(self, level, _context):
        if not 0.0 <= level <= 1.0:
            raise ValueError("E_INVALIDARG: volume out of range")
        self.level = level

    def GetMute(self):
        return int(self.muted)

    def SetMute(self, muted, _context):
        self.muted = bool(muted)


class FakeSession:
    """One app's media session, the way Windows reports it."""

    def __init__(self, app="Spotify.exe", title="Song", artist="Someone", playing=False):
        self.source_app_user_model_id = app
        self.title, self.artist, self.playing = title, artist, playing
        self.calls: list[str] = []

    def get_playback_info(self):
        return SimpleNamespace(playback_status=_PLAYING if self.playing else _PAUSED)

    async def try_get_media_properties_async(self):
        return SimpleNamespace(title=self.title, artist=self.artist)

    async def try_play_async(self):
        self.calls.append("play")
        self.playing = True
        return True

    async def try_pause_async(self):
        self.calls.append("pause")
        self.playing = False
        return True

    async def try_toggle_play_pause_async(self):
        self.calls.append("toggle")
        self.playing = not self.playing
        return True

    async def try_skip_next_async(self):
        self.calls.append("next")
        return True

    async def try_skip_previous_async(self):
        self.calls.append("prev")
        return True


class FakePc:
    """
    volume, muted, brightness: where the PC starts.
    session: the media session Windows reports, or None when nothing plays.
    keys: each key event sent, as (virtual key, flags).
    started: each program started.
    """

    def __init__(self, volume=40, muted=False, brightness=70, session=None):
        self.endpoint = FakeEndpoint(volume / 100, muted)
        self.brightness = brightness
        self.session = session
        self.keys: list[tuple[int, int]] = []
        self.started: list[str] = []
        self._patches = []

    @property
    def volume(self) -> int:
        return round(self.endpoint.level * 100)

    # The real calls these stand in for, with the same arguments.

    def _get_speakers(self):
        # pycaw 2025+ hands back a device with the endpoint on it. The old
        # Activate() call silently answered 50 forever (Sept 2026), so this
        # device has no Activate(): code that goes back to it fails here.
        return SimpleNamespace(EndpointVolume=self.endpoint)

    def _get_brightness(self, display=None):
        return [self.brightness]

    def _set_brightness(self, level, display=None):
        self.brightness = level

    def _keybd_event(self, vk, scan, flags, extra):
        self.keys.append((vk, flags))

    def _popen(self, args, *rest, **kwargs):
        self.started.append(args)
        return SimpleNamespace(pid=4242)

    def _session_manager(self):
        pc = self

        class FakeManager:
            @staticmethod
            async def request_async():
                return FakeManager()

            def get_current_session(self):
                return pc.session

        return FakeManager

    def __enter__(self):
        from pycaw.pycaw import AudioUtilities
        import screen_brightness_control as sbc

        self._patches = [
            mock.patch.object(AudioUtilities, "GetSpeakers", self._get_speakers),
            mock.patch.object(sbc, "get_brightness", self._get_brightness),
            mock.patch.object(sbc, "set_brightness", self._set_brightness),
            mock.patch("subprocess.Popen", self._popen),
            mock.patch.object(media_ctrl, "_SessionManager", self._session_manager()),
        ]
        if sys.platform == "win32":
            self._patches.append(
                mock.patch.object(ctypes.windll.user32, "keybd_event", self._keybd_event))
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()
        return False
