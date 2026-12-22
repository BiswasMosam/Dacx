"""
What a key does on the PC when the phone presses it, by kind:

    app         opens the program, or brings its window forward if it is open;
                pressed twice, closes it
    link        opens a web page in the browser
    pc          mute mic, screenshot, lock, screen off
    shortcut    holds the recorded keys down and lets them go, in order
    brightness  (the phone turns it with the brightness command)
    live        nothing: its face is a reading (live.py), asked for apart
    steps       each of its steps in order: an app, a PC action, a shortcut or a wait
    page        nothing here: Media, Spotify and Trackpad are pages on the phone

Every call that reaches Windows is trapped in the tests (tests/__init__.py)
and faked where a test needs it (tests/fakes.py).
"""

import base64
import ctypes
import io
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes as wt
from typing import Optional

from .actions import _com_init, find_program
from .apps import icon_of, is_shell, runs_from
from .deck import Deck, icon_token
from . import favicon
from .live import Live

KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 0x0001, 0x0002
# Keys Windows wants flagged as extended, or they arrive as their numpad twin.
_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E,
             0x5B, 0x5C, 0x6F, 0x90, 0xA3, 0xA5}
VK_LWIN, VK_SNAPSHOT = 0x5B, 0x2C
SW_RESTORE = 9
WM_CLOSE = 0x0010
HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER = 0xFFFF, 0x0112, 0xF170

# Read-only Windows calls get their own DLL handles, so their argtypes don't
# change the shared ctypes.windll functions the window also calls.
if sys.platform == "win32":
    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _g32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _s32 = ctypes.WinDLL("shell32", use_last_error=True)
    _dwm = ctypes.WinDLL("dwmapi")
    _ENUM = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    _u32.EnumWindows.argtypes = [_ENUM, wt.LPARAM]
    _u32.EnumChildWindows.argtypes = [wt.HWND, _ENUM, wt.LPARAM]
    _u32.IsWindowVisible.argtypes = [wt.HWND]
    _u32.GetWindow.argtypes = [wt.HWND, wt.UINT]
    _u32.GetWindow.restype = wt.HWND
    _u32.GetWindowTextLengthW.argtypes = [wt.HWND]
    _u32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
    _u32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    _u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    _u32.GetForegroundWindow.restype = wt.HWND
    _u32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
    _u32.GetAncestor.restype = wt.HWND
    _k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    _k32.OpenProcess.restype = wt.HANDLE
    _k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    _k32.CloseHandle.argtypes = [wt.HANDLE]
    _dwm.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
    _s32.SHDefExtractIconW.argtypes = [wt.LPCWSTR, ctypes.c_int, wt.UINT,
                                       ctypes.POINTER(wt.HICON), ctypes.POINTER(wt.HICON), wt.UINT]
    _s32.SHDefExtractIconW.restype = ctypes.c_long
    _u32.DestroyIcon.argtypes = [wt.HICON]
    _u32.GetIconInfo.argtypes = [wt.HICON, ctypes.c_void_p]
    _u32.GetDC.argtypes = [wt.HWND]
    _u32.GetDC.restype = wt.HDC
    _u32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    _g32.GetObjectW.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p]
    _g32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p,
                               ctypes.c_void_p, wt.UINT]
    _g32.DeleteObject.argtypes = [wt.HANDLE]

_pause = time.sleep        # a Steps key's wait; the tests record it instead
_hold = time.sleep         # how long a combination stays down
HOLD = 0.03                # OBS and many games look at the keyboard every 16 to 25 ms
_typing = threading.Lock()  # one key combination at a time

# The desktop and the taskbar belong to explorer.exe, but they are not the
# File Explorer window an Explorer key should bring forward.
_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


def _process_path(pid: int) -> Optional[str]:
    h = _k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(len(buf))
        if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return None
    finally:
        _k32.CloseHandle(h)


