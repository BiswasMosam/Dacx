"""
The PC window: the deck, on a canvas (Dacx-plan B3, 23 Dec 2026).

It shows the same grid as the phone that last asked for the deck. Click a
slot and choose what it does in the panel on the right; drag a key onto
another slot to swap them; Delete takes a key off. Every change is saved at
once and pushed to the phones. Each connected phone is a named cursor that
moves to the key it presses, and a press shows as a selection box, the same
one the phone draws.

The look is "the canvas look" in the Garage design standard: a faint grid on
near-black, sticky-note keys, an orange selection box with square handles,
mono for status, Anton for the pairing code.
"""

import ctypes
import io
import os
import socket
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes
from tkinter import filedialog
from typing import TYPE_CHECKING, Callable, Optional

import customtkinter as ctk
import qrcode
from PIL import Image, ImageTk

from . import apps
from . import keyface as kf
from . import ready
from .favicon import clean_url
from .deck import MAIN, PAGES, PC_ACTIONS, MODIFIERS, MAX_STEPS, combo_text, switch_cell
from .live import READINGS

if TYPE_CHECKING:
    from .deck import Deck
    from .keys import Keys
    from .spotify_ctrl import SpotifyCtrl
    from .ws_server import WsServer

# ── Palette ───────────────────────────────────────────────────────────────────
BG       = kf.CANVAS
RAIL_BG  = "#060608"
PANEL_BG = "#0D0D11"
LINE     = "#1C1C22"
FIELD    = "#15151A"
ACCENT   = kf.ORANGE
TEXT     = kf.TEXT
MUTED    = kf.MUTED
DANGER   = "#F43F5E"
SUCCESS  = kf.OK

MONO     = "JetBrains Mono"
DISPLAY  = "Anton"
UI       = "Segoe UI"

ICON = os.path.join(os.path.dirname(__file__), "assets", "dacx.ico")
PHONE_COLOURS = ("yellow", "pink", "blue", "green")
KINDS = [("App", "app"), ("Link", "link"), ("Shortcut", "shortcut"), ("PC", "pc"),
         ("Brightness", "brightness"), ("Live", "live"), ("Steps", "steps"), ("Page", "page")]
# The lengths a wait in a Steps key steps through with its - and + buttons.
WAITS = (100, 250, 500, 1000, 1500, 2000, 3000, 4000, 5000)


def _use_dacx_icon(win):
    """Dacx icon on the title and taskbar. Calling iconbitmap also stops
    CustomTkinter from swapping in its own logo a moment after start."""
    try:
        win.iconbitmap(ICON)
    except Exception:
        pass


def _caps(parent, text: str, color: str = MUTED) -> ctk.CTkLabel:
    return ctk.CTkLabel(parent, text=text.upper(), font=(MONO, 10, "bold"),
                        text_color=color, anchor="w")


# ── Where the window goes ─────────────────────────────────────────────────────

def _screen() -> tuple:
    """The main screen's size and, in it, what the taskbar leaves free (left,
    top, right, bottom). Asked of Windows, not Tk: Tk measured the screen before
    CustomTkinter made this process see its real pixels."""
    user32 = ctypes.windll.user32
    work = wintypes.RECT()
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(work), 0)    # SPI_GETWORKAREA
    return ((user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)),
            (work.left, work.top, work.right, work.bottom))


