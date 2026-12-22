"""
A fake PC for the desktop tests: the speakers, the microphone, the screen, the
keyboard, the programs, their windows and the media session, each a recorder in place of the trap that
tests/__init__.py set. Use it as a context manager, or self.enterContext().
"""

import ctypes
import sys
from types import SimpleNamespace
from unittest import mock

import dacx.actions as actions
import dacx.favicon as favicon
import dacx.keys as keys
import dacx.live as live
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
    volume, muted, brightness: where the PC starts. brightness may be a list,
        one level per screen (the first is the main one).
    session: the media session Windows reports, or None when nothing plays.
    keys: each key event sent, as (virtual key, flags).
    started: each program started.
    windows: (window, program path) for each window on the taskbar.
    minimised: the windows that are minimised.
    stubborn: Windows refuses to bring a window forward until Dacx joins
        the input of the app in front (what it does to a background app).
    front: each window brought forward, in order. restored: each un-minimised.
    mic: the microphone's endpoint, or None for a PC without one.
    locked, screen_off: how many times each was asked for.
    outputs: (id, name) for each sound output plugged in; output: the one
        playing; switched: each output the sound was moved to.
    gpu: (°C, load %) of the NVIDIA card, or None for a PC without one.
    cpu: the share of time the cores are busy, 0 to 1. memory: % in use.
    clock: (hour, minute) on the PC; clock24: Windows shows 24 hours.
    in_front: the program of the window in front (None: Dacx or Windows itself).
        Bringing a window forward changes it.
    closing: each window asked to close. protected: windows that refuse.
    mouse: each mouse event sent, as (flags, dx, dy, data).
    browser: the PC's default browser. web: address -> bytes, what the web
        answers a page's icon with; asked: each address asked for.
    log: everything above that a key did, in order, for Steps keys: ("start",
        program), ("key", vk) for each key let go, ("lock",), ("wait", seconds).
    on_wait: called at a Steps key's wait, in place of sleeping.
    """

    def __init__(self, volume=40, muted=False, brightness=70, session=None,
                 windows=(), minimised=(), stubborn=False, mic_muted=False, mic=True,
                 outputs=(), output=None, gpu=(56, 37), cpu=0.25, memory=48,
                 clock=(21, 5), clock24=False):
        self.endpoint = FakeEndpoint(volume / 100, muted)
        self.screens = list(brightness) if isinstance(brightness, (list, tuple)) else [brightness]
        self.session = session
        self.keys: list[tuple[int, int]] = []
        self.started: list[str] = []
        self.windows = list(windows)
        self.minimised = set(minimised)
        self.stubborn = stubborn
        self.joined = False
        self.front: list[int] = []
        self.restored: list[int] = []
        self.mic = FakeEndpoint(1.0, mic_muted) if mic else None
        self.locked = 0
        self.outputs = list(outputs)
        self.output = output
        self.switched: list[str] = []
        self.gpu, self.cpu, self.memory = gpu, cpu, memory
        self.clock, self.clock24 = clock, clock24
        self.log: list[tuple] = []
        self.on_wait = None
        self._ticks = self._idle = 0   # the cores' clocks, in 100 ns: one second a read
        self.screen_off = 0
        self.in_front = None
        self.closing: list[int] = []
        self.protected: set = set()
        self.mouse: list[tuple] = []
        self.browser = None
        self.web: dict = {}
        self.asked: list[str] = []
        self._patches = []

    @property
    def brightness(self) -> int:
        return self.screens[0]

    @property
    def volume(self) -> int:
        return round(self.endpoint.level * 100)

    # The real calls these stand in for, with the same arguments.

    def _get_speakers(self):
        # pycaw 2025+ hands back a device with the endpoint on it. The old
        # Activate() call silently answered 50 forever (Sept 2026), so this
        # device has no Activate(): code that goes back to it fails here.
        return SimpleNamespace(EndpointVolume=self.endpoint)

    # screen_brightness_control: display=None means every screen.
    def _get_brightness(self, display=None):
        return list(self.screens) if display is None else [self.screens[display]]

    def _set_brightness(self, level, display=None):
        for i in (range(len(self.screens)) if display is None else [display]):
            self.screens[i] = level

    def _keybd_event(self, vk, scan, flags, extra):
        self.keys.append((vk, flags))
        if flags & keys.KEYEVENTF_KEYUP:
            self.log.append(("key", vk))

    def _pause(self, seconds):
        self.log.append(("wait", seconds))
        if self.on_wait:
            self.on_wait()

    def _popen(self, args, *rest, **kwargs):
        program = args.strip('"') if isinstance(args, str) else args    # quoted for the shell
        self.started.append(program)
        self.log.append(("start", program))
        return SimpleNamespace(pid=4242)

    def _set_output(self, device_id):
        self.switched.append(device_id)
        self.output = device_id

    def _cpu_times(self):
        self._ticks += 10_000_000
        self._idle += round(10_000_000 * (1 - self.cpu))
        return self._idle, self._ticks

    def _now(self):
        import time
        return time.struct_time((2026, 12, 22, *self.clock, 0, 1, 356, 0))

    def _get_microphone(self):
        return None if self.mic is None else SimpleNamespace(EndpointVolume=self.mic)

    def _set_foreground(self, hwnd):
        if self.stubborn and not self.joined:
            return 0
        self.front.append(hwnd)
        self.in_front = dict(self.windows).get(hwnd, self.in_front)
        return 1

    def _show_window(self, hwnd, cmd):
        if cmd == keys.SW_RESTORE:
            self.minimised.discard(hwnd)
            self.restored.append(hwnd)
        return 1

    def _attach_thread_input(self, mine, theirs, attach):
        self.joined = bool(attach)
        return 1

    def _lock(self):
        self.locked += 1
        self.log.append(("lock",))
        return 1

    def _post_message(self, hwnd, msg, wparam, lparam):
        if (hwnd, msg, wparam, lparam) == (0xFFFF, 0x0112, 0xF170, 2):
            self.screen_off += 1
        if msg == keys.WM_CLOSE:
            if hwnd in self.protected:
                return 0
            self.closing.append(hwnd)
        return 1

    def _mouse_event(self, flags, dx, dy, data, extra):
        self.mouse.append((flags, dx, dy, data))

    def _web(self, url):
        self.asked.append(url)
        if url not in self.web:
            raise OSError("HTTP Error 404")
        return self.web[url], url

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
            mock.patch.object(AudioUtilities, "GetMicrophone", self._get_microphone),
            mock.patch.object(keys, "top_windows", lambda: list(self.windows)),
            mock.patch.object(keys, "front_program", lambda: self.in_front),
            mock.patch.object(keys, "default_browser", lambda: self.browser),
            mock.patch.object(keys, "_hold", lambda s: None),
            mock.patch.object(favicon, "_get", self._web),
            mock.patch.object(actions, "_list_outputs", lambda: list(self.outputs)),
            mock.patch.object(actions, "_default_output", lambda: self.output),
            mock.patch.object(actions, "_set_default_output", self._set_output),
            mock.patch.object(live, "_gpu_reading", lambda: self.gpu),
            mock.patch.object(live, "_cpu_times", self._cpu_times),
            mock.patch.object(live, "_memory_load", lambda: self.memory),
            mock.patch.object(live, "_clock_24h", lambda: self.clock24),
            mock.patch.object(live, "_now", self._now),
            mock.patch.object(live, "_wait", lambda s: None),
            mock.patch.object(keys, "_pause", self._pause),
            mock.patch.object(sbc, "get_brightness", self._get_brightness),
            mock.patch.object(sbc, "set_brightness", self._set_brightness),
            mock.patch("subprocess.Popen", self._popen),
            mock.patch.object(media_ctrl, "_SessionManager", self._session_manager()),
        ]
        if sys.platform == "win32":
            user32 = ctypes.windll.user32
            self._patches += [
                mock.patch.object(user32, "keybd_event", self._keybd_event),
                mock.patch.object(user32, "mouse_event", self._mouse_event),
                mock.patch.object(user32, "IsIconic", lambda h: int(h in self.minimised)),
                mock.patch.object(user32, "ShowWindow", self._show_window),
                mock.patch.object(user32, "SetForegroundWindow", self._set_foreground),
                mock.patch.object(user32, "BringWindowToTop", lambda h: 1),
                mock.patch.object(user32, "GetForegroundWindow", lambda: 999),
                mock.patch.object(user32, "GetWindowThreadProcessId", lambda h, p: 77),
                mock.patch.object(user32, "AttachThreadInput", self._attach_thread_input),
                mock.patch.object(user32, "LockWorkStation", self._lock),
                mock.patch.object(user32, "PostMessageW", self._post_message),
            ]
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()
        return False