def top_windows() -> list:
    """(window, program path) for each window the taskbar shows."""
    found = []

    def visit(hwnd, _):
        if not _u32.IsWindowVisible(hwnd) or _u32.GetWindow(hwnd, 4):   # GW_OWNER
            return True
        if not _u32.GetWindowTextLengthW(hwnd):
            return True
        if _u32.GetWindowLongW(hwnd, -20) & 0x80:                        # WS_EX_TOOLWINDOW
            return True
        cls = ctypes.create_unicode_buffer(64)
        _u32.GetClassNameW(hwnd, cls, 64)
        if cls.value in _SHELL_CLASSES:
            return True
        cloaked = wt.DWORD()
        # Cloaked: on another virtual desktop, or a Store app's hidden frame.
        if _dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4) == 0 and cloaked.value:
            return True
        pid = wt.DWORD()
        _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        path = _process_path(pid.value)
        if path and os.path.basename(path).lower() == "applicationframehost.exe":
            path = _hosted_app(hwnd, pid.value) or path
        if path:
            found.append((hwnd, path))
        return True

    _u32.EnumWindows(_ENUM(visit), 0)
    return found


# Windows' own surfaces: while one is in front, the deck in front stays
# (ADR 0032). Alt+Tab, the Start menu and search pass through them at every switch.
_SHELL_PROGRAMS = {"startmenuexperiencehost.exe", "searchhost.exe", "searchapp.exe",
                   "shellexperiencehost.exe", "lockapp.exe", "textinputhost.exe"}


def front_program() -> Optional[str]:
    """The program of the window in front, or None while that is Dacx
    itself, the desktop, the taskbar or another part of Windows: then the
    phones keep the deck they have."""
    hwnd = _u32.GetForegroundWindow()
    if not hwnd:
        return None
    hwnd = _u32.GetAncestor(hwnd, 3) or hwnd          # GA_ROOTOWNER: a dialog's app
    cls = ctypes.create_unicode_buffer(64)
    _u32.GetClassNameW(hwnd, cls, 64)
    if cls.value in _SHELL_CLASSES:
        return None
    pid = wt.DWORD()
    _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        return None
    path = _process_path(pid.value)
    base = os.path.basename(path or "").lower()
    if base == "applicationframehost.exe":
        path = _hosted_app(hwnd, pid.value)
        base = os.path.basename(path or "").lower()
    # explorer.exe is File Explorer only in its own windows; otherwise it is Alt+Tab or the shell.
    if not path or base in _SHELL_PROGRAMS or (base == "explorer.exe" and cls.value != "CabinetWClass"):
        return None
    return path


def _hosted_app(frame, host_pid: int) -> Optional[str]:
    """A Store app like Calculator draws inside a window that belongs to
    ApplicationFrameHost.exe; the app's own process owns a window inside it
    (found 22 Dec 2026: a second press opened a second Calculator)."""
    inner = []

    def visit(child, _):
        pid = wt.DWORD()
        _u32.GetWindowThreadProcessId(child, ctypes.byref(pid))
        if pid.value != host_pid:
            inner.append(_process_path(pid.value))
            return False
        return True

    _u32.EnumChildWindows(frame, _ENUM(visit), 0)
    return inner[0] if inner else None


def _same_program(running: str, wanted: str) -> bool:
    # A Store app runs from WindowsApps under a long folder name, not from the
    # alias in %LOCALAPPDATA% its key points at, so the file name decides.
    return (os.path.normcase(running) == os.path.normcase(wanted)
            or os.path.basename(running).lower() == os.path.basename(wanted).lower())


def bring_forward(hwnd: int) -> bool:
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    if user32.SetForegroundWindow(hwnd):
        return True
    # Windows lets only the app you last used take the front. Joining that
    # app's input for a moment counts as being it.
    front = user32.GetForegroundWindow()
    theirs = user32.GetWindowThreadProcessId(front, None)
    mine = ctypes.windll.kernel32.GetCurrentThreadId()
    joined = theirs and theirs != mine and user32.AttachThreadInput(mine, theirs, True)
    try:
        user32.BringWindowToTop(hwnd)
        return bool(user32.SetForegroundWindow(hwnd))
    finally:
        if joined:
            user32.AttachThreadInput(mine, theirs, False)


