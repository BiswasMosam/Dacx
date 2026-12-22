"""
Draws a deck key for the PC window, the way the phone draws it: a flat
sticky-note fill, the app's own icon or a glyph, and a mono label. Drawn with
Pillow at three times the size and scaled down, because Tk's canvas draws
round corners and text without smoothing.

Fonts: JetBrains Mono and Anton ship in assets/fonts (SIL Open Font License).
The glyphs come from Windows' own icon font.
"""

import ctypes
import io
import os
import sys
from functools import lru_cache
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

FONTS = os.path.join(os.path.dirname(__file__), "assets", "fonts")
MONO = os.path.join(FONTS, "JetBrainsMono-Regular.ttf")
MONO_BOLD = os.path.join(FONTS, "JetBrainsMono-Bold.ttf")
ANTON = os.path.join(FONTS, "Anton-Regular.ttf")

# The phone's colours (mobile/lib/theme.dart): keep the two in step.
CANVAS = "#0A0A0B"
GRID = "#151518"
KEY = "#17171C"
SLOT = "#0E0E11"
KNOB = "#1C1C22"
ORANGE = "#FF5227"   # the Dacx colour: the orange of Mosam's portfolio
TEXT = "#ECECF1"
MUTED = "#7A7A86"
INK = "#111114"
WARN = "#F5A524"
OK = "#34D399"
FILLS = {
    "plain": KEY, "orange": ORANGE, "yellow": "#F2B630", "green": "#6CCB86",
    "pink": "#F07AB4", "blue": "#6AA8F5",
}
SPOTIFY = "#1DB954"

# Windows 11's Segoe Fluent Icons, or Windows 10's Segoe MDL2 Assets.
_ICON_FONTS = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", f)
               for f in ("SegoeIcons.ttf", "segmdl2.ttf")]
GLYPHS = {"mute_mic": "\uE720", "mic_off": "\uF781", "screenshot": "\uE722",
          "lock": "\uE72E", "screen_off": "\uEA14", "brightness": "\uE706",
          "sound_out": "\uE7F5", "steps": "\uE8FD",
          "trackpad": "\uEFA5", "switch": "\uE8A9", "globe": "\uE774"}
# A ready-made shortcut's picture (deck.SHORTCUT_GLYPHS).
SHORTCUTS = {
    "add": "\uE710", "close": "\uE711", "undo": "\uE7A7", "back": "\uE72B", "forward": "\uE72A",
    "prev": "\uE892", "next": "\uE893", "reload": "\uE72C", "search": "\uE721", "star": "\uE734",
    "download": "\uE896", "upload": "\uE898", "globe": "\uE774", "private": "\uE727", "full": "\uE740",
    "mic": "\uE720", "headset": "\uE95B", "call": "\uE717", "up": "\uE70E", "down": "\uE70D",
    "emoji": "\uE76E", "pin": "\uE718", "keyboard": "\uE765", "play": "\uE768", "stop": "\uE71A",
    "heart": "\uEB51", "shuffle": "\uE8B1", "repeat": "\uE8EE", "queue": "\uE90B", "vol_down": "\uE993",
    "vol_up": "\uE995", "record": "\uE7C8", "stream": "\uE93E", "leave": "\uE778", "scene": "\uE7B5",
    "save": "\uE74E", "video": "\uE714", "share": "\uE72D", "terminal": "\uE756", "code": "\uE943",
    "sidebar": "\uE8A0", "split": "\uE7C4", "folder": "\uE8F4", "inbox": "\uE715"}

S = 3   # drawn at 3x, then scaled down


def ink(color: str) -> str:
    """Text on a key: light on a plain key, dark on every note."""
    return TEXT if color == "plain" or color not in FILLS else INK


def load_fonts_for_tk():
    """Makes the shipped fonts usable by name in Tk, for this process only."""
    if sys.platform != "win32":
        return
    for f in (MONO, MONO_BOLD, ANTON):
        ctypes.windll.gdi32.AddFontResourceExW(f, 0x10, 0)   # FR_PRIVATE


@lru_cache(maxsize=64)
def _font(path: str, px: int):
    return ImageFont.truetype(path, px)


@lru_cache(maxsize=16)
def _icon_font(px: int):
    for f in _ICON_FONTS:
        if os.path.exists(f):
            return ImageFont.truetype(f, px)
    return None


def _rgba(hex_color: str, alpha: int = 255) -> tuple:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def _centre_text(d: ImageDraw.ImageDraw, box: tuple, text: str, font, fill):
    x0, y0, x1, y1 = box
    l, t, r, b = d.multiline_textbbox((0, 0), text, font=font, align="center")
    d.multiline_text(((x0 + x1 - (r - l)) / 2 - l, (y0 + y1 - (b - t)) / 2 - t), text,
                     font=font, fill=fill, align="center")


def _fit(d, text: str, path: str, px: int, width: int):
    """The largest font size up to px at which text fits width."""
    while px > 7 * S:
        f = _font(path, px)
        l, _, r, _ = d.multiline_textbbox((0, 0), text, font=f)
        if r - l <= width:
            return f
        px -= S
    return _font(path, px)


