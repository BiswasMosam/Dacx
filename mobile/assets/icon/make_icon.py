"""Draws the Dacx mark: a 2 x 2 deck with one key picked, held in the canvas
selection box, the way you pick a slot in the PC window to fill it.

Writes the phone's launcher images and the PC's dacx.ico. Run from anywhere:
    python mobile/assets/icon/make_icon.py
then, in mobile/:
    dart run flutter_launcher_icons
"""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ICO = os.path.join(HERE, "..", "..", "..", "desktop", "dacx", "assets", "dacx.ico")

S = 1024
BG = (10, 10, 11)          # the canvas
KEY = (36, 36, 44)         # an empty key
ORANGE = (255, 82, 39)     # the picked key and the selection: the portfolio's orange
HANDLE = (244, 244, 248)


def mark(size, width, handles=True, tile=None):
    """The mark centred on a size x size image, the deck `width` wide.
    tile: draw a rounded canvas tile behind it, with this corner radius (0 to 0.5)."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if tile is not None:
        d.rounded_rectangle([0, 0, size - 1, size - 1], size * tile, fill=BG + (255,))
    gap = width * 0.12
    k = (width - gap) / 2
    x0 = y0 = (size - width) / 2
    picked = None
    for i in range(4):
        c, r = i % 2, i // 2
        x, y = x0 + c * (k + gap), y0 + r * (k + gap)
        box = [x, y, x + k, y + k]
        on = (c, r) == (1, 0)
        d.rounded_rectangle(box, k * 0.18, fill=(ORANGE if on else KEY) + (255,))
        if on:
            picked = box
    # The selection: a thin frame halfway into the gap, square handles on its corners.
    x0, y0, x1, y1 = picked
    o = gap * 0.45
    line = max(1, round(width * 0.022))
    d.rectangle([x0 - o, y0 - o, x1 + o, y1 + o], outline=ORANGE + (255,), width=line)
    if handles:
        h = width * 0.075
        for cx, cy in ((x0 - o, y0 - o), (x1 + o, y0 - o), (x0 - o, y1 + o), (x1 + o, y1 + o)):
            d.rectangle([cx - h / 2, cy - h / 2, cx + h / 2, cy + h / 2],
                        fill=HANDLE + (255,), outline=ORANGE + (255,), width=line)
    return img


def small(n):
    """Taskbar and tray sizes: drawn at 8x without handles (they would be a smudge), then scaled."""
    big = mark(n * 8, n * 8 * 0.66, handles=n >= 32, tile=0.22)
    return big.resize((n, n), Image.LANCZOS)


if __name__ == "__main__":
    # Phone, older launchers: the mark on a rounded canvas tile.
    mark(S, S * 0.56, tile=0.22).save(os.path.join(HERE, "icon.png"))
    # Phone, adaptive icon: the launcher may cut a circle 66/108 of the canvas wide,
    # so the mark (handles included) stays inside it. The inset is 0 in pubspec.yaml.
    mark(S, S * 0.36).save(os.path.join(HERE, "icon_foreground.png"))
    Image.new("RGBA", (S, S), BG + (255,)).save(os.path.join(HERE, "icon_background.png"))
    # PC: one .ico with every size Windows asks for, each drawn for its size.
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    frames = [small(n) for n in sizes]
    frames[-1].save(os.path.abspath(ICO), format="ICO", sizes=[(n, n) for n in sizes],
                    append_images=frames[:-1])
    print("icons written")