def press_keys(vks: list):
    """Holds each key down in order, then lets them go in reverse. One
    combination at a time: a shortcut pressed while a Steps key types its own
    (or on another phone) would otherwise land inside the other's Ctrl."""
    user32 = ctypes.windll.user32
    with _typing:
        for vk in vks:
            user32.keybd_event(vk, 0, KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED else 0, 0)
        _hold(HOLD)
        for vk in reversed(vks):
            user32.keybd_event(vk, 0, (KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED else 0) | KEYEVENTF_KEYUP, 0)


def default_browser() -> Optional[str]:
    """The program Windows opens web pages in."""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(len(buf))
        # ASSOCSTR_EXECUTABLE
        if ctypes.WinDLL("shlwapi").AssocQueryStringW(0, 2, "https", "open", buf, ctypes.byref(size)) == 0:
            return buf.value if os.path.isfile(buf.value) else None
    except OSError:
        pass
    return None


def _mic_endpoint():
    _com_init()
    from pycaw.pycaw import AudioUtilities
    mic = AudioUtilities.GetMicrophone()
    if mic is None:
        raise RuntimeError("This PC has no microphone")
    ep = getattr(mic, "EndpointVolume", None)
    return ep if ep is not None else AudioUtilities.CreateDevice(mic).EndpointVolume


def app_icon(path: str, size: int = 96) -> Optional[bytes]:
    """The program's own icon as a PNG, or None (a Store app's alias has none
    to read; the key then shows its letter)."""
    program = find_program(path)
    if not program or sys.platform != "win32":
        return None
    icon = wt.HICON()
    if _s32.SHDefExtractIconW(program, 0, 0, ctypes.byref(icon), None, size) != 0 or not icon:
        return None
    try:
        return _icon_png(icon)
    except OSError:
        return None
    finally:
        _u32.DestroyIcon(icon)


class _ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                ("hbmMask", wt.HBITMAP), ("hbmColor", wt.HBITMAP)]


