# How Dacx is built

## Two halves

```
┌─────────────────┐          WiFi (LAN only)          ┌──────────────────────┐
│   Dacx Mobile   │ ◄──────── WebSocket ────────────► │   Dacx Desktop       │
│   (Flutter)     │            port 9876              │   (Python)           │
│                 │         nothing leaves            │                      │
│  tap keys       │            your router            │  controls your PC    │
└─────────────────┘                                   └──────────────────────┘
```

Both devices must be on the same WiFi. The desktop app shows a **6-digit pairing code** and a **QR code**. Scan it with the phone (or type the code) once. The PC answers with a key for that phone and keeps only its hash, and the phone signs in with the key from then on, across restarts of either side. Each code pairs one phone, and five wrong codes lock pairing for a while. The handshake is in [protocol.md](protocol.md).

## Staying connected

- Pairing is saved. The app reconnects on launch, when it returns to the foreground, and quietly in the background if the WiFi blinks. While it does, the keys dim, and after two seconds a note on the deck says so (the Media and Spotify pages show it in their rail's status light).
- A key tapped during a brief reconnect waits a few seconds for the link rather than failing.
- A 10 second heartbeat notices a dead connection before your next tap does.
- The screen stays awake and the system bars are hidden while Dacx is open, so it can sit on a stand next to the PC.

## Building the phone app

```bash
cd mobile
flutter pub get
flutter build apk --release --split-per-abi
# most phones: build/app/outputs/flutter-apk/app-arm64-v8a-release.apk (about 23 MB)
```

Release builds are signed with the key named in `mobile/android/key.properties`. The key and that file are kept out of git; without them the build falls back to the debug key. Keep the same key for every release so new versions install over the old one.

Run the tests with `flutter test` (GitHub runs them, plus `flutter analyze`, on every push). They cover QR and address parsing, the knob's "only the newest value" sender, the deck's grid maths, the deck kept for the next start, an app's icons kept across decks, every screen at six phone and tablet sizes in both orientations (keys must reach the screen edges and stay near square; a press sends only the key's id and shows a selection; a failed key says why; the brightness key dims and comes back), and the connection layer against a real local WebSocket server (pairing, wrong code, reply matching, reconnect, restore, the key kept across a PC restart, a forgotten phone, a lock, a phone saved by 0.2.0, a PC from before keys, a PC found at a new address, an answer from another PC ignored, an edit on the PC heard at once), a double tap on an app, the way back to the main deck, and every trackpad gesture.

## The phone app

Flutter, Android.

```
mobile/lib/
├── main.dart               # App shell, immersive mode, pair ↔ deck switch, reconnect pill
├── link.dart               # WebSocket link: pairing, request ids, reconnect, saved PC
├── deck.dart               # The deck the PC sends, kept with its icons for the next start
├── pacing.dart             # Poller (pauses in background) + LatestSender (knob/slider)
├── theme.dart              # Deck, the Dacx orange, canvas notes and Spotify (black & green) tokens
├── spotify.dart            # Spotify models + the drawn Spotify mark
├── screens/
│   ├── deck_screen.dart    # The PC's deck, edge to edge on a canvas grid, pressed by id
│   ├── trackpad_screen.dart # The PC's pointer: move, tap, scroll, drag
│   ├── media_screen.dart   # Media keys + knob
│   ├── spotify_screen.dart # Player, queue, devices
│   ├── pair_screen.dart    # Code entry
│   └── scan_screen.dart    # QR scanner
└── widgets/
    ├── side_rail.dart      # Left rail on Media, Spotify and pairing: back or logo, page name, PC status; the PC sheet
    ├── deck_key.dart       # A key: tile or art face, status light, press
    ├── canvas.dart         # The canvas grid, the selection box, the sticky note
    └── volume_knob.dart    # Rotary knob with LED ring (volume, and the brightness key)
```

`assets/fonts/` holds JetBrains Mono and Anton, both under the SIL Open Font License (the licence files sit beside them).

## The desktop app

Python and CustomTkinter, Windows.

