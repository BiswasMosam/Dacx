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

- Pairing is saved. The app reconnects on launch, when it returns to the foreground, and quietly in the background if the WiFi blinks. While it does, the rail's status light turns amber and the keys dim.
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

Run the tests with `flutter test` (GitHub runs them, plus `flutter analyze`, on every push): 74 tests, covering QR and address parsing, the knob's "only the newest value" sender, the deck's grid maths, every screen at six phone and tablet sizes in both orientations (keys must reach the screen edges and stay near square), and the connection layer against a real local WebSocket server (pairing, wrong code, reply matching, reconnect, restore, the key kept across a PC restart, a forgotten phone, a lock, a phone saved by 0.2.0, a PC from before keys, a PC found at a new address, an answer from another PC ignored).

## The phone app

Flutter, Android.

```
mobile/lib/
├── main.dart               # App shell, immersive mode, pair ↔ deck switch, reconnect pill
├── link.dart               # WebSocket link: pairing, request ids, reconnect, saved PC
├── pacing.dart             # Poller (pauses in background) + LatestSender (knob/slider)
├── theme.dart              # Deck (violet) and Spotify (black & green) tokens
├── spotify.dart            # Spotify models + the drawn Spotify mark
├── screens/
│   ├── deck_screen.dart    # Edge-to-edge key grid, near-square keys, live key art
│   ├── media_screen.dart   # Media keys + knob
│   ├── spotify_screen.dart # Player, queue, devices
│   ├── pair_screen.dart    # Code entry
│   └── scan_screen.dart    # QR scanner
└── widgets/
    ├── side_rail.dart      # Left rail: logo or back, page name, PC status
    ├── deck_key.dart       # A key: tile or art face, status light, press
    └── volume_knob.dart    # Rotary knob with LED ring
```

## The desktop app

Python and CustomTkinter, Windows.

```
desktop/
├── main.py               # Entry point: builds the parts, wires them, opens the window
├── requirements.txt
├── dacx/
│   ├── app_window.py     # CustomTkinter UI
│   ├── tray.py           # The tray icon and its menu: Open, Pair a phone, Start with Windows, Quit
│   ├── autostart.py      # Start with Windows: this user's Run key, started with --tray
│   ├── ws_server.py      # asyncio WebSocket server (LAN)
│   ├── pairing.py        # The code, each phone's key hash, the lock after wrong codes
│   ├── router.py         # One message from the phone, one call on the PC
│   ├── actions.py        # Volume · Brightness · App launcher · Media keys
│   ├── media_ctrl.py     # Windows media session: play, pause, now playing
│   └── spotify_ctrl.py   # Spotify OAuth + playback, queue, devices
└── tests/                # The real server and wiring, with a fake PC underneath
```

Run the PC tests from `desktop/` with `python -m unittest discover -s tests -t . -v` (GitHub runs them on Windows on every push). They start the real server on `127.0.0.1` and talk to it the way the phone does: pairing and keys, the lock after wrong codes, a web page refused, finding the PC on the network, Start with Windows and the tray menu, replies matched to taps, the knob, Pause that never toggles, app keys, Spotify's errors. The speakers, keys, programs, media session, Spotify, the registry and the tray are swapped for fakes, and a test that reaches the real one fails, so they are safe to run while you use the PC.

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
