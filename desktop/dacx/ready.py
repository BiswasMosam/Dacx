"""
Ready-made keys for common apps (asked 22 Dec 2026): what each app's own
keyboard shortcuts do, named and with a picture, so a new app deck starts
full and the rest are one click away in the PC window.

They are ordinary Shortcut keys, kept in deck.json like any other: rename,
recolour, move or record over them. Each keeps the app it is for ("app"), so
a press lands there and nowhere else (keys.shortcut).

Only shortcuts an app has out of the box are listed. OBS has none: its keys
send combinations that nothing else uses, to be given to OBS once.
"""

import os
from typing import NamedTuple, Optional

CTRL, SHIFT, ALT = 0x11, 0x10, 0x12
ESC, SPACE, TAB, ENTER = 0x1B, 0x20, 0x09, 0x0D
LEFT, UP, RIGHT, DOWN = 0x25, 0x26, 0x27, 0x28
PGUP, PGDN = 0x21, 0x22
SLASH, BACKTICK, PLUS = 0xBF, 0xC0, 0xBB


def _f(n: int) -> int:
    return 0x6F + n


class Ready(NamedTuple):
    label: str
    keys: tuple
    glyph: str
    first: bool = True      # on the deck from the start; the others wait in the list


class App(NamedTuple):
    name: str
    programs: tuple         # file names, lower case
    keys: tuple
    browser: bool = False
    note: Optional[str] = None
    everywhere: bool = False    # its shortcuts work without the app in front


def _k(label, glyph, *keys, first=True):
    return Ready(label, keys, glyph, first)


def _browser(name: str, *programs: str, private=("Incognito", ord("N"))) -> App:
    return App(name, programs, (
        _k("New tab", "add", CTRL, ord("T")),
        _k("Close tab", "close", CTRL, ord("W")),
        _k("Reopen tab", "undo", CTRL, SHIFT, ord("T")),
        _k("Previous tab", "prev", CTRL, SHIFT, TAB),
        _k("Next tab", "next", CTRL, TAB),
        _k("Reload", "reload", CTRL, ord("R")),
        _k("Back", "back", ALT, LEFT),
        _k("Forward", "forward", ALT, RIGHT),
        _k("Address bar", "globe", CTRL, ord("L"), first=False),
        _k("Find", "search", CTRL, ord("F"), first=False),
        _k("Bookmark", "star", CTRL, ord("D"), first=False),
        _k("Downloads", "download", CTRL, ord("J"), first=False),
        _k(private[0], "private", CTRL, SHIFT, private[1], first=False),
        _k("Full screen", "full", _f(11), first=False),
    ), browser=True)