def empty_slot(size: int, hover: bool = False, px: Optional[int] = None) -> Image.Image:
    """size: how big the window lays it out. px: how many pixels that is on
    this screen (more than size when Windows is set to 125 % or 150 %)."""
    n = size * S
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    radius = max(10, min(20, int(size * 0.16))) * S
    d.rounded_rectangle((0, 0, n - 1, n - 1), radius, fill=_rgba(SLOT),
                        outline=_rgba("#FFFFFF", 26 if hover else 12), width=S)
    if hover:
        _centre_text(d, (0, 0, n, n), "+", _font(MONO, int(n * 0.3)), _rgba(MUTED))
    return img.resize((px or size, px or size), Image.LANCZOS)


def render(key: dict, size: int, icon_png: Optional[bytes] = None,
           mic_muted: bool = False, live: Optional[dict] = None,
           px: Optional[int] = None) -> Image.Image:
    """live: what a live key reads now, or where a Sound output key's sound
    is going (live.py); None before the first reading. size and px: as for
    empty_slot()."""
    n = size * S
    color = key.get("color", "plain")
    kind, page = key.get("kind"), key.get("page")
    fill, fg = FILLS.get(color, KEY), ink(color)
    if kind == "page" and page == "spotify":
        fill, fg = SPOTIFY, INK            # Spotify's own green, as on the phone
    elif kind == "page" and page == "media" and color == "plain":
        fill, fg = ORANGE, INK

    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    radius = max(10, min(20, int(size * 0.16))) * S
    d.rounded_rectangle((0, 0, n - 1, n - 1), radius, fill=_rgba(fill),
                        outline=_rgba("#FFFFFF", 20), width=S)

    label_px = int(max(8.5, min(11.5, size * 0.1)) * S)
    label_h = int(label_px * 2.4)
    art = (int(n * 0.12), int(n * 0.1), n - int(n * 0.12), n - label_h)
    ax0, ay0, ax1, ay1 = art
    side = min(ax1 - ax0, ay1 - ay0)

    if kind == "page" and page == "media":
        _media_glyph(d, art, side, fg)
    elif kind == "page" and page == "spotify":
        _spotify_mark(d, art, side * 0.62)
    elif kind in ("page", "switch") or (kind == "shortcut" and key.get("glyph")) or (
            kind == "link" and not icon_png):
        glyph = SHORTCUTS.get(key.get("glyph")) if kind == "shortcut" else GLYPHS[
            {"page": "trackpad", "link": "globe"}.get(kind, kind)]
        f = _icon_font(int(side * 0.52))
        if f and glyph:
            _centre_text(d, art, glyph, f, _rgba(fg))
    elif kind in ("app", "link"):
        if icon_png:
            icon = Image.open(io.BytesIO(icon_png)).convert("RGBA")
            s = int(n * 0.5)
            icon = icon.resize((s, s), Image.LANCZOS)
            if key.get("missing"):
                icon.putalpha(icon.getchannel("A").point(lambda a: a * 35 // 100))
            img.alpha_composite(icon, ((n - s) // 2, (ay0 + ay1 - s) // 2))
        else:
            letter = (key.get("label") or "?")[:1].upper()
            _centre_text(d, art, letter, _font(ANTON, int(side * 0.85)),
                         _rgba(fg, 90 if key.get("missing") else 255))
    elif kind == "pc":
        action = key.get("action")
        glyph = GLYPHS["mic_off" if action == "mute_mic" and mic_muted else action]
        f = _icon_font(int(side * 0.62))
        if f:
            _centre_text(d, art, glyph, f, _rgba(fg))
    elif kind == "shortcut":
        parts = (key.get("combo") or "").split("+")
        text = "+\n".join(parts) if len(parts) > 2 else "+".join(parts)
        f = _fit(d, text, MONO_BOLD, int(max(11, min(18, size * 0.2)) * S), ax1 - ax0)
        _centre_text(d, art, text, f, _rgba(fg))
    elif kind == "live":
        _reading(d, art, live, fg, fill)
    elif kind == "steps":
        f = _icon_font(int(side * 0.62))
        if f:
            _centre_text(d, art, GLYPHS["steps"], f, _rgba(fg))
    elif kind == "brightness":
        cx, cy, r = (ax0 + ax1) / 2, (ay0 + ay1) / 2, side * 0.42
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_rgba(KNOB), outline=_rgba("#FFFFFF", 20), width=S)
        f = _icon_font(int(r * 0.9))
        if f:
            _centre_text(d, (cx - r, cy - r, cx + r, cy + r), GLYPHS["brightness"], f, _rgba(WARN))

    label = (key.get("label") or "").upper()
    if kind == "pc" and key.get("action") == "sound_out" and live and live.get("text"):
        label = live["text"].upper()           # where the sound is going now
    if kind == "shortcut" and label == (key.get("combo") or "").upper():
        label = "SHORTCUT"
    # Shrink to fit a small key (a phone upright shows 3 x 8), and only then cut.
    f = _fit(d, label, MONO_BOLD, label_px, n - 10 * S) if label else _font(MONO_BOLD, label_px)
    while label and d.textlength(label, font=f) > n - 10 * S:
        label = label[:-1]
    _centre_text(d, (0, n - label_h, n, n - int(n * 0.06)), label, f, _rgba(fg, 217))

    lit = WARN if (key.get("missing") or mic_muted) else None
    if lit:
        r = 3.5 * S
        cx, cy = n - max(6, min(12, size * 0.09)) * S - r, max(6, min(12, size * 0.09)) * S + r
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_rgba(lit))
    return img.resize((px or size, px or size), Image.LANCZOS)


def _mix(a: str, b: str, t: float) -> tuple:
    """a, moved t of the way to b, opaque. Pillow's draw replaces pixels
    rather than blending them, so a see-through colour would cut a hole."""
    pa, pb = _rgba(a), _rgba(b)
    return tuple(round(x + (y - x) * t) for x, y in zip(pa[:3], pb[:3])) + (255,)


def _reading(d, art, live: Optional[dict], color: str, fill: str):
    """A live key's face: the number big, its unit small under it, and a bar
    filled to its level. Two dots until the first reading comes."""
    ax0, ay0, ax1, ay1 = art
    w, h = ax1 - ax0, ay1 - ay0
    unit = (live or {}).get("unit") or ""
    level = (live or {}).get("level")
    bar_h = max(2 * S, int(h * 0.06))
    num_box = (ax0, ay0, ax1, ay1 - bar_h * 3 - (int(h * 0.18) if unit else 0))
    if live and live.get("text"):
        f = _fit(d, live["text"], ANTON, int((num_box[3] - num_box[1]) * 0.95), int(w * 0.9))
        _centre_text(d, num_box, live["text"], f, _rgba(color))
    else:
        _centre_text(d, num_box, "··", _font(MONO_BOLD, int(h * 0.3)), _mix(fill, color, 0.35))
    if unit:
        _centre_text(d, (ax0, num_box[3], ax1, ay1 - bar_h * 2), unit,
                     _font(MONO_BOLD, int(h * 0.14)), _mix(fill, color, 0.8))
    if isinstance(level, (int, float)):
        x0, x1, y1 = ax0 + w * 0.12, ax1 - w * 0.12, ay1 - bar_h
        d.rounded_rectangle((x0, y1 - bar_h, x1, y1), bar_h / 2, fill=_mix(fill, color, 0.18))
        # Running hot shows in amber, on a dark key; a note's ink is already dark.
        lit = WARN if level >= 0.85 and fill == KEY else color
        if level > 0:
            d.rounded_rectangle((x0, y1 - bar_h, x0 + max(bar_h, (x1 - x0) * min(1, level)), y1),
                                bar_h / 2, fill=_rgba(lit))


def _media_glyph(d, art, side, color):
    ax0, ay0, ax1, ay1 = art
    w, h = side * 0.62, side * 0.62 * 0.6
    x, y = (ax0 + ax1 - w) / 2, (ay0 + ay1 - h) / 2
    d.polygon([(x + w * 0.04, y + h * 0.08), (x + w * 0.46, y + h * 0.5), (x + w * 0.04, y + h * 0.92)], fill=color)
    for bx in (0.58, 0.82):
        d.rounded_rectangle((x + w * bx, y + h * 0.1, x + w * (bx + 0.12), y + h * 0.9), w * 0.03, fill=color)


def _spotify_mark(d, art, size):
    ax0, ay0, ax1, ay1 = art
    cx, cy, r = (ax0 + ax1) / 2, (ay0 + ay1) / 2, size / 2
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(0, 0, 0, 255))
    green = _rgba(SPOTIFY)
    for i, (wr, dy, thick) in enumerate(((0.62, -0.22, 0.11), (0.5, 0.04, 0.09), (0.38, 0.27, 0.075))):
        rr = r * wr * 1.6
        box = (cx - rr, cy + r * dy - rr * 0.18, cx + rr, cy + r * dy + rr * 1.6)
        d.arc(box, 235, 305, fill=green, width=max(1, int(r * thick)))


def cursor(name: str, color: str, scale: float = 1.0) -> Image.Image:
    """A phone's cursor on the canvas: an arrow and its name on a note."""
    f = _font(MONO_BOLD, 10 * S)
    tw = int(d_len(name, f))
    w, h = tw + 14 * S + 14 * S, 34 * S
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fill = _rgba(FILLS.get(color, FILLS["yellow"]))
    d.polygon([(1 * S, 1 * S), (1 * S, 15 * S), (5 * S, 11 * S), (8 * S, 17 * S),
               (10 * S, 16 * S), (7 * S, 10 * S), (12 * S, 10 * S)],
              fill=fill, outline=_rgba(INK))
    d.rectangle((12 * S, 15 * S, 12 * S + tw + 12 * S, 15 * S + 17 * S), fill=fill)
    d.text((18 * S, 17 * S), name, font=f, fill=_rgba(INK))
    return img.resize((int(w / S * scale), int(h / S * scale)), Image.LANCZOS)


def d_len(text: str, font) -> float:
    return ImageDraw.Draw(Image.new("RGBA", (1, 1))).textlength(text, font=font)
