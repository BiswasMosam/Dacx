"""
Live keys (Dacx-plan E2, 22 Dec 2026): a key whose face is a reading from the
PC, asked for every two seconds while the deck is on the phone's screen.

    gpu_temp, gpu_load   the NVIDIA driver's own nvml.dll, no library needed
    cpu                  Windows' GetSystemTimes, busy time between two asks
    ram                  GlobalMemoryStatusEx, the share of memory in use
    clock                the PC's time, 12 or 24 hours as Windows shows it

A Sound output key is told where the sound is going the same way.

A reading is {"text": "56", "unit": "°C", "level": 0.56}: level (0 to 1) is
the bar along the key, and is left out where a bar means nothing (the clock).
None is a reading the PC can't take, such as a GPU on a PC without an NVIDIA
card. The functions that reach Windows are trapped in the tests
(tests/__init__.py).
"""

import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes as wt
from typing import Optional

from . import actions

READINGS = {"gpu_temp": "GPU temp", "gpu_load": "GPU load", "cpu": "CPU",
            "ram": "Memory", "clock": "Clock"}


# ── What reaches Windows ──────────────────────────────────────────────────────

class _Utilization(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


_nvml = None            # the loaded driver library and the first card, once found
_nvml_tried = 0.0


def _nvml_card():
    """(library, card handle), or None. A PC without an NVIDIA driver is asked
    again once a minute, in case the driver was being updated."""
    global _nvml, _nvml_tried
    if _nvml is not None or time.monotonic() - _nvml_tried < 60:
        return _nvml
    _nvml_tried = time.monotonic()
    windir = os.environ.get("WINDIR", r"C:\Windows")
    for path in (os.path.join(windir, "System32", "nvml.dll"),
                 os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                              "NVIDIA Corporation", "NVSMI", "nvml.dll")):
        try:
            lib = ctypes.CDLL(path)
        except OSError:
            continue
        lib.nvmlDeviceGetHandleByIndex_v2.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)]
        lib.nvmlDeviceGetTemperature.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
        lib.nvmlDeviceGetUtilizationRates.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Utilization)]
        card = ctypes.c_void_p()
        if lib.nvmlInit_v2() == 0 and lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(card)) == 0:
            _nvml = (lib, card)
            break
    return _nvml


def _gpu_reading() -> Optional[tuple]:
    """(temperature in °C, load in %) of the first NVIDIA card, or None."""
    found = _nvml_card()
    if not found:
        return None
    lib, card = found
    temp, use = ctypes.c_uint(), _Utilization()
    if lib.nvmlDeviceGetTemperature(card, 0, ctypes.byref(temp)) != 0:      # NVML_TEMPERATURE_GPU
        return None
    if lib.nvmlDeviceGetUtilizationRates(card, ctypes.byref(use)) != 0:
        return None
    return temp.value, use.gpu


def _cpu_times() -> tuple:
    """(idle, total) time of every core since Windows started, in 100 ns."""
    idle, kernel, user = wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel),
                                                 ctypes.byref(user)):
        raise ctypes.WinError()

    def n(ft):
        return (ft.dwHighDateTime << 32) | ft.dwLowDateTime
    return n(idle), n(kernel) + n(user)          # kernel time includes idle time


class _MemoryStatus(ctypes.Structure):
    _fields_ = [("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def _memory_load() -> int:
    """The share of memory in use, in %."""
    m = _MemoryStatus(dwLength=ctypes.sizeof(_MemoryStatus))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        raise ctypes.WinError()
    return m.dwMemoryLoad


def _clock_24h() -> bool:
    """Whether Windows shows the time in 24 hours (Settings, Time and language)."""
    if sys.platform != "win32":
        return True
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\International") as k:
            return "H" in winreg.QueryValueEx(k, "sShortTime")[0]
    except OSError:
        return False


def _now() -> time.struct_time:
    return time.localtime()


_wait = time.sleep


# ── Readings ──────────────────────────────────────────────────────────────────

def short_output(name: str) -> str:
    """'Headphones (XinYi)' reads as Headphones on a key."""
    return name.split(" (")[0].strip() or name


def _percent(p, unit: str = "%") -> dict:
    p = max(0, min(100, round(p)))
    return {"text": str(p), "unit": unit, "level": p / 100}


class Live:
    # Two phones and the PC window asking at once share one reading.
    FRESH = 1.5

    def __init__(self):
        self._lock = threading.Lock()
        self._kept: dict[str, tuple] = {}
        self._cpu_last: Optional[tuple] = None
        self._names: dict[str, str] = {}      # sound output id → name

    def read(self, reading: str) -> Optional[dict]:
        """A reading by name (READINGS, or "sound" for the sound output)."""
        with self._lock:
            now = time.monotonic()
            kept = self._kept.get(reading)
            if kept and now - kept[0] < self.FRESH:
                return kept[1]
            try:
                value = self._read(reading)
            except Exception as e:      # a reading that fails is one the PC can't take
                print(f"[Dacx] Can't read {reading}: {e!r}")
                value = None
            self._kept[reading] = (time.monotonic(), value)
            return value

    def forget(self, reading: str):
        """The next ask reads it afresh (the sound just moved)."""
        with self._lock:
            self._kept.pop(reading, None)

    def _read(self, reading: str) -> Optional[dict]:
        if reading in ("gpu_temp", "gpu_load"):
            # One read of the card for both keys.
            kept = self._kept.get("gpu")
            if not kept or time.monotonic() - kept[0] >= self.FRESH:
                kept = self._kept["gpu"] = (time.monotonic(), _gpu_reading())
            gpu = kept[1]
            if gpu is None:
                return None
            return _percent(gpu[0], "°C") if reading == "gpu_temp" else _percent(gpu[1])
        if reading == "cpu":
            return _percent(self._cpu_busy() * 100)
        if reading == "ram":
            return _percent(_memory_load())
        if reading == "clock":
            t = _now()
            if _clock_24h():
                return {"text": f"{t.tm_hour}:{t.tm_min:02d}"}
            return {"text": f"{(t.tm_hour + 11) % 12 + 1}:{t.tm_min:02d}",
                    "unit": "AM" if t.tm_hour < 12 else "PM"}
        if reading == "sound":
            # The playing output's id takes 2 ms to read, the list of names
            # 400 ms (his PC, 22 Dec 2026): names are read again only for an
            # output not seen before.
            on = actions._default_output()
            if on and on not in self._names:
                self._names = {i: name for i, name in actions._list_outputs()}
            return {"text": short_output(self._names[on])} if on in self._names else None
        raise ValueError(f"Unknown reading: {reading}")

    def _cpu_busy(self) -> float:
        """The share of time the cores were busy since the last ask. The first
        ask has nothing to compare with, so it waits a quarter second."""
        last = self._cpu_last
        if last is None:
            last = _cpu_times()
            _wait(0.25)
        idle, total = now = _cpu_times()
        self._cpu_last = now
        spent = total - last[1]
        if spent <= 0:
            return 0.0
        return 1 - (idle - last[0]) / spent
