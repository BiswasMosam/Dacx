"""One Dacx at a time. The first copy holds a named Windows event; a second
copy (a double-click on the shortcut while Dacx sits in the tray) sets that
event and leaves, and the first one shows its window."""
import ctypes
import threading
from ctypes import wintypes

NAME = "Local\\BiswasMosam.Dacx.Show"
ERROR_ALREADY_EXISTS = 183
INFINITE = 0xFFFFFFFF
WAIT_OBJECT_0 = 0

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateEventW.restype = wintypes.HANDLE
_k32.SetEvent.argtypes = [wintypes.HANDLE]
_k32.SetEvent.restype = wintypes.BOOL
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.restype = wintypes.BOOL
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.WaitForSingleObject.restype = wintypes.DWORD


def name_for(port: int) -> str:
    """One Dacx per port: a test copy on DACX_PORT runs beside the real one."""
    return NAME if port == 9876 else f"{NAME}.{port}"


def claim(show=True, name=NAME):
    """The event's handle if this is the only Dacx. If another is running,
    asks it to show its window (unless show is False, as at sign-in) and
    returns None: this copy should leave."""
    handle = _k32.CreateEventW(None, False, False, name)
    if not handle:
        return 0                     # no event: run anyway, as before
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        if show:
            _k32.SetEvent(handle)
        _k32.CloseHandle(handle)
        return None
    return handle


def listen(handle, on_show):
    """Calls on_show, on a background thread, each time another copy starts."""
    if not handle:
        return

    def wait():
        while _k32.WaitForSingleObject(handle, INFINITE) == WAIT_OBJECT_0:
            on_show()

    threading.Thread(target=wait, daemon=True, name="dacx-single").start()
