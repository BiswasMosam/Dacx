<p align="center">
  <img src="brand/banner.svg" alt="A deck of dark keys. The lit ones spell DACX." width="100%">
</p>

<p align="center">
  <b>Dacx</b> turns your phone into a wireless Stream Deck for your PC.<br>
  Media keys, a volume knob and a full Spotify remote, over your own WiFi.<br>
  No hardware. No cloud. No account.
</p>

<p align="center">
  <a href="https://github.com/BiswasMosam/Dacx/actions/workflows/tests.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/BiswasMosam/Dacx/tests.yml?branch=main&label=tests&style=flat-square&labelColor=0d0d11"></a>
  <a href="#run-it"><img alt="Android and Windows" src="https://img.shields.io/badge/Android-%2B%20Windows-ff5227?style=flat-square&labelColor=0d0d11"></a>
  <a href="#privacy"><img alt="Stays on your WiFi" src="https://img.shields.io/badge/stays%20on-your%20WiFi-ff5227?style=flat-square&labelColor=0d0d11"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-7a7a86?style=flat-square&labelColor=0d0d11"></a>
</p>

<br>

## The deck

<p align="center">
  <img src="docs/screens/deck_landscape.jpg" width="100%" alt="The deck on a phone held sideways: 21 slots in a 7 by 3 grid, edge to edge. The Media key is orange with its light on, Spotify is green, and four recorded shortcuts are yellow, pink, blue and green notes.">
</p>

The whole screen is keys, edge to edge. Turn the phone and the grid rearranges itself. If the PC drops out of reach, the keys dim and a note says so; hold an empty key to see or unpair your PC.

Keys show what is happening on the PC: Media lights up while something plays, and Spotify wears the current album art.

You fill the deck on the PC. Click a slot in the Dacx window and choose what it does: open an app or a game, picked by its icon from everything in your Start menu (or brought to the front if it is open already), mute the mic, take a screenshot, lock the PC, turn the screen off, press any key combination you record, turn the brightness, move the sound to the next speaker or headset, or show a live reading: GPU temperature and load, CPU, memory or the clock, read every two seconds. A Steps key runs several of these in order with waits between, up to eight in all. Tap an app's key twice and that app closes. Drag a key to move it. The phone changes the moment you do.

<p align="center">
  <img src="docs/screens/pc_window.jpg" width="100%" alt="The Dacx window on the PC: the same deck laid out 7 by 3, the Copy key picked in an orange selection box, and a side panel to set what it does, its keys, label and colour.">
</p>

## A deck for each app

Give an app or a game its own deck, and the phone switches to it whenever that program is in front. A Main key takes you back to your main deck, and the way in again waits in the same place.

For common apps the deck starts filled. Chrome gets new tab, close tab, reopen tab, back, forward and reload; OBS gets scenes, record and mute. Ready so far: Chrome, Edge, Brave, Firefox, Opera, Vivaldi, Discord, Spotify, OBS, VS Code, VLC, Zoom, Teams, Slack, File Explorer, Terminal, PowerPoint and Photoshop. Change any key as you like. OBS has no shortcuts of its own, so its keys need setting once in OBS, under Settings, Hotkeys.

A Link key opens a page you saved, and wears that site's icon.

## The trackpad

The Trackpad key turns the phone into one. One finger moves the pointer and a tap clicks. Two fingers scroll, or tap for a right click; three tap for a middle click. Hold, then move, to drag. Left and right buttons run along the bottom.

## The knob

<p align="center">
  <img src="docs/screens/knob_states.jpg" width="100%" alt="The volume knob three times: a plain circle at rest, then held with its ring showing 91, then turned down to 71.">
</p>

At rest it is one plain circle. Hold it and it grows, and the ring and the number appear. Turn it and you feel a tick at every step. Let go and it is plain again. A quick tap mutes.

## Any player

<p align="center">
  <img src="docs/screens/media_landscape.jpg" width="100%" alt="The Media page: Pause, Play, Previous and Next as four tall keys, with the song title and the volume knob beside them.">
</p>

Pause, Play, Previous and Next drive whatever the PC is playing: Spotify, a browser, VLC. Play and Pause are two separate keys, so you always know what a tap will do.

## Spotify, in black and green

<p align="center">
  <img src="docs/screens/spotify_landscape.jpg" width="100%" alt="The Spotify page: album art on the left, and the song, timeline, controls and volume on the right.">
</p>

<p align="center">
  <img src="docs/screens/deck_portrait.jpg" width="32%" alt="The deck with the phone upright">
  <img src="docs/screens/spotify_portrait.jpg" width="32%" alt="The Spotify page with the phone upright">
  <img src="docs/screens/queue_portrait.jpg" width="32%" alt="The Spotify queue with the phone upright">
</p>

Scrub the timeline, see the queue, set shuffle and repeat, or move the music to another speaker. It needs Spotify Premium and a [short setup](docs/spotify.md).

## Run it

Both devices go on the same network. Get the two files from the [download page](https://www.mosambiswas.com/Dacx/) or the [latest release](https://github.com/BiswasMosam/Dacx/releases/latest):

1. **Dacx.exe** for Windows. Nothing to install: run it. Windows has not seen it before, so it says *Windows protected your PC*: press **More info**, then **Run anyway**. When the firewall asks, press **Allow**, or the phone cannot reach the PC.
2. **Dacx.apk** for Android. Open it on the phone and allow the install.

Open Dacx on the phone and scan the QR code in the Dacx window, or type the address and code under it. If the WiFi blinks, the phone reconnects by itself.

**From source**

You need Python 3.12 on Windows, and [Flutter](https://flutter.dev) for the app.

```bash
git clone https://github.com/BiswasMosam/Dacx
cd Dacx/desktop
pip install -r requirements.txt
python main.py
```

```bash
cd Dacx/mobile
flutter build apk --release --split-per-abi
```

## Good to know

- Pair once. The phone keeps its own key, so a restart on either side needs no new scan. To remove a phone, press Forget next to it on the PC.
- Closing the window keeps Dacx in the tray, where your phone can still reach it. Quit and Start with Windows are in the tray icon's menu. Starting Dacx again while it runs brings its window back instead of a second copy.
- The Spotify queue can be read but not changed.
- Android and Windows only, for now.

## Privacy

Your taps go from your phone to your PC and nowhere else. Two things reach outside, and only if you use them: Spotify, once you link it, and a Link key, whose icon your PC asks that site for. No accounts, no tracking. Use it on a WiFi you trust.

## Look inside

[How it is built and tested](docs/development.md) · [The messages it speaks](docs/protocol.md) · [Linking Spotify](docs/spotify.md)

<br>

<p align="center">
  Made by <a href="https://mosambiswas.com">Mosam Biswas</a> · <a href="LICENSE">MIT</a>
</p>