APPS = (
    _browser("Chrome", "chrome.exe"),
    _browser("Edge", "msedge.exe", private=("InPrivate", ord("N"))),
    _browser("Brave", "brave.exe", private=("Private window", ord("N"))),
    _browser("Firefox", "firefox.exe", private=("Private window", ord("P"))),
    _browser("Opera", "opera.exe", private=("Private window", ord("N"))),
    _browser("Vivaldi", "vivaldi.exe", private=("Private window", ord("N"))),
    App("Discord", ("discord.exe",), (
        _k("Mute", "mic", CTRL, SHIFT, ord("M")),
        _k("Deafen", "headset", CTRL, SHIFT, ord("D")),
        _k("Answer call", "call", CTRL, ENTER),
        _k("Find a chat", "search", CTRL, ord("K")),
        _k("Unread up", "up", ALT, SHIFT, UP),
        _k("Unread down", "down", ALT, SHIFT, DOWN),
        _k("Upload", "upload", CTRL, SHIFT, ord("U")),
        _k("Emoji", "emoji", CTRL, ord("E"), first=False),
        _k("Pins", "pin", CTRL, ord("P"), first=False),
        _k("All shortcuts", "keyboard", CTRL, SLASH, first=False),
    )),
    App("Spotify", ("spotify.exe",), (
        _k("Play / pause", "play", SPACE),
        _k("Previous", "prev", CTRL, LEFT),
        _k("Next", "next", CTRL, RIGHT),
        _k("Like", "heart", ALT, SHIFT, ord("B")),
        _k("Shuffle", "shuffle", CTRL, ord("S")),
        _k("Repeat", "repeat", CTRL, ord("R")),
        _k("Search", "search", CTRL, ord("K")),
        _k("Queue", "queue", ALT, SHIFT, ord("Q")),
        _k("Volume down", "vol_down", CTRL, DOWN, first=False),
        _k("Volume up", "vol_up", CTRL, UP, first=False),
        _k("All shortcuts", "keyboard", CTRL, SLASH, first=False),
    )),
    App("OBS", ("obs64.exe", "obs32.exe"), (
        _k("Record", "record", CTRL, SHIFT, ALT, _f(1)),
        _k("Stop recording", "stop", CTRL, SHIFT, ALT, _f(2)),
        _k("Stream", "stream", CTRL, SHIFT, ALT, _f(3)),
        _k("Stop stream", "leave", CTRL, SHIFT, ALT, _f(4)),
        _k("Mute mic", "mic", CTRL, SHIFT, ALT, _f(5)),
        _k("Scene 1", "scene", CTRL, SHIFT, ALT, _f(6)),
        _k("Scene 2", "scene", CTRL, SHIFT, ALT, _f(7)),
        _k("Scene 3", "scene", CTRL, SHIFT, ALT, _f(8)),
        _k("Save replay", "save", CTRL, SHIFT, ALT, _f(9), first=False),
        _k("Virtual camera", "video", CTRL, SHIFT, ALT, _f(10), first=False),
    ), everywhere=True,
        note="OBS has no shortcuts of its own. Once: in OBS open Settings, Hotkeys, click a "
             "field, and press its key on your phone."),
    App("VS Code", ("code.exe",), (
        _k("Commands", "keyboard", CTRL, SHIFT, ord("P")),
        _k("Go to file", "search", CTRL, ord("P")),
        _k("Save", "save", CTRL, ord("S")),
        _k("Terminal", "terminal", CTRL, BACKTICK),
        _k("Comment", "code", CTRL, SLASH),
        _k("Run", "play", _f(5)),
        _k("Stop", "stop", SHIFT, _f(5)),
        _k("Sidebar", "sidebar", CTRL, ord("B")),
        _k("Split", "split", CTRL, 0xDC, first=False),
        _k("Find in files", "search", CTRL, SHIFT, ord("F"), first=False),
        _k("Format file", "code", SHIFT, ALT, ord("F"), first=False),
        _k("Close file", "close", CTRL, ord("W"), first=False),
    )),
    App("VLC", ("vlc.exe",), (
        _k("Play / pause", "play", SPACE),
        _k("Previous", "prev", ord("P")),
        _k("Next", "next", ord("N")),
        _k("Back 10 s", "back", ALT, LEFT),
        _k("Forward 10 s", "forward", ALT, RIGHT),
        _k("Full screen", "full", ord("F")),
        _k("Mute", "vol_down", ord("M")),
        _k("Stop", "stop", ord("S"), first=False),
        _k("Subtitles", "keyboard", ord("V"), first=False),
    )),
    App("Zoom", ("zoom.exe",), (
        _k("Mute", "mic", ALT, ord("A")),
        _k("Camera", "video", ALT, ord("V")),
        _k("Share screen", "share", ALT, ord("S")),
        _k("Raise hand", "up", ALT, ord("Y")),
        _k("Record", "record", ALT, ord("R")),
        _k("Leave", "leave", ALT, ord("Q")),
    )),
    App("Teams", ("ms-teams.exe", "teams.exe"), (
        _k("Mute", "mic", CTRL, SHIFT, ord("M")),
        _k("Camera", "video", CTRL, SHIFT, ord("O")),
        _k("Share screen", "share", CTRL, SHIFT, ord("E")),
        _k("Raise hand", "up", CTRL, SHIFT, ord("K")),
        _k("Leave", "leave", CTRL, SHIFT, ord("H")),
    )),
    App("Slack", ("slack.exe",), (
        _k("Find a chat", "search", CTRL, ord("K")),
        _k("New message", "add", CTRL, ord("N")),
        _k("Unread", "inbox", CTRL, SHIFT, ord("A")),
        _k("Threads", "split", CTRL, SHIFT, ord("T")),
        _k("Unread up", "up", ALT, SHIFT, UP),
        _k("Unread down", "down", ALT, SHIFT, DOWN),
    )),
    App("File Explorer", ("explorer.exe",), (
        _k("New folder", "folder", CTRL, SHIFT, ord("N")),
        _k("New tab", "add", CTRL, ord("T")),
        _k("Close tab", "close", CTRL, ord("W")),
        _k("Up", "up", ALT, UP),
        _k("Back", "back", ALT, LEFT),
        _k("Forward", "forward", ALT, RIGHT),
        _k("Undo", "undo", CTRL, ord("Z")),
        _k("Search", "search", CTRL, ord("F")),
    )),
    App("Terminal", ("windowsterminal.exe",), (
        _k("New tab", "add", CTRL, SHIFT, ord("T")),
        _k("Close", "close", CTRL, SHIFT, ord("W")),
        _k("Next tab", "next", CTRL, TAB),
        _k("Previous tab", "prev", CTRL, SHIFT, TAB),
        _k("Split", "split", SHIFT, ALT, PLUS),
        _k("Stop command", "stop", CTRL, ord("C")),
        _k("Find", "search", CTRL, SHIFT, ord("F")),
    )),
    App("PowerPoint", ("powerpnt.exe",), (
        _k("Start show", "play", _f(5)),
        _k("From this slide", "next", SHIFT, _f(5)),
        _k("Previous slide", "back", PGUP),
        _k("Next slide", "forward", PGDN),
        _k("Black screen", "stop", ord("B")),
        _k("End show", "close", ESC),
        _k("New slide", "add", CTRL, ord("M"), first=False),
        _k("Save", "save", CTRL, ord("S"), first=False),
    )),
    App("Photoshop", ("photoshop.exe",), (
        _k("Undo", "undo", CTRL, ord("Z")),
        _k("Redo", "reload", CTRL, SHIFT, ord("Z")),
        _k("Save", "save", CTRL, ord("S")),
        _k("New layer", "add", CTRL, SHIFT, ord("N")),
        _k("Duplicate layer", "split", CTRL, ord("J")),
        _k("Deselect", "close", CTRL, ord("D")),
        _k("Fit on screen", "full", CTRL, ord("0")),
    )),
)


def app_for(path: Optional[str]) -> Optional[App]:
    base = os.path.basename((path or "").strip().strip('"')).lower()
    return next((a for a in APPS if base in a.programs), None)


def key_of(app: App, r: Ready, path: str) -> dict:
    """The deck key for one ready-made shortcut. path: the program itself."""
    key = {"kind": "shortcut", "keys": list(r.keys), "label": r.label, "glyph": r.glyph,
           "color": "plain"}
    if not app.everywhere:
        key["app"] = path
    return key


def for_programs(paths: list) -> Optional[tuple]:
    """(app, its path) for the first of a deck's programs that is known."""
    return next(((app_for(p), p) for p in paths if app_for(p)), None)


def browser_in(paths: list) -> Optional[str]:
    """The browser among a deck's programs: a Link key there opens in it."""
    return next((p for p in paths if (app_for(p) or APPS[-1]).browser), None)