# ── App window ────────────────────────────────────────────────────────────────
class AppWindow(ctk.CTk):
    W, H = 1120, 660
    RAIL, PANEL = 56, 340
    TYPED_MS = 500          # a name is saved this long after its last letter

    def __init__(self, server: "WsServer", actions, spotify: "SpotifyCtrl",
                 deck: "Deck", keys: "Keys", start_hidden: bool = False):
        kf.load_fonts_for_tk()
        super().__init__(fg_color=BG)
        self._server  = server
        self._spotify = spotify
        self._deck    = deck
        self._keys    = keys
        keys.on_icon = lambda: self._on_tk(self._draw)      # a web page's icon came

        self.title("Dacx")
        _use_dacx_icon(self)
        self._place()
        self.resizable(False, False)
        self.overrideredirect(True)   # frameless
        self._drag_x = self._drag_y = 0
        # With a tray icon, closing hides the window and the tray brings it back.
        self.close_to_tray = False
        # Started at sign-in (--tray): straight to the tray. The window is
        # mapped once, see-through, so the taskbar style below takes hold.
        self._start_hidden = start_hidden
        if start_hidden:
            self.attributes("-alpha", 0.0)

        # Canvas state
        self._sel: Optional[int] = None         # selected slot
        self._hover: Optional[int] = None
        self._rects: list[tuple[int, int, int]] = []   # slot → (x, y, size)
        self._images: dict = {}                 # rendered keys, by what they show
        self._press: Optional[tuple] = None     # (slot, x, y) of a mouse press
        self._dragging = False
        self._drop: Optional[int] = None
        self._grid = deck.phone_grid
        self._mic_muted: dict[str, bool] = {}
        # Phones on the canvas: client id → name, colour, slot, when it pressed.
        self._cursors: dict[str, dict] = {}
        self._flash: dict[int, float] = {}      # slot → when a phone pressed it
        self._recording = False
        self._held: set[int] = set()
        self._typing: Optional[tuple] = None    # (timer, save) of a name being typed
        # The App picker: the Start menu's list, read in the background and
        # kept a couple of minutes; icons as they come, by path.
        self._apps: Optional[list] = None
        self._apps_when = 0.0
        self._apps_loading = False
        self._app_icons: dict = {}            # path → PIL image or None
        self._app_photos: dict = {}           # path → PhotoImage
        self._icon_queue: list = []
        self._icon_lock = threading.Lock()
        self._icon_busy = False
        self._picker: Optional[dict] = None
        self._picker_keep: Optional[tuple] = None
        self._icon_wait: set = set()          # app key paths whose icon is being read
        # Live keys and Sound output keys: what they show, by key id (live.py).
        self._live: dict = {}
        self._live_busy = False
        # A deck per app (ADR 0032): the deck being edited, the deck tabs'
        # places on the canvas, and the deck the phones were last seen showing.
        self._edit = MAIN
        self._tabs: list = []
        self._shown_seen = deck.active
        self._prog_names: dict = {}
        self._deck_rows: Optional[Callable] = None     # draws the open deck panel's programs

        self._build()
        self._show_pc_panel()
        self._draw()

        self._tick()
        self._poll_spotify()
        self._read_live()

        # A frameless Tk window gets no taskbar button on Windows and Tk won't
        # minimise it, so it was easy to lose behind other windows for good.
        self.after(10, self._show_in_taskbar)

    # ── Taskbar button, raise, minimise (frameless window on Windows) ─────────

    def _hwnd(self) -> int:
        return ctypes.windll.user32.GetParent(self.winfo_id())

    def _show_in_taskbar(self):
        GWL_EXSTYLE, WS_EX_APPWINDOW, WS_EX_TOOLWINDOW = -20, 0x00040000, 0x00000080
        hwnd = self._hwnd()
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(
            hwnd, GWL_EXSTYLE, (style & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW
        )
        # The taskbar only picks up the new style when the window is re-shown.
        self.withdraw()
        if self._start_hidden:
            self._start_hidden = False
            self.attributes("-alpha", 1.0)
            return
        self.after(10, self._bring_to_front)

    def _bring_to_front(self):
        self.deiconify()
        ctypes.windll.user32.ShowWindow(self._hwnd(), 9)   # SW_RESTORE, if minimised
        self.lift()
        self.attributes("-topmost", True)
        self.after(300, lambda: self.attributes("-topmost", False))
        self.focus_force()

    def _minimize(self):
        # Tk refuses iconify() on a frameless window; ask Windows directly.
        ctypes.windll.user32.ShowWindow(self._hwnd(), 6)   # SW_MINIMIZE

    def _start_drag(self, e):
        self._drag_x = e.x_root - self.winfo_x()
        self._drag_y = e.y_root - self.winfo_y()

    def _do_drag(self, e):
        self.geometry(f"+{e.x_root - self._drag_x}+{e.y_root - self._drag_y}")

    # ── The screen's scale ────────────────────────────────────────────────────
    #
    # The window is laid out in units of 1/96 inch, a pixel each at Windows'
    # 100 %. At 125 % or 150 % CustomTkinter makes its own widgets that much
    # bigger; the plain Tk canvases here (the deck, the rail, the App picker) it
    # leaves alone, and until 22 Dec 2026 they stayed small in a corner. Now
    # each is drawn in units and stretched at the end (_to_screen). Tk stretches
    # where things are, not letters, line widths or pictures: those are made
    # with _k, the pixels in a unit.

    def _place(self):
        """In the middle of the main screen, clear of the taskbar. It can't be
        resized, so on a screen too small for it, it is made to fit."""
        (sw, sh), (left, top, right, bottom) = _screen()
        self._k = self._get_window_scaling()
        fits = min((right - left) / (self.W * self._k), (bottom - top) / (self.H * self._k))
        if fits < 1:
            ctk.set_widget_scaling(fits)
            ctk.set_window_scaling(fits)
        w, h = round(self.W * self._k), round(self.H * self._k)
        x = max(left, min((sw - w) // 2, right - w))
        y = max(top, min((sh - h) // 2, bottom - h))
        self.geometry(f"{self.W}x{self.H}+{x}+{y}")

    def _set_scaling(self, new_widget_scaling, new_window_scaling):
        """CustomTkinter calls this when the window is moved to a screen with
        another scale, or Windows' setting is changed."""
        # It would keep the size it measures, a pixel off after rounding.
        self._current_width, self._current_height = self.W, self.H
        super()._set_scaling(new_widget_scaling, new_window_scaling)
        self._k = new_window_scaling
        if not hasattr(self, "_line"):
            return                      # from _place: nothing is built yet
        self._images.clear()
        self._app_photos.clear()
        for c in self._cursors.values():
            c["image"] = ImageTk.PhotoImage(kf.cursor(c["name"], c["colour"], self._k))
        self._size_canvases()
        self._draw_rail()
        self._draw()
        self._draw_picker()
        self.show_pairing_code()        # and with it the QR code, sharp again

    def _size_canvases(self):
        k, W, H, R, P = self._k, self.W, self.H, self.RAIL, self.PANEL
        self._rail.configure(width=round(R * k), height=round(H * k))
        self._cv.configure(width=round((W - R - P) * k), height=round(H * k))
        self._cv.place(x=round(R * k), y=0)
        self._line.configure(width=round(k), height=round(H * k))
        self._line.place(x=round((W - P) * k), y=0)
        self._tile_font.configure(size=-round(8 * 4 / 3 * k))
        if self._picker and self._picker["cv"].winfo_exists():
            self._size_picker(self._picker["cv"])

    def _size_picker(self, cv: tk.Canvas):
        cv.configure(height=round(120 * self._k), yscrollincrement=round(16 * self._k))
        cv.pack_configure(pady=(round(10 * self._k), 0))

    def _to_screen(self, cv: tk.Canvas):
        """The last step of every drawing: from units to this screen's pixels."""
        if self._k != 1:
            cv.scale("all", 0, 0, self._k, self._k)

    def _in_units(self, e) -> tuple:
        """Where on a canvas the mouse is."""
        return e.x / self._k, e.y / self._k

    def _mono(self, points: int, *style) -> tuple:
        """The canvases' font, sized in pixels (negative, for Tk): points it
        would turn into the pixels of a screen at 100 %."""
        return (MONO, -round(points * 4 / 3 * self._k), *style)

    def _right_of(self, cv: tk.Canvas, text: int, x: float) -> float:
        """Where a text just drawn from x ends, in units."""
        return x + (cv.bbox(text)[2] - x) / self._k

    # ── Layout: rail, canvas, panel ───────────────────────────────────────────

    def _draw_mark(self, cv, x, y, w):
        """The Dacx mark, as on the phone and the icons: a 2 x 2 deck with the
        top right key picked, held in the selection box."""
        gap = round(w * 0.12)
        k = (w - gap) // 2
        for i in range(4):
            c, r = i % 2, i // 2
            x0, y0 = x + c * (k + gap), y + r * (k + gap)
            cv.create_rectangle(x0, y0, x0 + k, y0 + k, outline="",
                                fill=ACCENT if (c, r) == (1, 0) else "#24242C")
        o = 2
        fx0, fy0, fx1, fy1 = x + k + gap - o, y - o, x + 2 * k + gap + o, y + k + o
        cv.create_rectangle(fx0, fy0, fx1, fy1, outline=ACCENT, width=self._k)
        for hx, hy in ((fx0, fy0), (fx1, fy0), (fx0, fy1), (fx1, fy1)):
            cv.create_rectangle(hx - 1.5, hy - 1.5, hx + 1.5, hy + 1.5,
                                fill="#F4F4F8", outline=ACCENT, width=self._k)

    def _draw_rail(self):
        """The rail, as on the phone: the mark, the page name, the link light
        (_refresh_devices lights it)."""
        cv, x, H = self._rail, self.RAIL // 2, self.H
        cv.delete("all")
        self._draw_mark(cv, 12, 16, 32)
        cv.create_text(x, 96, text="DECK", angle=90, anchor="e", font=self._mono(10, "bold"), fill=TEXT)
        self._rail_dot = cv.create_oval(x - 4, H - 30, x + 4, H - 22, fill=MUTED, outline="")
        self._rail_count = cv.create_text(x, H - 46, text="0", font=self._mono(10, "bold"), fill=MUTED)
        self._to_screen(cv)

    def _build(self):
        W, H, P = self.W, self.H, self.PANEL

        self._rail = tk.Canvas(self, bg=RAIL_BG, highlightthickness=0)
        self._rail.place(x=0, y=0)
        self._draw_rail()
        self._rail.bind("<ButtonPress-1>", self._start_drag)
        self._rail.bind("<B1-Motion>", self._do_drag)

        # The canvas, with the deck on it.
        self._cv = tk.Canvas(self, bg=BG, highlightthickness=0)
        self._cv.bind("<ButtonPress-1>", self._on_press)
        self._cv.bind("<B1-Motion>", self._on_motion)
        self._cv.bind("<ButtonRelease-1>", self._on_release)
        self._cv.bind("<Motion>", self._on_hover)
        self._cv.bind("<Leave>", lambda e: self._set_hover(None))

        # The panel: this PC, or the selected slot.
        self._line = tk.Frame(self, bg=LINE)
        self._tile_font = tkfont.Font(self, family=UI)      # the App picker's names
        self._size_canvases()
        self._panel = ctk.CTkFrame(self, fg_color=PANEL_BG, corner_radius=0, width=P - 1, height=H)
        self._panel.place(x=W - P + 1, y=0)
        self._panel.pack_propagate(False)
        bar = ctk.CTkFrame(self._panel, fg_color="transparent", height=34)
        bar.pack(fill="x")
        bar.bind("<ButtonPress-1>", self._start_drag)
        bar.bind("<B1-Motion>", self._do_drag)
        for text, cmd, hover in (("✕", self._on_close, DANGER), ("—", self._minimize, LINE)):
            ctk.CTkButton(bar, text=text, width=30, height=26, corner_radius=4,
                          fg_color="transparent", hover_color=hover, text_color=MUTED,
                          font=(UI, 12), command=cmd).pack(side="right", padx=(0, 4), pady=(6, 0))
        self._body = ctk.CTkFrame(self._panel, fg_color="transparent")
        self._body.pack(fill="both", expand=True, padx=22, pady=(0, 18))

        self.bind("<Delete>", self._on_delete_key)
        self.bind("<BackSpace>", self._on_delete_key)
        self.bind("<Escape>", self._on_escape)
        self.bind("<KeyPress>", self._on_key_down, add="+")
        self.bind("<KeyRelease>", self._on_key_up, add="+")
        self.protocol("WM_DELETE_WINDOW", self._on_windows_close)

    def _clear_body(self):
        self._save_typing()
        self._recording = False
        self._deck_rows = None
        for w in self._body.winfo_children():
            w.destroy()

    # ── Names typed in the panel ──────────────────────────────────────────────

    def _saves_as_typed(self, entry: ctk.CTkEntry, save: Callable[[], None]):
        """Calls save a moment after the last letter, at Enter, and before
        anything else is done with the deck or the panel."""
        def later(_e=None):
            if self._typing:
                self.after_cancel(self._typing[0])
            self._typing = (self.after(self.TYPED_MS, self._save_typing), save)

        def enter(_e=None):
            later()
            self._save_typing()
        entry.bind("<KeyRelease>", later)
        entry.bind("<Return>", enter)

    def _save_typing(self):
        """Saves a name that is still being typed, now. A click within that
        moment used to drop it (found 22 Dec 2026)."""
        if self._typing:
            timer, save = self._typing
            self._typing = None
            self.after_cancel(timer)
            try:
                save()
            except (ValueError, OSError) as e:      # what was clicked still happens
                self._error(str(e))

    def _now(self, slot: int, key: Optional[dict]) -> dict:
        """`key`, which the panel was drawn with, as it is on the deck now: the
        start of every change to one part of it. Without this, a colour picked
        after a new name was saved put the old name back."""
        self._save_typing()
        now = self._key_in(slot)
        return now if now and key and now["id"] == key.get("id") else (key or {})

    # ── The canvas ────────────────────────────────────────────────────────────

    def _geometry(self):
        """Where each slot goes: the phone's grid, centred, keys up to 120 px."""
        cols, rows = self._grid
        cw, ch = self.W - self.RAIL - self.PANEL, self.H
        gap, side, top = 10, 56, 92
        size = int(min((cw - 2 * side - gap * (cols - 1)) / cols,
                       (ch - top - 64 - gap * (rows - 1)) / rows, 120))
        fw, fh = cols * size + (cols - 1) * gap, rows * size + (rows - 1) * gap
        x0, y0 = (cw - fw) // 2, top + (ch - top - 64 - fh) // 2
        return cols, rows, size, gap, x0, y0, fw, fh

    def _key_image(self, key: Optional[dict], size: int, hover: bool):
        px = round(size * self._k)
        if key is None:
            sig = ("empty", size, hover)
            if sig not in self._images:
                self._images[sig] = ImageTk.PhotoImage(kf.empty_slot(size, hover, px))
            return self._images[sig]
        if key["kind"] == "switch":
            sig = ("switch", size, hover)
            if sig not in self._images:
                self._images[sig] = ImageTk.PhotoImage(kf.render(key, size, px=px))
            return self._images[sig]
        from .deck import public_key
        pub = public_key(key)
        muted = self._mic_muted.get(key["id"], False)
        icon = (self._app_key_icon(key) if key["kind"] == "app" else
                self._keys.icon(key) if key["kind"] == "link" else None)
        reading = self._live.get(key["id"])
        sig = (repr(sorted(pub.items())), size, muted, bool(icon), repr(reading))
        if sig not in self._images:
            if len(self._images) > 300:
                self._images.clear()
            self._images[sig] = ImageTk.PhotoImage(kf.render(pub, size, icon, mic_muted=muted,
                                                             live=reading, px=px))
        return self._images[sig]

    def _app_key_icon(self, key: dict):
        """A Store app's or a game's icon comes from the shell, which can take
        a while: it is read on a worker thread and the deck drawn again."""
        if not apps.is_shell(key["path"]) or key["path"] in self._keys._icons:
            return self._keys.icon(key)
        if key["path"] not in self._icon_wait:
            self._icon_wait.add(key["path"])

            def work(k=dict(key)):
                try:
                    self._keys.icon(k)
                except Exception:
                    pass
                self._on_tk(self._draw)
            threading.Thread(target=work, daemon=True).start()
        return None

    def _draw(self):
        cv = self._cv
        cv.delete("all")
        cw, ch = self.W - self.RAIL - self.PANEL, self.H
        for x in range(0, cw, 24):
            cv.create_line(x, 0, x, ch, fill=kf.GRID)
        for y in range(0, ch, 24):
            cv.create_line(0, y, cw, y, fill=kf.GRID)

        self._draw_tabs()
        cols, rows, size, gap, x0, y0, fw, fh = self._geometry()
        slots = self._slots()
        clients = self._server.get_clients()
        who = clients[-1]["name"] if clients else None
        # A design tool's frame name, over its top-left corner.
        title = cv.create_text(x0, y0 - 18, anchor="sw", font=self._mono(10, "bold"), fill=TEXT,
                               text=f"{self._deck_name(self._edit).upper()}  {cols} × {rows}")
        cv.create_text(self._right_of(cv, title, x0) + 14, y0 - 18, anchor="sw", font=self._mono(9), fill=MUTED,
                       text=f"as {who} lays it out" if who else "as your phone lays it out")

        self._rects = []
        # An app deck's way back to the main one, where the phone puts it.
        home = switch_cell(slots, cols * rows) if self._edit != MAIN else None
        for i in range(cols * rows):
            x, y = x0 + (i % cols) * (size + gap), y0 + (i // cols) * (size + gap)
            self._rects.append((x, y, size))
            key = slots[i] if i < len(slots) else None
            if i == home:
                key = {"kind": "switch", "label": "Main"}
            img = self._key_image(key, size, hover=(i == self._hover and not self._dragging))
            cv.create_image(x, y, image=img, anchor="nw")

        hidden = sum(1 for k in slots[cols * rows:] if k)
        if home is not None and home < len(slots) and slots[home]:
            hidden += 1                     # under the Main key
        if hidden:
            cv.create_text(x0, y0 + fh + 22, anchor="nw", font=self._mono(9), fill=kf.WARN,
                           text=f"{hidden} more key{'s' if hidden > 1 else ''} past the last slot "
                                f"this phone shows")

        now = time.monotonic()
        for slot, at in list(self._flash.items()):
            if now - at < 0.7 and slot < len(self._rects):
                self._selection(slot, ACCENT)
            elif now - at >= 0.7:
                del self._flash[slot]
        if self._sel is not None and self._sel < len(self._rects):
            self._selection(self._sel, ACCENT, tag=self._sel_tag(slots))
        if self._dragging and self._drop is not None:
            x, y, s = self._rects[self._drop]
            cv.create_rectangle(x - 4, y - 4, x + s + 4, y + s + 4, outline=ACCENT, dash=(4, 3), width=self._k)

        for c in self._cursors.values():
            if c["slot"] is not None and c["slot"] < len(self._rects):
                x, y, s = self._rects[c["slot"]]
                cv.create_image(x + s - 6, y + s - 8, image=c["image"], anchor="nw")
        self._to_screen(cv)

    def _sel_tag(self, slots) -> str:
        key = slots[self._sel] if self._sel < len(slots) else None
        if not key:
            return "EMPTY"
        return {"app": "APP", "pc": "PC", "shortcut": "SHORTCUT", "live": "LIVE", "steps": "STEPS", "link": "LINK",
                "brightness": "BRIGHTNESS", "page": "PAGE"}.get(key["kind"], "KEY")

    def _selection(self, slot: int, color: str, tag: Optional[str] = None):
        """A selected layer: thin box just outside the key, square handles."""
        cv = self._cv
        x, y, s = self._rects[slot]
        o, h = 5, 7
        cv.create_rectangle(x - o, y - o, x + s + o, y + s + o, outline=color, width=1.5 * self._k)
        for hx, hy in ((x - o, y - o), (x + s + o, y - o), (x - o, y + s + o), (x + s + o, y + s + o)):
            cv.create_rectangle(hx - h // 2, hy - h // 2, hx + h // 2 + 1, hy + h // 2 + 1,
                                fill=color, outline="")
        if tag:
            tw = len(tag) * 7 + 10
            cx = x + s / 2
            cv.create_rectangle(cx - tw / 2, y + s + o + 8, cx + tw / 2, y + s + o + 26, fill=color, outline="")
            cv.create_text(cx, y + s + o + 17, text=tag, font=self._mono(9, "bold"), fill="#FFFFFF")

    def _slot_at(self, x: float, y: float) -> Optional[int]:
        for i, (sx, sy, s) in enumerate(self._rects):
            if sx <= x < sx + s and sy <= y < sy + s:
                return i
        return None

    # ── Mouse on the canvas ───────────────────────────────────────────────────

    def _set_hover(self, slot):
        if slot != self._hover:
            self._hover = slot
            self._cv.configure(cursor="hand2" if slot is not None else "")
            self._draw()

    def _on_hover(self, e):
        if not self._dragging:
            x, y = self._in_units(e)
            self._set_hover(self._slot_at(x, y))
            if self._tab_at(x, y):
                self._cv.configure(cursor="hand2")

    def _on_press(self, e):
        self._save_typing()         # before the key moves or another deck opens
        self._cv.focus_set()
        x, y = self._in_units(e)
        tab = self._tab_at(x, y)
        if tab:
            self._press = None
            self._open_tab(tab)
            return
        self._press = (self._slot_at(x, y), x, y)
        self._dragging = False

    def _on_motion(self, e):
        if not self._press:
            return
        src, px, py = self._press
        slots = self._slots()
        if src is None or src >= len(slots) or slots[src] is None:
            return
        x, y = self._in_units(e)
        if not self._dragging and abs(x - px) + abs(y - py) < 6:
            return
        self._dragging = True
        self._drop = self._slot_at(x, y)
        self._draw()
        img = self._key_image(slots[src], self._rects[src][2], hover=False)
        self._cv.create_image(e.x - img.width() // 2, e.y - img.height() // 2, image=img, anchor="nw")

    def _on_release(self, e):
        if not self._press:
            return
        src = self._press[0]
        self._press = None
        if self._dragging:
            self._dragging = False
            dst, self._drop = self._drop, None
            if dst is not None and dst != src:
                self._deck.move(src, dst, deck=self._edit)
                self._select(dst)
                return
            self._draw()
            return
        self._select(src)

    # Tk gives Delete, Backspace and Esc to these alone, never to _on_key_down
    # as well, so a shortcut being recorded is handed over: Delete took the key
    # off the deck instead, and Esc closed the panel (22 Dec 2026).

    def _on_escape(self, e):
        if self._recording:
            return self._on_key_down(e)
        self._select(None)

    def _on_delete_key(self, e):
        if self._recording:
            return self._on_key_down(e)
        if self._sel is None or isinstance(self.focus_get(), (tk.Entry, ctk.CTkEntry)):
            return
        if self._key_in(self._sel):
            self._apply(self._sel, None)

    # ── Selecting ─────────────────────────────────────────────────────────────

    def _key_in(self, slot: int) -> Optional[dict]:
        slots = self._slots()
        return slots[slot] if slot is not None and slot < len(slots) else None

    def _select(self, slot: Optional[int]):
        self._sel = slot
        if slot is None:
            self._show_home_panel()
        else:
            self._show_slot_panel(slot)
        self._draw()

    def _apply(self, slot: int, key: Optional[dict]) -> bool:
        """Saves the slot. The deck pushes the change to the phones."""
        try:
            self._deck.put(slot, key, deck=self._edit)
        except ValueError as e:
            self._error(str(e))
            return False
        self._show_slot_panel(slot)
        self._draw()
        return True

    def _error(self, text: str):
        if getattr(self, "_err", None) and self._err.winfo_exists():
            self._err.configure(text=text)

    # ── Decks: the main one and one per app (ADR 0032) ───────────────────────

    def _slots(self) -> list:
        """The slots of the deck being edited (the main one if it was deleted)."""
        try:
            return self._deck.slots(self._edit)
        except ValueError:
            self._edit = MAIN
            return self._deck.slots()

    def _deck_name(self, deck_id: str) -> str:
        return next((d["name"] for d in self._deck.decks() if d["id"] == deck_id), "Main")

    def _draw_tabs(self):
        """The decks as a design tool's page tabs along the top of the canvas.
        The green dot is the deck the phones show now."""
        cv = self._cv
        x, y = 28, 30
        self._tabs = []
        for d in self._deck.decks() + [{"id": None, "name": "+ App deck"}]:
            on = d["id"] == self._edit
            name = d["name"] if len(d["name"]) <= 16 else d["name"][:15] + "…"
            tx = x
            if d["id"] is not None and d["id"] == self._deck.active:
                cv.create_oval(x, y - 3, x + 6, y + 3, fill=SUCCESS, outline="")
                tx += 11
            t = cv.create_text(tx, y, anchor="w", font=self._mono(10, "bold"),
                               text=name.upper(), fill=TEXT if on else MUTED)
            x1 = self._right_of(cv, t, tx)
            if on:
                cv.create_line(x, y + 12, x1, y + 12, fill=ACCENT, width=2 * self._k)
            self._tabs.append((x - 6, y - 12, x1 + 6, y + 14, d["id"] or "+"))
            x = x1 + 22

    def _tab_at(self, x: float, y: float) -> Optional[str]:
        return next((t for x0, y0, x1, y1, t in self._tabs if x0 <= x < x1 and y0 <= y < y1), None)

    def _open_tab(self, tab: str):
        self._sel = None
        if tab == "+":
            self._show_program_picker(None)
        else:
            self._edit = tab
            self._show_home_panel()
        self._draw()

    def _show_home_panel(self):
        """With no slot selected: this PC on the main deck, the deck itself on an app deck."""
        if self._edit == MAIN:
            self._show_pc_panel()
        else:
            self._show_deck_panel(self._edit)

    def _show_deck_panel(self, deck_id: str):
        self._clear_body()
        b = self._body
        d = next((d for d in self._deck.decks() if d["id"] == deck_id), None)
        if d is None:
            self._edit = MAIN
            self._show_pc_panel()
            return
        head = ctk.CTkFrame(b, fg_color="transparent")
        head.pack(fill="x", pady=(6, 0))
        _caps(head, "App deck", TEXT).pack(side="left")
        if deck_id == self._deck.active:
            _caps(head, "on the phones now", SUCCESS).pack(side="right")

        name = ctk.CTkEntry(b, height=40, corner_radius=4, fg_color=FIELD, border_color=LINE,
                            text_color=TEXT, font=(UI, 18, "bold"))
        name.insert(0, d["name"])
        name.pack(fill="x", pady=(10, 0))

        def save_name():
            text = name.get().strip()
            if text and text != self._deck_name(deck_id):
                self._deck.edit_deck(deck_id, name=text)
                self._draw()
        self._saves_as_typed(name, save_name)

        _caps(b, "Follows").pack(fill="x", pady=(18, 0))
        ctk.CTkLabel(b, text="The phones show this deck while one of these is in front.",
                     font=(UI, 11), text_color=MUTED, anchor="w", justify="left",
                     wraplength=280).pack(fill="x", pady=(2, 6))
        rows = ctk.CTkFrame(b, fg_color="transparent")
        rows.pack(fill="x")

        def fill_rows():
            for w in rows.winfo_children():
                w.destroy()
            for path in d["apps"]:
                row = ctk.CTkFrame(rows, fg_color=FIELD, corner_radius=4, height=36)
                row.pack(fill="x", pady=(0, 4))
                icon = self._program_icon(path)
                ctk.CTkLabel(row, text="", image=icon, width=24).pack(side="left", padx=(8, 6), pady=6)
                ctk.CTkLabel(row, text=self._program_name(path), font=(UI, 12), text_color=TEXT,
                             anchor="w").pack(side="left", fill="x", expand=True)
                if len(d["apps"]) > 1:
                    ctk.CTkButton(row, text="✕", width=28, height=26, corner_radius=4, fg_color="transparent",
                                  hover_color=LINE, text_color=MUTED, font=(UI, 11),
                                  command=lambda p=path: self._edit_apps(
                                      deck_id, [a for a in d["apps"] if a != p])
                                  ).pack(side="right", padx=4)
        fill_rows()
        ctk.CTkButton(b, text="Add a program", height=30, corner_radius=4, fg_color=FIELD,
                      hover_color=LINE, text_color=TEXT, font=(UI, 11),
                      command=lambda: self._show_program_picker(deck_id)).pack(fill="x", pady=(4, 0))

        self._ready_row(b, deck_id)
        self._err = ctk.CTkLabel(b, text="", font=(UI, 11), text_color=DANGER, anchor="w",
                                 wraplength=280, justify="left")
        self._err.pack(fill="x", pady=(8, 0))

        bottom = ctk.CTkFrame(b, fg_color="transparent", height=28)
        bottom.pack(side="bottom", fill="x")
        if self._apps is None:      # the Start menu's names; the programs are drawn again then
            self._deck_rows = fill_rows
            self._load_apps()

        def ask():
            for w in bottom.winfo_children():
                w.destroy()
            ctk.CTkLabel(bottom, text=f"Delete {d['name']} and its keys?", font=(UI, 11),
                         text_color=TEXT, anchor="w").pack(side="left")
            ctk.CTkButton(bottom, text="Keep", width=60, height=28, corner_radius=4, fg_color=FIELD,
                          hover_color=LINE, text_color=TEXT, font=(UI, 11),
                          command=lambda: self._show_deck_panel(deck_id)).pack(side="right")
            ctk.CTkButton(bottom, text="Delete", width=64, height=28, corner_radius=4, fg_color=DANGER,
                          hover_color=DANGER, text_color="#FFFFFF", font=(UI, 11),
                          command=lambda: self._delete_deck(deck_id)).pack(side="right", padx=(0, 6))
        ctk.CTkButton(bottom, text="Delete deck", width=100, height=28, corner_radius=4, fg_color=FIELD,
                      hover_color=DANGER, text_color=MUTED, font=(UI, 11), command=ask).pack(side="left")

    def _ready_row(self, b, deck_id: str):
        """Ready-made keys on a deck's panel: puts on the ones it doesn't have."""
        found = self._ready()
        if not found:
            return
        app, path = found
        have = [tuple(k["keys"]) for k in self._slots() if k and k["kind"] == "shortcut"]
        new = [ready.key_of(app, r, path) for r in app.keys if r.first and r.keys not in have]
        if new or app.note:
            _caps(b, f"{app.name}'s own keys").pack(fill="x", pady=(18, 0))
        if new:
            def add():
                self._deck.add_keys(new, deck_id)
                self._show_deck_panel(deck_id)
                self._draw()
            ctk.CTkButton(b, text=f"Add {len(new)} key{'s' if len(new) > 1 else ''}", height=30,
                          corner_radius=4, fg_color=FIELD, hover_color=LINE, text_color=TEXT,
                          font=(UI, 11), command=add).pack(fill="x", pady=(6, 0))
        if app.note:
            ctk.CTkLabel(b, text=app.note, font=(UI, 11), text_color=MUTED, anchor="w",
                         justify="left", wraplength=280).pack(fill="x", pady=(6, 0))

    def _edit_apps(self, deck_id: str, apps_: list):
        try:
            self._deck.edit_deck(deck_id, apps=apps_)
        except ValueError as e:
            self._error(str(e))
            return
        self._show_deck_panel(deck_id)

    def _delete_deck(self, deck_id: str):
        self._deck.remove_deck(deck_id)
        self._edit, self._sel = MAIN, None
        self._show_pc_panel()
        self._draw()

    def _open_programs(self) -> list:
        """(path, name) for each program with a window open now, Dacx's own
        left out. The path is the program that runs, so a game started
        through its launcher is recognised by the game itself."""
        from .keys import top_windows
        try:
            windows = top_windows()
        except Exception:
            windows = []
        out, seen = [], set()
        for hwnd, path in windows:
            pid = ctypes.c_ulong()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == os.getpid() or os.path.normcase(path) in seen:
                continue
            seen.add(os.path.normcase(path))
            out.append((path, self._program_name(path)))
        return out

    def _program_name(self, path: str) -> str:
        """The Start menu's name for a program when it has one (read for the
        App picker), else its file name (WhatsApp.Root.exe reads WhatsApp)."""
        return self._program_entry(path)[0]

    def _program_entry(self, path: str) -> tuple:
        """(name, the Start menu entry's path or None, settled). Not settled
        while the Start menu is still being read."""
        if path not in self._prog_names or (self._apps is not None and not self._prog_names[path][2]):
            hit = next((a for a in self._apps or [] if apps.runs_from(path, a.path)), None)
            base = os.path.splitext(os.path.basename(path))[0].split(".")[0]
            self._prog_names[path] = (hit.name if hit else base[:1].upper() + base[1:],
                                      hit.path if hit else None, self._apps is not None)
        return self._prog_names[path]

    def _program_icon(self, path: str):
        """A program's own icon, or its Start menu entry's (a Store app's
        program can't be read)."""
        entry = self._program_entry(path)[1]
        for source in (path, entry):
            if not source:
                continue
            if source not in self._app_icons:
                try:
                    png = apps.icon_of(source, 48)
                    self._app_icons[source] = Image.open(io.BytesIO(png)).convert("RGBA") if png else None
                except Exception:
                    self._app_icons[source] = None
            img = self._app_icons[source]
            if img is not None:
                img = img.resize((32, 32), Image.LANCZOS)
                return ctk.CTkImage(light_image=img, dark_image=img, size=(20, 20))
        if not hasattr(self, "_no_icon"):       # a plain tile keeps the names in line
            from PIL import ImageDraw
            blank = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
            ImageDraw.Draw(blank).rounded_rectangle((2, 2, 29, 29), radius=6, fill=LINE)
            self._no_icon = ctk.CTkImage(light_image=blank, dark_image=blank, size=(20, 20))
        return self._no_icon

    def _show_program_picker(self, deck_id: Optional[str]):
        """The programs open now, to make a new deck for (deck_id None) or to
        add to a deck. A program already on a deck isn't offered."""
        self._clear_body()
        self._load_apps()                   # for the Start menu's names
        b = self._body
        if deck_id:
            head = ctk.CTkFrame(b, fg_color="transparent", height=26)
            head.pack(fill="x", pady=(6, 0))
            ctk.CTkButton(head, text="‹ Back", width=60, height=26, corner_radius=4, fg_color=FIELD,
                          hover_color=LINE, text_color=TEXT, font=(UI, 11),
                          command=lambda: self._show_deck_panel(deck_id)).pack(side="left")
        ctk.CTkLabel(b, text="New app deck" if deck_id is None else "Add a program",
                     font=(UI, 20, "bold"), text_color=TEXT, anchor="w").pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(b, text="Open the app or game, then pick it here.", font=(UI, 11),
                     text_color=MUTED, anchor="w").pack(fill="x", pady=(2, 10))
        _caps(b, "Open now").pack(fill="x")
        holder = ctk.CTkScrollableFrame(b, fg_color="transparent", height=330)
        holder.pack(fill="both", expand=True, pady=(6, 0))
        holder._scrollbar.configure(height=330)
        self._err = ctk.CTkLabel(b, text="", font=(UI, 11), text_color=DANGER, anchor="w",
                                 wraplength=280, justify="left")
        self._err.pack(fill="x", pady=(6, 0))
        shown: list = []

        def pick(path: str, name: str):
            try:
                if deck_id is None:
                    self._edit = self._deck.add_deck(name, path)
                    app = ready.app_for(path)
                    if app:                 # a known app's deck starts full
                        self._deck.add_keys([ready.key_of(app, r, path) for r in app.keys if r.first],
                                            self._edit)
                else:
                    have = next(d["apps"] for d in self._deck.decks() if d["id"] == deck_id)
                    self._deck.edit_deck(deck_id, apps=have + [path])
            except (ValueError, StopIteration) as e:
                self._error(str(e) or "That deck has been deleted")
                return
            self._show_deck_panel(self._edit if deck_id is None else deck_id)
            self._draw()

        def fill():
            if not holder.winfo_exists():
                return
            taken = [a for d in self._deck.decks() for a in d["apps"]]
            from .deck import same_program
            progs = [(p, n) for p, n in self._open_programs()
                     if not any(same_program(p, t) for t in taken)]
            if [p for p, _ in progs] != shown or any(
                    self._apps is not None and not self._prog_names.get(p, (0, 0, False))[2]
                    for p, _ in progs):
                shown[:] = [p for p, _ in progs]
                for w in holder.winfo_children():
                    w.destroy()
                for p, n in progs:
                    ctk.CTkButton(holder, text=f"  {self._program_name(p)}", image=self._program_icon(p),
                                  anchor="w", height=34, corner_radius=4, fg_color=FIELD,
                                  hover_color=LINE, text_color=TEXT, font=(UI, 12),
                                  command=lambda p=p: pick(p, self._program_name(p))
                                  ).pack(fill="x", pady=(0, 4))
                if not progs:
                    ctk.CTkLabel(holder, text="Nothing else is open", font=(MONO, 10),
                                 text_color=MUTED, anchor="w").pack(fill="x")
            self.after(2000, fill)          # a program opened meanwhile shows up
        fill()

    # ── Panel: the selected slot ──────────────────────────────────────────────

    def _kind_wall(self, parent, slot: int, kind: Optional[str]):
        """The kinds laid like bricks: three, two set half a brick in, three,
        with a thin gap for mortar. Every brick is two of six equal columns
        wide."""
        wall = ctk.CTkFrame(parent, fg_color="transparent")
        for c in range(6):
            wall.grid_columnconfigure(c, weight=1, uniform="brick")
        for i, (name, value) in enumerate(KINDS):
            row, col = ((0, 0), (0, 2), (0, 4), (1, 1), (1, 3), (2, 0), (2, 2), (2, 4))[i]
            on = value == kind
            ctk.CTkButton(
                wall, text=name, font=(UI, 11), height=30, corner_radius=4,
                fg_color=ACCENT if on else FIELD, hover_color=ACCENT if on else LINE,
                text_color=TEXT, border_width=0,
                command=lambda v=value: self._show_slot_panel(slot, v),
            ).grid(row=row, column=col, columnspan=2, sticky="ew",
                   padx=2, pady=(0 if row == 0 else 4, 0))
        return wall

    def _show_slot_panel(self, slot: int, kind: Optional[str] = None):
        self._clear_body()
        key = self._key_in(slot)
        kind = kind or (key["kind"] if key else None)
        cols = self._grid[0]
        b = self._body

        head = ctk.CTkFrame(b, fg_color="transparent")
        head.pack(fill="x", pady=(6, 0))
        _caps(head, f"Slot {slot + 1:02d}", TEXT).pack(side="left")
        _caps(head, f"row {slot // cols + 1} · col {slot % cols + 1}").pack(side="right")
        self._heading = ctk.CTkLabel(b, text=(key["label"] if key else "Empty slot"), font=(UI, 20, "bold"),
                                     text_color=TEXT, anchor="w")
        self._heading.pack(fill="x", pady=(10, 14))

        _caps(b, "What it does").pack(fill="x")
        self._kind_wall(b, slot, kind).pack(fill="x", pady=(6, 14))

        area = ctk.CTkFrame(b, fg_color="transparent")
        area.pack(fill="x")
        same = key if key and key["kind"] == kind else None
        if kind == "app":
            self._app_fields(area, slot, same)
        elif kind == "pc":
            self._choice_fields(area, slot, same, "action",
                                [(v, k) for k, v in PC_ACTIONS.items()], {"kind": "pc"})
            if same and same["action"] == "sound_out":
                self._output_fields(area, slot, same)
        elif kind == "page":
            self._choice_fields(area, slot, same, "page",
                                [(v, k) for k, v in PAGES.items()], {"kind": "page"})
        elif kind == "shortcut":
            self._shortcut_fields(area, slot, same)
            if not same:
                self._ready_fields(area, slot)
        elif kind == "link":
            self._link_fields(area, slot, same)
        elif kind == "live":
            self._choice_fields(area, slot, same, "reading",
                                [(v, k) for k, v in READINGS.items()], {"kind": "live"})
            gpu = same and same["reading"].startswith("gpu")
            note = ("No NVIDIA graphics card to read on this PC."
                    if gpu and same["id"] in self._live and self._live[same["id"]] is None
                    else "Read every two seconds while the deck is on your phone.")
            ctk.CTkLabel(area, text=note, font=(UI, 12), text_color=MUTED, justify="left",
                         anchor="w", wraplength=290).pack(fill="x", pady=(4, 0))
        elif kind == "steps":
            self._steps_fields(area, slot, same)
        elif kind == "brightness":
            if not same:
                self.after(0, lambda: self._apply(slot, {"kind": "brightness"}))
            ctk.CTkLabel(area, text="On the phone: hold the key, then turn it.\nA quick tap dims the screen.",
                         font=(UI, 12), text_color=MUTED, justify="left", anchor="w").pack(fill="x")

        if same:
            self._label_and_colour(b, slot, same)
            ctk.CTkButton(b, text="Remove key", height=30, corner_radius=4, fg_color="transparent",
                          border_width=1, border_color=LINE, hover_color=DANGER, text_color=MUTED,
                          font=(UI, 11), command=lambda: self._apply(slot, None)
                          ).pack(fill="x", side="bottom")
        self._err = ctk.CTkLabel(b, text="", font=(MONO, 10), text_color=kf.WARN,
                                 anchor="w", justify="left", wraplength=290)
        self._err.pack(fill="x", pady=(10, 0))

    def _ready(self) -> Optional[tuple]:
        """(app, its path) when the deck being edited follows an app with
        ready-made keys."""
        d = next((d for d in self._deck.decks() if d["id"] == self._edit), None)
        return ready.for_programs(d["apps"]) if d else None

    def _ready_fields(self, area, slot: int):
        """The deck's app's own shortcuts, one click each."""
        found = self._ready()
        if not found:
            return
        app, path = found
        area.pack_configure(fill="both", expand=True)
        _caps(area, f"Or one of {app.name}'s").pack(fill="x", pady=(18, 6))
        holder = ctk.CTkScrollableFrame(area, fg_color="transparent", height=150)
        holder.pack(fill="both", expand=True)
        holder._scrollbar.configure(height=150)
        holder.columnconfigure((0, 1), weight=1, uniform="ready")
        for i, r in enumerate(app.keys):
            ctk.CTkButton(holder, text=r.label, height=32, corner_radius=4, fg_color=FIELD,
                          hover_color=LINE, text_color=TEXT, font=(UI, 11),
                          command=lambda r=r: self._apply(slot, ready.key_of(app, r, path))
                          ).grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 6), pady=(0, 6))

    def _link_fields(self, area, slot: int, key: Optional[dict]):
        """The Link key: a web page, with the page's own icon. On a browser's
        deck it opens in that browser, elsewhere in the PC's own choice."""
        _caps(area, "Web page").pack(fill="x")
        row = ctk.CTkFrame(area, fg_color="transparent")
        row.pack(fill="x", pady=(6, 0))
        entry = ctk.CTkEntry(row, height=32, corner_radius=4, fg_color=FIELD, border_color=LINE,
                             text_color=TEXT, font=(UI, 12), placeholder_text="github.com")
        if key:
            entry.insert(0, key["url"])
        entry.pack(side="left", fill="x", expand=True)

        def save(_e=None):
            now = self._now(slot, key)
            try:
                url = clean_url(entry.get())
            except ValueError as e:
                self._error(str(e))
                return
            new = {**now, "kind": "link", "url": url}
            if now.get("url") != url:
                new["label"] = ""           # named after its new page
            d = next(d for d in self._deck.decks() if d["id"] == self._edit)
            browser = ready.browser_in(d["apps"])
            if browser and not now.get("url"):
                new["app"] = browser
            self._apply(slot, new)
        entry.bind("<Return>", save)
        ctk.CTkButton(row, text="Save", width=60, height=32, corner_radius=4, fg_color=ACCENT,
                      hover_color=ACCENT, text_color="#FFFFFF", font=(UI, 12, "bold"),
                      command=save).pack(side="left", padx=(6, 0))
        if not key:
            entry.after(50, lambda: entry.winfo_exists() and entry.focus_set())

    def _label_and_colour(self, b, slot: int, key: dict):
        _caps(b, "Label").pack(fill="x", pady=(16, 0))
        entry = ctk.CTkEntry(b, height=32, corner_radius=4, fg_color=FIELD, border_color=LINE,
                             text_color=TEXT, font=(UI, 12))
        entry.insert(0, key["label"])
        entry.pack(fill="x", pady=(6, 0))

        def save_label():
            text, now = entry.get().strip(), self._key_in(slot)
            if text and now and now["id"] == key["id"] and text != now["label"]:
                kept = self._deck.put(slot, {**now, "label": text}, deck=self._edit)
                self._heading.configure(text=kept["label"])
                self._draw()
        self._saves_as_typed(entry, save_label)

        _caps(b, "Colour").pack(fill="x", pady=(14, 0))
        row = ctk.CTkFrame(b, fg_color="transparent")
        row.pack(fill="x", pady=(6, 0))
        for name, fill in kf.FILLS.items():
            ctk.CTkButton(row, text="", width=28, height=28, corner_radius=4, fg_color=fill,
                          hover_color=fill, border_width=2,
                          border_color=TEXT if key["color"] == name else fill,
                          command=lambda n=name: self._apply(slot, {**self._now(slot, key), "color": n})
                          ).pack(side="left", padx=(0, 8))

    def _choice_fields(self, area, slot, key, field, choices, base, done=None):
        """done: what to do with the key made (a Steps key's step); by
        default it is saved in the slot."""
        done = done or (lambda k: self._apply(slot, k))

        def choose(value):
            now = self._now(slot, key)
            done({**now, **base, field: value, "label": now["label"] if now.get(field) == value else ""})
        grid = ctk.CTkFrame(area, fg_color="transparent")
        grid.pack(fill="x")
        for i, (text, value) in enumerate(choices):
            on = bool(key and key.get(field) == value)
            ctk.CTkButton(grid, text=text, height=34, corner_radius=4,
                          fg_color=ACCENT if on else FIELD, hover_color=ACCENT if on else LINE,
                          text_color=TEXT, font=(UI, 12),
                          command=lambda v=value: choose(v)
                          ).grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 6), pady=(0, 6))
        grid.columnconfigure((0, 1), weight=1)

    def _output_fields(self, area, slot, key):
        """The outputs a Sound output key moves between. None ticked: every
        output that is plugged in, except virtual ones (Steam's, say)."""
        from .actions import _VIRTUAL
        _caps(area, "Moves between").pack(fill="x", pady=(8, 0))
        try:
            outs = self._keys._actions.outputs()
        except Exception:
            outs = []
        if not outs:
            ctk.CTkLabel(area, text="No sound output is plugged in.", font=(MONO, 10),
                         text_color=MUTED, anchor="w").pack(fill="x", pady=(6, 0))
            return
        def virtual(o):
            return any(v in o["name"].lower() for v in _VIRTUAL)
        chosen = key.get("outputs") or [o["id"] for o in outs if not virtual(o)]
        # Virtual outputs (Steam's) are listed only once someone ticked them.
        outs = [o for o in outs if not virtual(o) or o["id"] in chosen]
        boxes = {}

        def save():
            ids = [i for i, b in boxes.items() if b.get()]
            self._apply(slot, {**self._now(slot, key), "outputs": ids})

        for o in outs:
            box = ctk.CTkCheckBox(area, text=o["name"] + ("   · playing" if o["on"] else ""),
                                  font=(UI, 11), text_color=TEXT if o["on"] else MUTED,
                                  fg_color=ACCENT, hover_color=ACCENT, border_color=LINE,
                                  checkbox_width=16, checkbox_height=16, corner_radius=3,
                                  command=save)
            if o["id"] in chosen:
                box.select()
            box.pack(fill="x", pady=(4, 0))
            boxes[o["id"]] = box

    # ── Steps keys (Dacx-plan E3) ─────────────────────────────────────────────

    @staticmethod
    def _step_text(s: dict) -> str:
        if s["kind"] == "wait":
            return f"Wait {s['ms'] / 1000:g} s"
        if s["kind"] == "app":
            return f"Open {s['label']}"
        if s["kind"] == "shortcut":
            return combo_text(s["keys"])
        return PC_ACTIONS.get(s.get("action"), "PC action")

    def _steps_fields(self, area, slot, key):
        """A Steps key: its steps top to bottom, each to edit, move or take
        out, and buttons to add one. A wait has its own - and +."""
        steps = list(key["steps"]) if key else []

        def save(new_steps) -> bool:
            return self._apply(slot, {**self._now(slot, key), "kind": "steps", "steps": new_steps})

        def move(i, d):
            s = list(steps)
            s[i], s[i + d] = s[i + d], s[i]
            save(s)

        def wait(i, d):
            ms = steps[i]["ms"]
            at = min(range(len(WAITS)), key=lambda j: abs(WAITS[j] - ms))
            j = max(0, min(len(WAITS) - 1, at + d))
            save(steps[:i] + [{"kind": "wait", "ms": WAITS[j]}] + steps[i + 1:])

        _caps(area, f"Steps · {len(steps)} of {MAX_STEPS}" if steps else "Steps").pack(fill="x")
        small = dict(width=24, height=24, corner_radius=3, fg_color="transparent", hover_color=LINE,
                     text_color=MUTED, font=(UI, 12))
        # Three rows show; more scroll, so the label and colour stay in the panel.
        holder = area
        if len(steps) > 3:
            holder = ctk.CTkScrollableFrame(area, height=3 * 34, fg_color="transparent",
                                            scrollbar_button_color=LINE, scrollbar_button_hover_color=MUTED)
            # customtkinter 5.2.2: the scrollbar's own 200 px holds the box open.
            holder._scrollbar.configure(height=3 * 34)
            holder.pack(fill="x")
        elif steps:
            holder = ctk.CTkFrame(area, fg_color="transparent")
            holder.pack(fill="x")
        for i, s in enumerate(steps):
            row = ctk.CTkFrame(holder, fg_color=FIELD, corner_radius=4)
            row.pack(fill="x", pady=(4, 0))
            ctk.CTkLabel(row, text=f"{i + 1:02d}", width=24, font=(MONO, 10, "bold"),
                         text_color=MUTED).pack(side="left", padx=(8, 2))
            if s["kind"] == "wait":
                ctk.CTkLabel(row, text=self._step_text(s), font=(UI, 12), text_color=TEXT,
                             anchor="w").pack(side="left", fill="x", expand=True, padx=(4, 0), pady=2)
            else:
                ctk.CTkButton(row, text=self._step_text(s), anchor="w", height=26, corner_radius=3,
                              fg_color="transparent", hover_color=LINE, text_color=TEXT, font=(UI, 12),
                              command=lambda i=i: self._show_step_panel(slot, key, i, steps[i]["kind"])
                              ).pack(side="left", fill="x", expand=True, pady=2)
            if len(steps) > 1:
                ctk.CTkButton(row, text="✕", command=lambda i=i: save(steps[:i] + steps[i + 1:]),
                              **small).pack(side="right", padx=(0, 6))
            if i < len(steps) - 1:
                ctk.CTkButton(row, text="↓", command=lambda i=i: move(i, 1), **small).pack(side="right")
            if i > 0:
                ctk.CTkButton(row, text="↑", command=lambda i=i: move(i, -1), **small).pack(side="right")
            if s["kind"] == "wait":
                ctk.CTkButton(row, text="+", command=lambda i=i: wait(i, 1), **small).pack(side="right")
                ctk.CTkButton(row, text="−", command=lambda i=i: wait(i, -1), **small).pack(side="right")

        if len(steps) < MAX_STEPS:
            _caps(area, "Add a step").pack(fill="x", pady=(10, 0))
            grid = ctk.CTkFrame(area, fg_color="transparent")
            grid.pack(fill="x", pady=(6, 0))
            adds = [("App", lambda: self._show_step_panel(slot, key, None, "app")),
                    ("PC action", lambda: self._show_step_panel(slot, key, None, "pc")),
                    ("Shortcut", lambda: self._show_step_panel(slot, key, None, "shortcut")),
                    ("Wait", lambda: save(steps + [{"kind": "wait", "ms": 500}]))]
            for i, (text, fn) in enumerate(adds):
                ctk.CTkButton(grid, text=text, height=30, corner_radius=4, fg_color=FIELD,
                              hover_color=LINE, text_color=TEXT, font=(UI, 12), command=fn
                              ).grid(row=0, column=i, sticky="ew", padx=(0, 6 if i < 3 else 0))
            grid.columnconfigure((0, 1, 2, 3), weight=1)

    def _show_step_panel(self, slot: int, key: Optional[dict], index: Optional[int], kind: str):
        """Picks what one step of a Steps key does, with the same picker,
        buttons or recorder as a key of that kind. index None adds a step."""
        self._clear_body()
        b = self._body
        steps = list(key["steps"]) if key else []
        step = steps[index] if index is not None else None
        n = (index if index is not None else len(steps)) + 1

        def back():
            self._show_slot_panel(slot, "steps")

        def done(new: dict):
            s = {k: v for k, v in new.items() if k not in ("id", "color")}
            steps2 = list(steps)
            if index is None:
                steps2.append(s)
            else:
                steps2[index] = s
            self._apply(slot, {**self._now(slot, key), "kind": "steps", "steps": steps2})

        head = ctk.CTkFrame(b, fg_color="transparent")
        head.pack(fill="x", pady=(6, 0))
        _caps(head, f"Slot {slot + 1:02d} · step {n:02d}", TEXT).pack(side="left")
        ctk.CTkButton(head, text="Back", width=60, height=24, corner_radius=4, fg_color=FIELD,
                      hover_color=LINE, text_color=TEXT, font=(UI, 11), command=back).pack(side="right")
        title = {"app": "An app", "pc": "A PC action", "shortcut": "A shortcut"}[kind]
        ctk.CTkLabel(b, text=title, font=(UI, 20, "bold"), text_color=TEXT,
                     anchor="w").pack(fill="x", pady=(10, 4 if kind == "app" else 14))
        if kind == "app":
            # Not obvious: the step after "Open" lands in whatever is in front.
            ctk.CTkLabel(b, text="A wait after it lets the next step reach the app.", font=(UI, 11),
                         text_color=MUTED, anchor="w").pack(fill="x", pady=(0, 10))
        area = ctk.CTkFrame(b, fg_color="transparent")
        area.pack(fill="x")
        if kind == "app":
            self._app_fields(area, slot, step, done=done)
        elif kind == "pc":
            self._choice_fields(area, slot, step, "action", [(v, k) for k, v in PC_ACTIONS.items()],
                                {"kind": "pc"}, done=done)
        elif kind == "shortcut":
            self._shortcut_fields(area, slot, step, done=done, back=back)
        self._err = ctk.CTkLabel(b, text="", font=(MONO, 10), text_color=kf.WARN,
                                 anchor="w", justify="left", wraplength=290)
        self._err.pack(fill="x", pady=(10, 0))

    def _app_fields(self, area, slot, key, done=None):
        """The App key: every app and game in the Start menu with its icon,
        to click (22 Dec 2026). Browse, or a path typed in the search, is
        for a program the Start menu doesn't have."""
        area.pack_configure(fill="both", expand=True)
        row = ctk.CTkFrame(area, fg_color="transparent")
        row.pack(fill="x")
        search = ctk.CTkEntry(row, height=32, corner_radius=4, fg_color=FIELD, border_color=LINE,
                              text_color=TEXT, font=(UI, 12), placeholder_text="Search apps and games")
        search.pack(side="left", fill="x", expand=True)
        cv = tk.Canvas(area, bg=PANEL_BG, highlightthickness=0, bd=0)
        cv.pack(fill="both", expand=True)
        self._size_picker(cv)

        def use(p: str, label: str = ""):
            p = p.strip()
            if not p:
                return
            now = self._now(slot, key)
            new = {**now, "kind": "app", "path": p}
            if now.get("path") != p:
                new["label"] = label
            self._picker_keep = (slot, cv.yview()[0])
            (done or (lambda k: self._apply(slot, k)))(new)

        def browse():
            p = filedialog.askopenfilename(parent=self, title="Choose a program",
                                           filetypes=[("Programs", "*.exe *.lnk *.bat *.cmd"), ("All files", "*.*")])
            if p:
                use(os.path.normpath(p))

        ctk.CTkButton(row, text="Browse", width=70, height=32, corner_radius=4, fg_color=FIELD,
                      hover_color=LINE, text_color=TEXT, font=(UI, 11), command=browse
                      ).pack(side="left", padx=(6, 0))

        from .keys import top_windows
        def pid_of(hwnd) -> int:
            pid = ctypes.c_ulong()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            return pid.value
        try:    # Dacx's own windows aren't an app to pick (run from source, Python looked like IDLE)
            windows = [(h, p) for h, p in top_windows() if pid_of(h) != os.getpid()]
        except Exception:
            windows = []
        self._picker = {"cv": cv, "slot": slot, "key": key, "use": use, "query": "",
                        "windows": windows, "shown": [], "rects": []}

        def typed(_e=None):
            self._picker["query"] = search.get().strip()
            cv.yview_moveto(0)
            self._draw_picker()

        def enter(_e=None):
            text = search.get().strip()
            if "\\" in text or "/" in text or text.lower().endswith(".exe"):
                use(text)                                   # a path, as before
            elif self._picker["shown"]:
                a = self._picker["shown"][0]
                use(a.path, a.name)

        def tile_of(_e=None) -> Optional[int]:
            for t in cv.gettags("current"):
                if t.startswith("t") and t[1:].isdigit():
                    return int(t[1:])
            return None

        def hover(on: bool):
            i = tile_of()
            if i is not None and i < len(self._picker["rects"]):
                cv.itemconfigure(self._picker["rects"][i], fill=FIELD if on else PANEL_BG)
            cv.configure(cursor="hand2" if on else "")

        def click(_e=None):
            i = tile_of()
            if i is not None and i < len(self._picker["shown"]):
                a = self._picker["shown"][i]
                use(a.path, a.name)

        search.bind("<KeyRelease>", typed)
        search.bind("<Return>", enter)
        cv.tag_bind("tile", "<Enter>", lambda e: hover(True))
        cv.tag_bind("tile", "<Leave>", lambda e: hover(False))
        cv.tag_bind("tile", "<Button-1>", click)
        cv.bind("<MouseWheel>", lambda e: cv.yview_scroll(-(e.delta // 40), "units"))
        cv.bind("<Configure>", lambda e: self._draw_picker())

        keep = self._picker_keep
        self._picker_keep = None
        if keep and keep[0] == slot:
            self.after(30, lambda: cv.winfo_exists() and cv.yview_moveto(keep[1]))
        self._load_apps()

    def _load_apps(self):
        if self._apps_loading or (self._apps is not None and time.time() - self._apps_when < 120):
            return
        self._apps_loading = True

        def work():
            try:
                listed = apps.sort_out(apps.start_menu())
            except Exception:
                listed = self._apps or []

            def done():
                unnamed = self._apps is None
                self._apps, self._apps_when, self._apps_loading = listed, time.time(), False
                self._draw_picker()
                if unnamed and self._deck_rows:
                    self._deck_rows()       # not the whole panel: its name may be being typed
            self._on_tk(done)
        threading.Thread(target=work, daemon=True).start()

    def _on_tk(self, fn):
        try:
            self.after(0, fn)
        except RuntimeError:          # the window has gone (Dacx quitting)
            pass

    def _want_icons(self, items):
        with self._icon_lock:
            for a in items:
                if a.path not in self._app_icons and a.path not in self._icon_queue:
                    self._icon_queue.append(a.path)
            if self._icon_busy or not self._icon_queue:
                return
            self._icon_busy = True
        threading.Thread(target=self._icon_worker, daemon=True).start()

    def _icon_worker(self):
        done = 0
        while True:
            with self._icon_lock:
                if not self._icon_queue:
                    self._icon_busy = False
                    break
                path = self._icon_queue.pop(0)
            try:
                png = apps.icon_of(path, 48)
                img = Image.open(io.BytesIO(png)).convert("RGBA") if png else None
            except Exception:
                img = None
            self._app_icons[path] = img
            done += 1
            if done % 8 == 0:
                self._on_tk(self._draw_picker)
        self._on_tk(self._draw_picker)

    def _tile_photo(self, path: str):
        if path not in self._app_photos and self._app_icons.get(path) is not None:
            side = round(32 * self._k)
            self._app_photos[path] = ImageTk.PhotoImage(self._app_icons[path].resize((side, side), Image.LANCZOS))
        return self._app_photos.get(path)

    @staticmethod
    def _two_lines(text: str, width: int, font) -> str:
        lines, line = [], ""
        for word in text.split():
            trial = f"{line} {word}".strip()
            if font.measure(trial) <= width:
                line = trial
                continue
            if line:
                lines.append(line)
            line = word
        lines.append(line)
        if len(lines) > 2:
            lines = lines[:2]
            lines[1] += "…"
        out = []
        for ln in lines:
            while font.measure(ln) > width and len(ln) > 2:
                ln = ln[:-2] + "…"
            out.append(ln)
        return "\n".join(out)

    def _draw_picker(self):
        p = self._picker
        if not p or not p["cv"].winfo_exists():
            return
        cv, k = p["cv"], self._k
        cv.delete("all")
        w = max(cv.winfo_width() / k, 200)
        cols, th = 4, 74
        tw = w / cols
        q = p["query"].casefold()
        listed = self._apps or []
        mine = sys.executable
        sections = [("Open now", apps.open_now(p["windows"], listed, mine)),
                    ("Games", [a for a in listed if a.game]),
                    ("Apps", [a for a in listed if not a.game])]
        current = os.path.normcase(p["key"]["path"]) if p["key"] else None
        shown, rects, y = [], [], 0
        for title, items in sections:
            items = [a for a in items if q in a.name.casefold()]
            if not items:
                continue
            cv.create_text(1, y + 7, text=f"{title.upper()}  {len(items)}", anchor="w",
                           font=self._mono(9, "bold"), fill=MUTED)
            y += 20
            for i, a in enumerate(items):
                n = len(shown)
                shown.append(a)
                tags = (f"t{n}", "tile")
                x0, y0 = (i % cols) * tw, y + (i // cols) * th
                cx = x0 + tw / 2
                rects.append(cv.create_rectangle(x0 + 2, y0 + 1, x0 + tw - 2, y0 + th - 3,
                                                 fill=PANEL_BG, outline="", tags=tags))
                img = self._tile_photo(a.path)
                if img:
                    cv.create_image(cx, y0 + 22, image=img, tags=tags)
                else:
                    cv.create_rectangle(cx - 15, y0 + 7, cx + 15, y0 + 37, fill=LINE, outline="", tags=tags)
                    cv.create_text(cx, y0 + 22, text=a.name[:1].upper(), font=self._mono(12, "bold"),
                                   fill=MUTED, tags=tags)
                on = current is not None and os.path.normcase(a.path) == current
                cv.create_text(cx, y0 + 44, text=self._two_lines(a.name, int(tw * k) - round(8 * k), self._tile_font),
                               anchor="n", justify="center", font=self._tile_font,
                               fill=TEXT if on else MUTED, tags=tags)
                if on:      # the canvas look's selection box, as on the deck
                    bx0, by0, bx1, by1 = x0 + 3, y0 + 2, x0 + tw - 3, y0 + th - 4
                    cv.create_rectangle(bx0, by0, bx1, by1, outline=ACCENT, width=k, tags=tags)
                    for hx, hy in ((bx0, by0), (bx1, by0), (bx0, by1), (bx1, by1)):
                        cv.create_rectangle(hx - 2, hy - 2, hx + 2, hy + 2, fill=ACCENT, outline="", tags=tags)
            y += -(-len(items) // cols) * th + 10
        if self._apps is None:
            cv.create_text(1, y + 8, text="Reading the Start menu…", anchor="w", font=self._mono(9), fill=MUTED)
            y += 24
        elif not shown:
            cv.create_text(w / 2, 24, text="Nothing by that name", font=self._mono(9), fill=MUTED)
        self._to_screen(cv)
        cv.configure(scrollregion=(0, 0, w * k, max(y * k, cv.winfo_height())))
        p["shown"], p["rects"] = shown, rects
        self._want_icons(shown)

    # ── Shortcut recording ────────────────────────────────────────────────────

    def _shortcut_fields(self, area, slot, key, done=None, back=None):
        _caps(area, "Keys").pack(fill="x")
        self._combo = ctk.CTkLabel(area, text=self._combo_of(key) if key else "None yet",
                                   font=(MONO, 18, "bold"), text_color=TEXT if key else MUTED, anchor="w")
        self._combo.pack(fill="x", pady=(6, 10))
        self._rec_btn = ctk.CTkButton(area, text="Record", height=34, corner_radius=4,
                                      fg_color=ACCENT, hover_color=ACCENT, text_color="#FFFFFF",
                                      font=(UI, 12, "bold"),
                                      command=lambda: self._start_recording(slot, key, done, back))
        self._rec_btn.pack(fill="x")

    @staticmethod
    def _combo_of(key: dict) -> str:
        from .deck import combo_text
        return combo_text(key["keys"])

    def _start_recording(self, slot, key, done=None, back=None):
        self._recording = (slot, key, done or (lambda k: self._apply(slot, k)),
                           back or (lambda: self._show_slot_panel(slot, "shortcut")))
        self._held = set()
        self.focus_force()
        self._cv.focus_set()
        self._rec_btn.configure(text="Press the keys now · Esc to stop")
        self._combo.configure(text="…", text_color=ACCENT)

    def _on_key_down(self, e):
        if not self._recording:
            return
        vk = e.keycode
        if vk == 0x1B:                      # Esc
            self._recording[3]()
            return "break"
        if vk in MODIFIERS:
            self._held.add(vk)
            return "break"
        slot, key, done, _ = self._recording
        self._recording = False
        # Left and right modifiers are kept as the plain one: either works.
        plain = {0xA0: 0x10, 0xA1: 0x10, 0xA2: 0x11, 0xA3: 0x11, 0xA4: 0x12, 0xA5: 0x12, 0x5C: 0x5B}
        mods = sorted({plain.get(m, m) for m in self._held}, key=[0x11, 0x12, 0x10, 0x5B].index)
        now = self._now(slot, key)
        new = {**now, "kind": "shortcut", "keys": mods + [vk]}
        if now and now.get("label") == self._combo_of(now):
            new["label"] = ""               # a label that was the old combination follows it
        done(new)
        return "break"

    def _on_key_up(self, e):
        self._held.discard(e.keycode)

    # ── Panel: this PC (pairing, phones, Spotify) ─────────────────────────────

    def _show_pc_panel(self):
        self._clear_body()
        b = self._body
        info = self._server.get_info()

        _caps(b, "This PC").pack(fill="x", pady=(6, 0))
        ctk.CTkLabel(b, text=socket.gethostname(), font=(UI, 20, "bold"), text_color=TEXT,
                     anchor="w").pack(fill="x", pady=(6, 0))
        self._address = ctk.CTkLabel(b, text="", font=(MONO, 11), text_color=MUTED, anchor="w")
        self._address.pack(fill="x")
        self._show_address(info)

        _caps(b, "Pairing code").pack(fill="x", pady=(18, 0))
        self._code_lbl = ctk.CTkLabel(b, text=self._fmt_code(info["code"]), font=(DISPLAY, 52),
                                      text_color=ACCENT, anchor="w")
        self._code_lbl.pack(fill="x")
        row = ctk.CTkFrame(b, fg_color="transparent")
        row.pack(fill="x", pady=(4, 0))
        self._qr_label = ctk.CTkLabel(row, text="", width=128, height=128)
        self._qr_label.pack(side="left")
        threading.Thread(target=self._render_qr, args=(info,), daemon=True).start()
        ctk.CTkLabel(row, text="Scan it in Dacx Mobile,\nor type the code.\n\nEach code pairs\none phone.",
                     font=(UI, 11), text_color=MUTED, justify="left", anchor="nw"
                     ).pack(side="left", fill="y", padx=(14, 0))

        self._phones_head = _caps(b, "Phones")
        self._phones_head.pack(fill="x", pady=(18, 0))
        self._device_list = ctk.CTkFrame(b, fg_color="transparent")
        self._device_list.pack(fill="x", pady=(6, 0))
        self._refresh_devices()

        _caps(b, "Spotify").pack(fill="x", pady=(18, 0))
        sp = ctk.CTkFrame(b, fg_color="transparent")
        sp.pack(fill="x", pady=(6, 0))
        self._sp_line = ctk.CTkLabel(sp, text="Not linked", font=(MONO, 10), text_color=MUTED,
                                     anchor="w", justify="left", wraplength=200)
        self._sp_line.pack(side="left", fill="x", expand=True)
        self._sp_btn = ctk.CTkButton(sp, text="Connect", width=86, height=28, corner_radius=4,
                                     fg_color=FIELD, hover_color=LINE, text_color=TEXT,
                                     font=(UI, 11), command=self._open_spotify_dialog)
        self._sp_btn.pack(side="right")
        self._update_spotify_ui(getattr(self, "_sp_status", None))

    def _show_address(self, info: dict):
        self._shown_ip = info["ip"]
        self._address.configure(text=f"{info['ip']} : {info['port']}")

    @staticmethod
    def _fmt_code(code: str) -> str:
        return f"{code[:3]} {code[3:]}"

    def show_pairing_code(self):
        """A code pairs one phone, and wrong codes lock pairing with a new
        one, so the code and QR on screen are redrawn when it changes."""
        if getattr(self, "_code_lbl", None) and self._code_lbl.winfo_exists():
            info = self._server.get_info()
            self._show_address(info)
            self._code_lbl.configure(text=self._fmt_code(info["code"]))
            threading.Thread(target=self._render_qr, args=(info,), daemon=True).start()
        self._refresh_devices()

    def _render_qr(self, info: dict):
        uri = f"dacx://{info['ip']}:{info['port']}?code={info['code']}"
        img = qrcode.make(uri, error_correction=qrcode.constants.ERROR_CORRECT_M, border=2)
        side = round(128 * self._k)
        img = img.convert("RGB").resize((side, side), Image.NEAREST)
        ctk_img = ctk.CTkImage(img, size=(128, 128))

        def show():
            if getattr(self, "_qr_label", None) and self._qr_label.winfo_exists():
                self._qr_label.configure(image=ctk_img)
        self._on_tk(show)

    def on_client_connected(self, info: dict):
        self._refresh_devices()

    def on_client_disconnected(self, cid: str):
        self._cursors.pop(cid, None)
        self._refresh_devices()
        self._draw()

    def _refresh_devices(self):
        """Every paired phone, lit while connected, with Forget for a lost
        one. A phone from before keys is listed only while connected."""
        clients = self._server.get_clients()
        self._rail.itemconfigure(self._rail_dot, fill=SUCCESS if clients else MUTED)
        self._rail.itemconfigure(self._rail_count, text=str(len(clients)),
                                 fill=TEXT if clients else MUTED)
        if not (getattr(self, "_device_list", None) and self._device_list.winfo_exists()):
            return
        phones = self._server.pairing.phones()
        online = {c["phone"] for c in clients if c["phone"]}
        for w in self._device_list.winfo_children():
            w.destroy()
        self._phones_head.configure(text=f"PHONES · {len(clients)} ONLINE")
        if not phones and not clients:
            ctk.CTkLabel(self._device_list, text="None paired yet", font=(MONO, 10),
                         text_color=MUTED, anchor="w").pack(fill="x")
            return
        for p in phones:
            self._device_row(p["name"], p["id"] in online, forget=p["id"])
        for c in clients:
            if not c["phone"]:
                self._device_row(c["name"], True, detail=c["ip"])

    def _device_row(self, name: str, connected: bool, forget: str = None, detail: str = None):
        row = ctk.CTkFrame(self._device_list, fg_color="transparent")
        row.pack(fill="x", pady=1)
        ctk.CTkLabel(row, text="●", text_color=SUCCESS if connected else MUTED,
                     font=(UI, 10), width=14).pack(side="left")
        ctk.CTkLabel(row, text=name, font=(UI, 12), text_color=TEXT).pack(side="left", padx=(4, 0))
        if forget:
            ctk.CTkButton(row, text="Forget", width=60, height=24, corner_radius=4,
                          fg_color="transparent", hover_color=DANGER, text_color=MUTED,
                          font=(UI, 10), command=lambda: self._forget(forget)).pack(side="right")
        elif detail:
            ctk.CTkLabel(row, text=detail, font=(MONO, 10), text_color=MUTED).pack(side="right")

    def _forget(self, phone_id: str):
        self._server.forget_phone(phone_id)
        self._refresh_devices()

    # ── Spotify link ──────────────────────────────────────────────────────────

    def _open_spotify_dialog(self):
        SpotifyDialog(self, self._spotify, self._on_spotify_authed)

    def _on_spotify_authed(self):
        if getattr(self, "_sp_btn", None) and self._sp_btn.winfo_exists():
            self._sp_btn.configure(text="Reconnect")
        threading.Thread(target=self._fetch_spotify, daemon=True).start()

    def _poll_spotify(self):
        threading.Thread(target=self._fetch_spotify, daemon=True).start()
        self.after(5_000, self._poll_spotify)

    def _fetch_spotify(self):
        status = self._spotify.get_status()
        linked = self._spotify.is_connected()
        self._on_tk(lambda: self._update_spotify_ui(status, linked))

    def _update_spotify_ui(self, status, linked: Optional[bool] = None):
        self._sp_status = status
        if not (getattr(self, "_sp_line", None) and self._sp_line.winfo_exists()):
            return
        if linked is not None:
            self._sp_linked = linked
        linked = getattr(self, "_sp_linked", False)
        self._sp_btn.configure(text="Reconnect" if linked else "Connect")
        if status and status.get("track"):
            state = "▶" if status.get("playing") else "❚❚"
            self._sp_line.configure(text=f"{state}  {status['track']}\n    {status.get('artist', '')}",
                                    text_color=TEXT)
        else:
            self._sp_line.configure(text="Linked" if linked else "Not linked", text_color=MUTED)

    # ── Phones on the canvas ──────────────────────────────────────────────────

    def phone_pressed(self, phone: dict, msg: dict, result: dict):
        """A phone used a key: its cursor moves there and the key flashes."""
        t = msg.get("type")
        slots = self._slots()
        ids = [k["id"] if k else None for k in slots]

        def slot_of(pred):
            return next((i for i, k in enumerate(slots) if k and pred(k)), None)

        if t == "press":
            slot = ids.index(msg.get("keyId")) if msg.get("keyId") in ids else None
        elif t == "brightness" and msg.get("action") == "set":
            slot = slot_of(lambda k: k["kind"] == "brightness")
        else:
            return
        cid = phone["id"]
        c = self._cursors.get(cid)
        if c is None:
            colour = PHONE_COLOURS[len(self._cursors) % len(PHONE_COLOURS)]
            c = self._cursors[cid] = {"name": phone["name"], "colour": colour,
                                     "image": ImageTk.PhotoImage(kf.cursor(phone["name"], colour, self._k)),
                                     "slot": None}
        c["slot"] = slot
        if slot is None:
            return
        if isinstance(result.get("micMuted"), bool):
            self._mic_muted[msg.get("keyId")] = result["micMuted"]
        self._flash[slot] = time.monotonic()
        self._draw()
        self.after(750, self._draw)

    # ── Ticking ───────────────────────────────────────────────────────────────

    def _read_live(self):
        """Every two seconds while the window is on screen: the readings of
        its live keys, read off the window's thread (a new sound output's
        name takes 400 ms), then the deck drawn again if one changed."""
        self.after(2000, self._read_live)
        if self._live_busy or not self.winfo_viewable():
            return
        if not any(k and (k["kind"] == "live" or k.get("action") == "sound_out")
                   for k in self._slots()):
            return
        self._live_busy = True

        def work():
            try:
                now = self._keys.readings(self._edit)
            except Exception as e:
                print(f"[Dacx] {e!r}")
                now = self._live

            def show():
                self._live_busy = False
                if now != self._live:
                    self._live = now
                    self._draw()
            self._on_tk(show)
        threading.Thread(target=work, daemon=True, name="dacx-live").start()

    def _tick(self):
        """Once a second: a phone in the other orientation is a new grid, the
        dot on the deck tabs moves to the deck the phones now show, and the
        address and QR code follow the WiFi, which is often not up yet when
        Dacx starts with Windows."""
        if self._deck.active != self._shown_seen:
            self._shown_seen = self._deck.active
            self._draw()
        if self._deck.phone_grid != self._grid:
            self._grid = self._deck.phone_grid
            # The selected slot's row and column moved with the grid.
            if self._sel is not None and not self._recording:
                self._show_slot_panel(self._sel)
            self._draw()
        if (self._address.winfo_exists() and self.winfo_viewable()
                and self._server.get_info()["ip"] != self._shown_ip):
            self.show_pairing_code()
        self.after(1000, self._tick)

    # ── Window close → tray ───────────────────────────────────────────────────

    def _on_close(self):
        # The server runs on either way, for the phone.
        if self.close_to_tray:
            self.withdraw()      # the tray icon brings it back
        else:
            self._minimize()     # no tray icon: the taskbar button does

    def _on_windows_close(self):
        """Close window, on the taskbar. Until 22 Dec 2026 it ended Dacx, and
        the phone lost its deck with it. Without a tray icon it still does:
        Dacx has no other way out then."""
        if self.close_to_tray:
            self.withdraw()
        else:
            self.quit()

    # ── From the tray ─────────────────────────────────────────────────────────

    def show_window(self):
        self._bring_to_front()

    def show_pairing(self):
        """The window, with this PC's code and QR in the panel."""
        self._bring_to_front()
        self._select(None)

    def no_tray(self):
        """The tray icon couldn't start. The window stays on screen, and
        closing it only minimises, so there is always a way back to it."""
        self.close_to_tray = False
        if self._start_hidden:
            self._start_hidden = False
            self.attributes("-alpha", 1.0)


# ── Spotify credentials dialog ────────────────────────────────────────────────

class SpotifyDialog(ctk.CTkToplevel):
    def __init__(self, parent, spotify: "SpotifyCtrl", on_success):
        super().__init__(parent, fg_color=PANEL_BG)
        self._spotify    = spotify
        self._on_success = on_success

        self.title("Connect Spotify")
        self.geometry("380x310")
        self.resizable(False, False)
        self.grab_set()
        self.after(250, lambda: _use_dacx_icon(self))

        ctk.CTkLabel(self, text="Connect Spotify",
                     font=(UI, 22, "bold"), text_color=TEXT).pack(pady=(20, 4))
        ctk.CTkLabel(
            self,
            text=(
                "Create a Spotify app at developer.spotify.com\n"
                "and set redirect URI: http://127.0.0.1:8888/callback"
            ),
            font=(UI, 10), text_color=MUTED, justify="center",
        ).pack(pady=(0, 16))

        ctk.CTkLabel(self, text="Client ID", font=(UI, 10),
                     text_color=MUTED, anchor="w").pack(fill="x", padx=24)
        self._id_entry = ctk.CTkEntry(self, placeholder_text="Paste Client ID", height=36)
        self._id_entry.pack(fill="x", padx=24, pady=(2, 10))

        ctk.CTkLabel(self, text="Client Secret", font=(UI, 10),
                     text_color=MUTED, anchor="w").pack(fill="x", padx=24)
        self._sec_entry = ctk.CTkEntry(self, placeholder_text="Paste Client Secret",
                                       show="•", height=36)
        self._sec_entry.pack(fill="x", padx=24, pady=(2, 16))

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=24)
        ctk.CTkButton(btns, text="Cancel", fg_color=FIELD, hover_color=LINE,
                      font=(UI, 11, "bold"), command=self.destroy
                      ).pack(side="left", expand=True, padx=(0, 4))
        self._auth_btn = ctk.CTkButton(btns, text="Authorize", fg_color=ACCENT, hover_color=ACCENT,
                                       font=(UI, 11, "bold"), command=self._do_auth)
        self._auth_btn.pack(side="left", expand=True, padx=(4, 0))

    def _do_auth(self):
        cid = self._id_entry.get().strip()
        sec = self._sec_entry.get().strip()
        if not cid or not sec:
            return
        self._auth_btn.configure(text="Waiting for browser…", state="disabled")
        threading.Thread(target=self._run_auth, args=(cid, sec), daemon=True).start()

    def _run_auth(self, cid: str, sec: str):
        try:
            self._spotify.authorize(cid, sec)
            self.after(0, self._on_success)
            self.after(0, self.destroy)
        except Exception as e:
            self.after(0, lambda: self._auth_btn.configure(
                text=f"Failed: {e}", state="normal"
            ))
