"""
System actions: volume (pycaw / Windows Core Audio), brightness
(screen-brightness-control) and media keys (ctypes). Where to find a
program is here too; what each deck key does is in keys.py.
"""

import ctypes
import os
import shutil
from typing import Optional


# ── COM init helper (pycaw needs COM on the calling thread) ──────────────────

def _com_init():
    # Multithreaded apartment, so an endpoint made on one worker thread keeps
    # working on the next. Raises if this thread already chose STA; that's fine.
    try:
        import comtypes
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except Exception:
        pass


# ── Default app list ─────────────────────────────────────────────────────────

def _first_file(*candidates: str) -> str:
    """The first candidate that exists. If none does, the first one, so the
    PC window shows a path to fix rather than nothing."""
    return next((c for c in candidates if os.path.isfile(c)), candidates[0])


def default_apps() -> list:
    # One path per app was wrong on Mosam's own PC (18 Dec 2026): VS Code was
    # the per-user install and Spotify the Microsoft Store one, so both keys
    # would have done nothing. Each app now tries where its installers put it.
    env = os.environ.get
    program_files = env("ProgramFiles", r"C:\Program Files")
    program_files_x86 = env("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = env("LOCALAPPDATA", "")
    roaming = env("APPDATA", "")
    chrome = os.path.join("Google", "Chrome", "Application", "chrome.exe")
    return [
        {"id": "chrome",   "label": "Chrome",     "path": _first_file(
            os.path.join(program_files, chrome),
            os.path.join(program_files_x86, chrome),
            os.path.join(local, chrome))},
        {"id": "vscode",   "label": "VS Code",    "path": _first_file(
            os.path.join(local, "Programs", "Microsoft VS Code", "Code.exe"),
            os.path.join(program_files, "Microsoft VS Code", "Code.exe"))},
        {"id": "explorer", "label": "Explorer",   "path": "explorer.exe"},
        {"id": "spotify",  "label": "Spotify",    "path": _first_file(
            os.path.join(roaming, "Spotify", "Spotify.exe"),
            os.path.join(local, "Microsoft", "WindowsApps", "Spotify.exe"))},
        {"id": "notepad",  "label": "Notepad",    "path": "notepad.exe"},
        {"id": "calc",     "label": "Calculator", "path": "calc.exe"},
    ]


def find_program(path: str) -> Optional[str]:
    """Where a configured app really is, or None. A path with a folder must
    exist; a bare name (explorer.exe) is looked up the way the shell would.
    Quotes (Explorer's "Copy as path" adds them) and %VARIABLES% are allowed,
    as they were when the shell read the path."""
    path = os.path.expandvars((path or "").strip().strip('"'))
    if not path:
        return None
    if path.lower().startswith("shell:appsfolder\\"):
        return path          # a Store app or a game: Windows finds it (apps.py)
    if os.path.dirname(path):
        return path if os.path.isfile(path) else None
    return shutil.which(path)


# ── Sound outputs (the Sound output key, Dacx-plan E1) ───────────────────────
# Three calls reach Windows; the tests trap and fake exactly these.

# Outputs that are no place to listen: left out when the key has no list.
_VIRTUAL = ("steam streaming", "virtual", "vb-audio", "voicemeeter", "nvidia broadcast")


def _list_outputs() -> list:
    """(id, name) for each sound output that is plugged in and on."""
    _com_init()
    import warnings
    from pycaw.constants import EDataFlow
    from pycaw.pycaw import AudioUtilities
    out = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")      # pycaw warns about devices it can't read
        for d in AudioUtilities.GetAllDevices():
            flow = AudioUtilities.GetEndpointDataFlow(d.id)
            # pycaw 20251023 gives the direction as text ('eRender'); allow the
            # enum and its number too, in case another version does.
            if d.state.value == 1 and flow in ("eRender", EDataFlow.eRender, EDataFlow.eRender.value):
                out.append((d.id, d.FriendlyName))
    return out


def _default_output() -> Optional[str]:
    _com_init()
    from pycaw.constants import EDataFlow
    from pycaw.pycaw import AudioUtilities
    return AudioUtilities.GetDeviceEnumerator().GetDefaultAudioEndpoint(EDataFlow.eRender.value, 1).GetId()


def _set_default_output(device_id: str):
    _com_init()
    from pycaw.pycaw import AudioUtilities
    AudioUtilities.SetDefaultDevice(device_id)          # every role: console, music, calls


class Actions:
    def __init__(self, user_data: str = ""):
        self._vol_ep = None   # cached IAudioEndpointVolume

    # ── Volume (pycaw → Windows Core Audio) ──────────────────────────────────

    def _endpoint(self):
        if self._vol_ep is not None:
            return self._vol_ep
        _com_init()
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        from comtypes import CLSCTX_ALL

        dev = AudioUtilities.GetSpeakers()
        if hasattr(dev, "EndpointVolume"):
            # pycaw 2025+ wraps the device and exposes the endpoint directly
            self._vol_ep = dev.EndpointVolume
        else:
            iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            self._vol_ep = iface.QueryInterface(IAudioEndpointVolume)
        return self._vol_ep

    def get_volume(self) -> int:
        try:
            _com_init()
            return round(self._endpoint().GetMasterVolumeLevelScalar() * 100)
        except Exception:
            return 50

    def get_muted(self) -> bool:
        try:
            _com_init()
            return bool(self._endpoint().GetMute())
        except Exception:
            return False

    def set_volume(self, level: int) -> dict:
        level = max(0, min(100, int(level)))
        _com_init()
        self._endpoint().SetMasterVolumeLevelScalar(level / 100.0, None)
        return {"volume": level}

    def toggle_mute(self) -> dict:
        _com_init()
        ep  = self._endpoint()
        now = ep.GetMute()
        ep.SetMute(not now, None)
        return {"muted": not now}

    def handle_volume(self, msg: dict) -> dict:
        a = msg.get("action")
        if a == "set":  return self.set_volume(msg["value"])
        if a == "up":   return self.set_volume(self.get_volume() + msg.get("step", 5))
        if a == "down": return self.set_volume(self.get_volume() - msg.get("step", 5))
        if a == "mute": return self.toggle_mute()
        raise ValueError(f"Unknown volume action: {a}")

    # ── Brightness ────────────────────────────────────────────────────────────

    # Every screen together, at one level: the knob shows one number. A screen
    # that can't be reached (no DDC/CI) doesn't stop the others; the library
    # only raises when none could be set.

    def get_brightness(self) -> int:
        try:
            import screen_brightness_control as sbc
            return [b for b in sbc.get_brightness() if b is not None][0]
        except Exception:
            return 50

    def set_brightness(self, level: int) -> dict:
        level = max(0, min(100, int(level)))
        import screen_brightness_control as sbc
        sbc.set_brightness(level)
        return {"brightness": level}

    def handle_brightness(self, msg: dict) -> dict:
        a = msg.get("action")
        if a == "get":  return {"brightness": self.get_brightness()}
        if a == "set":  return self.set_brightness(msg["value"])
        if a == "up":   return self.set_brightness(self.get_brightness() + msg.get("step", 10))
        if a == "down": return self.set_brightness(self.get_brightness() - msg.get("step", 10))
        raise ValueError(f"Unknown brightness action: {a}")

    # ── Sound output ──────────────────────────────────────────────────────────

    @staticmethod
    def outputs() -> list:
        """[{"id", "name", "on"}] for each output, the one playing marked on."""
        now = _default_output()
        return [{"id": i, "name": n, "on": i == now} for i, n in _list_outputs()]

    def next_output(self, chosen: list) -> dict:
        """Moves the sound to the next output in the key's list (its ids), or
        through every real output when the list is empty. An output in the
        list that is unplugged is skipped."""
        plugged = _list_outputs()
        names = dict(plugged)
        if chosen:
            ring = [i for i in chosen if i in names]
        else:
            ring = [i for i, n in plugged if not any(v in n.lower() for v in _VIRTUAL)]
        if not ring:
            raise RuntimeError("None of this key's sound outputs is plugged in")
        now = _default_output()
        nxt = ring[(ring.index(now) + 1) % len(ring)] if now in ring else ring[0]
        if nxt != now:
            _set_default_output(nxt)
        return {"output": names[nxt]}

    # ── Media keys (global, works for any player) ─────────────────────────────

    _MEDIA_VK = {"play_pause": 0xB3, "next": 0xB0, "prev": 0xB1}

    def media_key(self, key: str) -> dict:
        vk = self._MEDIA_VK.get(key)
        if not vk:
            raise ValueError(f"Unknown media key: {key}")
        KEYEVENTF_KEYUP = 0x0002
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        return {"ok": True}
