"""
A web page's own icon, for a Link key. The PC asks the page itself and nobody
else, once, and keeps the picture in the settings folder.
"""

import io
import re
import urllib.request
from html.parser import HTMLParser
from typing import Optional
from urllib.parse import urljoin, urlsplit

SIZE = 96
_MOST = 2_000_000
_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"   # some sites answer nothing to Python's own


def clean_url(text) -> str:
    """A web address as a Link key keeps it, or ValueError. Only http and
    https: any other kind of link could start a program."""
    url = str(text or "").strip()
    if url and "://" not in url:
        url = "https://" + url
    if len(url) > 2000 or re.search(r'[\s"<>\x00-\x1f]', url):
        raise ValueError("That isn't a web address")
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        raise ValueError("That isn't a web address") from None
    if parts.scheme.lower() not in ("http", "https") or not host or not (
            "." in host or host == "localhost" or ":" in host):
        raise ValueError("That isn't a web address")
    return url


def site_name(url: str) -> str:
    """github.com reads Github, docs.google.com reads Docs."""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    if not re.search(r"[a-z]", host):
        return host
    parts = host.split(".")
    if len(parts) > 2 and parts[0] in ("web", "app", "m"):      # web.whatsapp.com
        parts = parts[1:]
    return parts[0].capitalize()


class _Icons(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found: list = []        # (size, href)
        self.base: Optional[str] = None

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "base" and a.get("href") and self.base is None:
            self.base = a["href"]
        rel = a.get("rel", "").lower().split()
        href = a.get("href", "")
        if tag != "link" or not href or not ({"icon", "apple-touch-icon"} & set(rel)):
            return
        if "svg" in a.get("type", "") or urlsplit(href).path.lower().endswith(".svg"):
            return                   # Pillow doesn't draw SVG
        sizes = [int(n) for n in re.findall(r"(\d+)x\d+", a.get("sizes", "").lower())]
        self.found.append((max(sizes, default=180 if "apple-touch-icon" in rel else 32), href))


def _get(url: str) -> tuple:
    """(what is there, the address it came from after any redirects)."""
    req = urllib.request.Request(url, headers={"User-Agent": _AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=6) as r:
        return r.read(_MOST), r.geturl()


def _png(data: bytes) -> Optional[bytes]:
    from PIL import Image, ImageDraw, ImageStat
    try:
        img = Image.open(io.BytesIO(data))
        if img.width * img.height > 20_000_000:       # one real site's is 4000 x 4000
            return None
        img = img.convert("RGBA")
        if min(img.size) < 8 or img.getextrema()[3][1] == 0:
            return None
        seen = ImageStat.Stat(img.convert("L"), img.getchannel("A").point(lambda a: 255 if a > 64 else 0))
        dark = seen.count[0] and seen.mean[0] < 60
        out = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        fit = SIZE
        if dark:                     # GitHub's black mark can't be seen on a dark key
            ImageDraw.Draw(out).rounded_rectangle((0, 0, SIZE - 1, SIZE - 1), 20, fill="#ECECF1")
            fit = round(SIZE * 0.78)
        k = fit / max(img.size)
        img = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS)
        out.alpha_composite(img, ((SIZE - img.width) // 2, (SIZE - img.height) // 2))
        buf = io.BytesIO()
        out.save(buf, "PNG")
        return buf.getvalue()
    except Exception:                # whatever a site sent that isn't a picture
        return None


def fetch(url: str) -> Optional[bytes]:
    """The page's icon as a PNG, or None. Takes seconds: never on the window's thread."""
    host = urlsplit(url).hostname
    tries, elsewhere = [], []
    try:
        page, at = _get(url)
        p = _Icons()
        p.feed(page.decode("utf-8", "replace"))
        base = urljoin(at, p.base or "")
        # The smallest that is big enough, else the biggest.
        p.found.sort(key=lambda f: (f[0] < SIZE, f[0] if f[0] >= SIZE else -f[0]))
        found = [urljoin(base, href) for _, href in p.found[:4]]
        # Sent to another site (often to sign in): its icon is the last resort.
        here = (host or "").removeprefix("www.")
        if (urlsplit(at).hostname or "").removeprefix("www.") == here:
            tries = found
        else:
            elsewhere = found + [urljoin(at, "/favicon.ico")]
    except Exception:
        pass
    tries += [urljoin(url, "/favicon.ico"), urljoin(url, "/apple-touch-icon.png")] + elsewhere
    for t in tries:
        if not t.lower().startswith(("http://", "https://")):
            continue                 # a data: picture, or worse
        try:
            png = _png(_get(t)[0])
        except Exception:
            continue
        if png:
            return png
    return None