```
desktop/
├── main.py               # Entry point: builds the parts, wires them, opens the window
├── dacx.spec             # How PyInstaller packs it into one Dacx.exe
├── requirements.txt
├── dacx/
│   ├── app_window.py     # The window: the deck on a canvas, and a panel for a slot or this PC
│   ├── keyface.py        # Draws a key for the window, the way the phone draws it
│   ├── deck.py           # deck.json: the keys, in slots; what the phone is told about each
│   ├── keys.py           # What each kind of key does: open or bring forward, PC keys, shortcuts
│   ├── ready.py          # Ready-made keys for common apps: Chrome, Discord, OBS and more
│   ├── favicon.py        # A Link key's icon, from the site itself
│   ├── pointer.py        # The trackpad: moves, clicks and scrolls the pointer
│   ├── apps.py           # The Start menu's apps and games with their icons, for the App picker
│   ├── live.py           # Live keys' readings: GPU (the NVIDIA driver's nvml.dll), CPU, memory, clock, sound output
│   ├── follow.py         # A deck per app: reads the program in front and picks the deck the phones show
│   ├── tray.py           # The tray icon and its menu: Open, Pair a phone, Start with Windows, Quit
│   ├── autostart.py      # Start with Windows: this user's Run key, started with --tray
│   ├── single.py         # One Dacx at a time: a second start shows the first one's window
│   ├── settings.py       # Where settings live, the port, and bringing them over from a Python install
│   ├── ws_server.py      # asyncio WebSocket server (LAN)
│   ├── pairing.py        # The code, each phone's key hash, the lock after wrong codes
│   ├── router.py         # One message from the phone, one call on the PC
│   ├── actions.py        # Volume · Brightness · Media keys · finding a program
│   ├── media_ctrl.py     # Windows media session: play, pause, now playing
│   ├── spotify_ctrl.py   # Spotify OAuth + playback, queue, devices
│   └── assets/fonts/     # JetBrains Mono and Anton (SIL Open Font License)
└── tests/                # The real server and wiring, with a fake PC underneath
```

Run the PC tests from `desktop/` with `python -m unittest discover -s tests -t . -v` (GitHub runs them on Windows on every push). They start the real server on `127.0.0.1` and talk to it the way the phone does: pairing and keys, the lock after wrong codes, a web page refused, finding the PC on the network, Start with Windows and the tray menu, one copy at a time, replies matched to taps, the knob, Pause that never toggles, the deck and every kind of key (an open app brought forward, a minimised one restored, Windows refusing a background app got round, a shortcut held and let go in order), an edit pushed to the phone, Spotify's errors, the App picker's list (web links, manuals and uninstallers left out, games told apart, a shortcut with arguments kept apart from its program) a Store app or a game opened and brought forward, the Sound output key, live keys (each reading, a PC without an NVIDIA card, one reading shared by two phones, the deck unchanged when a reading changes), Steps keys (steps run in order, a failing step stops the rest and is named, a second press refused while one runs, the steps kept off the phone), app decks (a program in front for two reads shows its deck, Alt+Tab and Dacx's own window change nothing, a Store app keeps its deck after an update, key ids unique across decks, an older deck.json still read, the way back to the main deck), an app closed by a double tap and one just opened left open, ready-made keys that never type into another program, Link keys and their icons, the trackpad (a held button let go when the phone drops), commands that don't wait for each other (a slow Spotify never holds up a key), and the PC window itself (a new name kept whatever is clicked next, recording, closing to the tray, and its size at 100% to 200% display scaling). The window opens on a Windows desktop of its own, which is never shown. The speakers, microphone, keys, programs, their windows, the lock, the screen, media session, Spotify, the registry, the tray, the Start menu, the pointer, the web, the GPU, the CPU, the memory and the clock are swapped for fakes, and a test that reaches the real one fails, so they are safe to run while you use the PC. One test does start a program: a small batch file it writes itself.

### Building Dacx.exe

```bash
cd desktop
pip install pyinstaller          # 6.19 built 0.3.0
python -m PyInstaller dacx.spec --noconfirm
# dist/Dacx.exe, about 29 MB, no console window
```

Its name, version and publisher in Properties come from `desktop/version_info.txt`: change the version there with `mobile/pubspec.yaml` at each release. It is built without UPX, which antivirus programs distrust. The exe is not code signed, so Windows shows *unknown publisher* on first run, and the firewall asks once before phones can reach it. Being one file, it unpacks itself on each start and listens about three seconds later.

Settings live in `%APPDATA%\Dacx`. A copy run from Microsoft Store Python keeps them in that Python's own private folder instead, so on its first start the exe copies them over (phones, deck and Spotify link), once, only if `%APPDATA%\Dacx` does not exist yet.

To run a second copy for testing without touching your real one, set `DACX_HOME` to a spare folder and `DACX_PORT` to a free port (say 9877). That copy also skips the copy-over and does not count as the one Dacx running.

## Tech stack

| Layer | Technology |
|---|---|
| Mobile | Flutter 3.38 · Dart · web_socket_channel · mobile_scanner · shared_preferences |
| Desktop UI | Python · CustomTkinter |
| Desktop system actions | pycaw · screen-brightness-control · ctypes |
| Media session | Windows GlobalSystemMediaTransportControls via pywinrt |
| Transport | asyncio WebSocket (`websockets`) |
| Spotify | spotipy · Spotify Web API |
| Pairing | 6-digit code + QR once, then a key per phone (LAN only) |

The front page banner is drawn by `node brand/generate.js`.

[Back to the front page](../README.md)
