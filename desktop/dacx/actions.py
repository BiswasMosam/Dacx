"""
System actions: volume (pycaw / Windows Core Audio), brightness
(screen-brightness-control), app launching, and media keys (ctypes).
"""

import ctypes
import json
import os
import shutil
import subprocess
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
    if os.path.dirname(path):
        return path if os.path.isfile(path) else None
    return shutil.which(path)


class Actions:
    def __init__(self, user_data: str):
        self._config = os.path.join(user_data, "apps.json")
        self._apps   = self._load_apps()
        self._vol_ep = None   # cached IAudioEndpointVolume

    # ── App config ────────────────────────────────────────────────────────────

    def _load_apps(self) -> list:
        try:
            with open(self._config) as f:
                return json.load(f)
        except Exception:
            return default_apps()

    def save_apps(self, apps: list) -> dict:
        self._apps = apps
        with open(self._config, "w") as f:
            json.dump(apps, f, indent=2)
        return {"ok": True}

    def get_apps(self) -> list:
        return self._apps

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

    def get_brightness(self) -> int:
        try:
            import screen_brightness_control as sbc
            return sbc.get_brightness(display=0)[0]
        except Exception:
            return 50

    def set_brightness(self, level: int) -> dict:
        level = max(0, min(100, int(level)))
        import screen_brightness_control as sbc
        sbc.set_brightness(level, display=0)
        return {"brightness": level}

    def handle_brightness(self, msg: dict) -> dict:
        a = msg.get("action")
        if a == "set":  return self.set_brightness(msg["value"])
        if a == "up":   return self.set_brightness(self.get_brightness() + msg.get("step", 10))
        if a == "down": return self.set_brightness(self.get_brightness() - msg.get("step", 10))
        raise ValueError(f"Unknown brightness action: {a}")

    # ── App launcher ──────────────────────────────────────────────────────────

    def launch(self, app_id: str) -> dict:
        app = next((a for a in self._apps if a["id"] == app_id), None)
        if not app:
            raise ValueError(f'App "{app_id}" not configured')
        program = find_program(app.get("path", ""))
        if program is None:
            # Through the shell, a file that isn't there still "starts": cmd
            # prints its error to nobody, and the phone used to hear
            # "launched" while nothing opened (found 18 Dec 2026).
            name = app.get("label") or app_id
            raise FileNotFoundError(
                f"{name} isn't at {app.get('path') or 'its path'}. Fix it in Dacx on your PC."
            )
        subprocess.Popen(
            program,
            shell=True,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        return {"launched": app_id}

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