class _BITMAP(ctypes.Structure):
    _fields_ = [("bmType", wt.LONG), ("bmWidth", wt.LONG), ("bmHeight", wt.LONG),
                ("bmWidthBytes", wt.LONG), ("bmPlanes", wt.WORD), ("bmBitsPixel", wt.WORD),
                ("bmBits", ctypes.c_void_p)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


def _bitmap_rgba(hbm, w: int, h: int) -> bytes:
    head = _BITMAPINFOHEADER(biSize=ctypes.sizeof(_BITMAPINFOHEADER), biWidth=w, biHeight=-h,
                             biPlanes=1, biBitCount=32, biCompression=0)
    buf = ctypes.create_string_buffer(w * h * 4)
    dc = _u32.GetDC(None)
    try:
        if not _g32.GetDIBits(dc, hbm, 0, h, buf, ctypes.byref(head), 0):
            raise OSError("GetDIBits failed")
    finally:
        _u32.ReleaseDC(None, dc)
    return buf.raw


def _icon_png(icon) -> bytes:
    from PIL import Image

    info = _ICONINFO()
    if not _u32.GetIconInfo(icon, ctypes.byref(info)):
        raise OSError("GetIconInfo failed")
    try:
        bm = _BITMAP()
        _g32.GetObjectW(info.hbmColor, ctypes.sizeof(bm), ctypes.byref(bm))
        w, h = bm.bmWidth, bm.bmHeight
        img = Image.frombuffer("RGBA", (w, h), _bitmap_rgba(info.hbmColor, w, h), "raw", "BGRA", 0, 1)
        if img.getextrema()[3][1] == 0:
            # An old icon with no alpha: its mask says what is see-through.
            mask = Image.frombuffer("RGBA", (w, h), _bitmap_rgba(info.hbmMask, w, h), "raw", "BGRA", 0, 1)
            img.putalpha(mask.convert("L").point(lambda v: 0 if v else 255))
        out = io.BytesIO()
        img.save(out, "PNG")
        return out.getvalue()
    finally:
        if info.hbmColor:
            _g32.DeleteObject(info.hbmColor)
        if info.hbmMask:
            _g32.DeleteObject(info.hbmMask)


class Keys:
    """The phone's deck and press commands, answered from the PC's deck."""

    OPENED_FOR = 2.5         # a second press this soon after opening an app isn't "close it"
    ICON_AGAIN = 600         # seconds before a page without an icon is asked again

    def __init__(self, deck: Deck, actions, icon_dir: Optional[str] = None):
        self._deck = deck
        self._icon_dir = icon_dir           # where web pages' icons are kept
        self._asked_icon: dict[str, float] = {}
        self._opened: dict[str, float] = {}
        self.on_icon = None                 # the PC window: a page's icon arrived
        self._actions = actions
        self._icons: dict[str, Optional[bytes]] = {}
        self.live = Live()
        self._running: set = set()          # Steps keys part way through
        self._running_lock = threading.Lock()

    # ── The deck, for the phone ───────────────────────────────────────────────

    def handle_deck(self, msg: dict) -> dict:
        a = msg.get("action")
        if a == "get":
            cols, rows = msg.get("cols"), msg.get("rows")
            if all(isinstance(v, int) and 1 <= v <= 12 for v in (cols, rows)):
                self._deck.phone_grid = (cols, rows)
            deck = self._deck.public()
            # Asked every few seconds: an unchanged deck is answered with its rev alone.
            return {"rev": deck["rev"]} if msg.get("rev") == deck["rev"] else deck
        if a == "icon":
            k = self._deck.key(msg.get("keyId"))
            if not k or k["kind"] not in ("app", "link"):
                raise ValueError("That key isn't on the deck any more")
            png = self.icon(k)
            return {"png": base64.b64encode(png).decode() if png else None}
        if a == "show":
            self._deck.switch(msg.get("deck"))
            return {"shown": self._deck.active}
        if a == "live":
            return {"live": self.readings()}
        raise ValueError(f"Unknown deck action: {a}")

    def readings(self, deck: Optional[str] = None) -> dict:
        """What each live key and each Sound output key shows now, by key id:
        on the deck the phones are shown, or on the deck named (the PC
        window's). The phone asks every two seconds while the deck is on its screen."""
        out = {}
        for k in (self._deck.shown() if deck is None else self._deck.slots(deck)):
            if k and k["kind"] == "live":
                out[k["id"]] = self.live.read(k["reading"])
            elif k and k["kind"] == "pc" and k["action"] == "sound_out":
                out[k["id"]] = self.live.read("sound")
        return out

    def icon(self, k: dict) -> Optional[bytes]:
        """An app or Link key's icon as a PNG, for the phone and the PC window."""
        if k["kind"] == "link":
            return self._page_icon(k["url"])
        png = self._icons.get(k["path"]) or icon_of(k["path"]) or self._running_icon(k)
        if png:
            self._icons[k["path"]] = png
        return png

    def _page_icon(self, url: str) -> Optional[bytes]:
        """A web page's icon if it is here. If not, it is fetched on a thread
        and the phones and the window are told when it comes."""
        if url in self._icons:
            return self._icons[url]
        kept = self._icon_dir and os.path.join(self._icon_dir, icon_token(url) + ".png")
        if kept and os.path.isfile(kept):
            with open(kept, "rb") as f:
                self._icons[url] = f.read()
            return self._icons[url]
        now = time.monotonic()
        if now - self._asked_icon.get(url, -self.ICON_AGAIN) < self.ICON_AGAIN:
            return None
        self._asked_icon[url] = now

        def work():
            png = favicon.fetch(url)
            if not png:
                return
            self._icons[url] = png
            if kept:
                try:
                    os.makedirs(self._icon_dir, exist_ok=True)
                    with open(kept + ".tmp", "wb") as f:
                        f.write(png)
                    os.replace(kept + ".tmp", kept)
                except OSError as e:
                    print(f"[Dacx] couldn't keep an icon: {e}")
            self._deck.tell()
            if self.on_icon:
                self.on_icon()
        threading.Thread(target=work, daemon=True, name="dacx-favicon").start()
        return None

    @staticmethod
    def _running_icon(k: dict) -> Optional[bytes]:
        """A Store app's alias has no icon, but its running program has
        (Spotify, 23 Dec 2026). Not cached until found, so it shows up once
        the app has been opened."""
        program = find_program(k["path"]) or k["path"]
        for _, running in top_windows():
            if runs_from(running, program) if is_shell(program) else _same_program(running, program):
                return app_icon(running)
        return None

    # ── Pressing ──────────────────────────────────────────────────────────────

    def press(self, key_id, twice: bool = False) -> dict:
        """twice: the phone's second press of a double tap. The first has
        already brought the app forward, so a "Save?" it asks is on screen."""
        k = self._deck.key(key_id)
        if not k:
            raise ValueError("That key isn't on the deck any more. Pull down to refresh.")
        kind = k["kind"]
        if kind == "page":
            return {"page": k["page"]}     # opened on the phone; noted here
        if kind == "brightness":
            return {"brightness": self._actions.get_brightness()}
        if kind == "app":
            return self.close_app(k) if twice else self.open_app(k)
        if kind == "link":
            return self.open_link(k)
        if kind == "pc":
            return self.pc_action(k["action"], k)
        if kind == "shortcut":
            self.shortcut(k)
            return {"sent": k["id"]}
        if kind == "live":
            return {"live": self.live.read(k["reading"])}
        if kind == "steps":
            return self.run_steps(k)
        raise ValueError(f"Unknown kind of key: {kind}")

    def is_steps(self, key_id) -> bool:
        k = self._deck.key(key_id)
        return bool(k) and k["kind"] == "steps"

    def run_steps(self, k: dict) -> dict:
        """Runs a Steps key's steps in order and stops at the first that
        fails, saying which. A second press while it runs is refused, so two
        runs never type into each other."""
        with self._running_lock:
            if k["id"] in self._running:
                raise RuntimeError(f"{k['label']} is still running")
            self._running.add(k["id"])
        try:
            steps = k["steps"]
            for i, s in enumerate(steps, 1):
                try:
                    if s["kind"] == "wait":
                        _pause(s["ms"] / 1000)
                    elif s["kind"] == "app":
                        self.open_app({**s, "id": k["id"]})
                    elif s["kind"] == "pc":
                        self.pc_action(s["action"], s)
                    elif s["kind"] == "shortcut":
                        self.shortcut(s)
                except Exception as e:
                    raise RuntimeError(f"Step {i} of {len(steps)}: {e}") from e
            return {"ran": k["id"], "steps": len(steps)}
        finally:
            with self._running_lock:
                self._running.discard(k["id"])

    def shortcut(self, k: dict):
        """Presses a shortcut key's keys. One made for an app goes to that app
        or nowhere: Close tab must never close something else."""
        if k.get("app"):
            self._to_front(k["app"], k["label"])
        press_keys(k["keys"])

    def _to_front(self, program: str, label: str):
        front = front_program()
        if front and _same_program(front, program):
            return
        name = os.path.splitext(os.path.basename(program))[0].capitalize()
        hwnd = next((h for h, running in top_windows() if _same_program(running, program)), None)
        if hwnd is None:
            raise RuntimeError(f"{label}: {name} isn't open")
        bring_forward(hwnd)
        for _ in range(20):                 # it takes a moment to be in front
            front = front_program()
            if front and _same_program(front, program):
                return
            _hold(0.02)
        raise RuntimeError(f"{label}: Windows wouldn't bring {name} forward")

    def open_link(self, k: dict) -> dict:
        """Opens the page in the key's browser, or in the PC's own choice, and
        brings the browser forward if it is open already."""
        browser = find_program(k["app"]) if k.get("app") else None
        browser = browser or default_browser()
        if not browser:
            os.startfile(k["url"])          # http or https only (favicon.clean_url)
            return {"opened": k["id"]}
        hwnd = next((h for h, running in top_windows() if _same_program(running, browser)), None)
        if hwnd is not None:
            bring_forward(hwnd)
        subprocess.Popen([browser, k["url"]],
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        return {"opened": k["id"]}

    def _windows_of(self, program: str) -> list:
        """(window, its program) for each open window of an app key's program."""
        listed = is_shell(program)
        return [(h, running) for h, running in top_windows()
                if (runs_from(running, program) if listed else _same_program(running, program))]

    def close_app(self, k: dict) -> dict:
        """Asks each of the app's windows to close, as its X would: the app may
        ask to save first, or go to the tray. Nothing is ever ended by force."""
        if time.monotonic() - self._opened.get(k["id"], -self.OPENED_FOR) < self.OPENED_FOR:
            return {"opened": k["id"]}      # two quick taps on an app that was closed
        windows = self._windows_of(find_program(k["path"]) or k["path"])
        for hwnd, _ in windows:
            if not ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0):
                # A program run as administrator doesn't listen to one that isn't.
                raise OSError(f"Windows wouldn't let Dacx close {k['label']}")
        return {"closed": len(windows)}

    def launch(self, app_id: str) -> dict:
        """The 0.2.0 launch command, for an app key named by its id."""
        k = self._deck.key(app_id)
        if not k or k["kind"] != "app":
            raise ValueError(f'App "{app_id}" not configured')
        self.open_app(k)
        return {"launched": app_id}

    def open_app(self, k: dict) -> dict:
        program = find_program(k["path"])
        if program is None:
            # Through the shell, a file that isn't there still "starts": cmd
            # prints its error to nobody, and the phone used to hear
            # "launched" while nothing opened (found 18 Dec 2026).
            raise FileNotFoundError(
                f"{k['label']} isn't at {k['path']}. Fix it in Dacx on your PC.")
        listed = is_shell(program)
        for hwnd, running in self._windows_of(program):
            bring_forward(hwnd)
            self._deck.back_to(running)
            return {"focused": k["id"]}
        self._opened[k["id"]] = time.monotonic()
        subprocess.Popen(
            # A Store app or a game opens the way the Start menu opens it. The
            # quotes are for cmd, which takes an & or a ^ as its own (and where
            # there is no space, a bracket or a comma): a program in "Tom &
            # Jerry" never opened and the phone heard that it had.
            ["explorer.exe", program] if listed else f'"{program}"',
            shell=not listed,
            # In its own folder, as from Explorer, not in Dacx's (22 Dec 2026).
            cwd=None if listed else os.path.dirname(program) or None,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        return {"opened": k["id"]}

    def pc_action(self, action: str, k: Optional[dict] = None) -> dict:
        user32 = ctypes.windll.user32
        if action == "sound_out":
            moved = self._actions.next_output((k or {}).get("outputs") or [])
            self.live.forget("sound")       # the phone asks again at once
            return moved
        if action == "mute_mic":
            ep = _mic_endpoint()
            now = not ep.GetMute()
            ep.SetMute(now, None)
            return {"micMuted": now}
        if action == "screenshot":
            # Win+Print Screen: Windows saves it to Pictures\Screenshots.
            press_keys([VK_LWIN, VK_SNAPSHOT])
            return {"done": action}
        if action == "lock":
            if not user32.LockWorkStation():
                raise OSError("Windows wouldn't lock")
            return {"done": action}
        if action == "screen_off":
            # Posted, not sent: a hung window can't hold the phone's answer.
            user32.PostMessageW(HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, 2)
            return {"done": action}
        raise ValueError(f"Unknown PC action: {action}")

