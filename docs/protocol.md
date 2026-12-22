# The messages Dacx speaks

JSON over a WebSocket on port 9876, and over UDP on the same port number to find the PC. A client that sends an `Origin` header is refused with HTTP 403: every browser sends one, and the phone's socket does not, so a web page can't try codes.

## Pairing

The first message signs in. A new phone gives the 6-digit code on the PC's screen:

```json
{"type": "auth", "code": "372231", "name": "Dacx Mobile", "v": 2}
```

The PC answers with a key for this phone, and shows a new code, so a code pairs one phone:

```json
{"type": "auth_ok", "clientId": "…", "host": "DESKTOP-NAME", "v": 2, "key": "…", "pc": "9f3c2a71d04e8b65"}
```

`pc` is the PC's id, made once and kept in `phones.json`. It is not a secret: the phone keeps it to know its own PC on the network (see "Finding the PC").

The PC keeps only the key's SHA-256 hash, in `%APPDATA%\Dacx\phones.json`. From then on the phone signs in with the key, across restarts of either side:

```json
{"type": "auth", "key": "…", "name": "Dacx Mobile", "v": 2}
```

A refusal is `{"type": "auth_fail", "reason": …}`, and the PC closes the socket:

| `reason` | When | What the phone does |
|---|---|---|
| `wrong_code` | The code doesn't match | Asks for the code again |
| `locked` | Five wrong codes in a row. `retryAfter` is the seconds left: 30, doubling at each lock in a row, at most 15 minutes. Even the right code is refused until then, and the code on screen changes | Says how long to wait |
| `unknown_phone` | A key the PC doesn't know: the phone was forgotten in its Devices card, or `phones.json` was lost | Goes back to pairing |

Dacx Mobile 0.2.0 sends no `"v"`. It pairs with the code, gets no key, and signs in with the code each time, so the code stays until the PC restarts, another phone pairs, or a lock starts. A phone that speaks `"v": 2` to a PC from before keys gets no key either, and keeps the code the same way.

## Finding the PC

The router can give the PC a new address, and then the saved one stops answering. The phone then asks the network where its PC went: one UDP datagram to the whole network (`255.255.255.255`) and to its own network's broadcast address, at the PC's port number.

```json
{"type": "find", "v": 2}
```

The PC listens on UDP at the same port number as its WebSocket, and answers the sender alone:

```json
{"type": "here", "pc": "9f3c2a71d04e8b65", "port": 9876, "host": "DESKTOP-NAME", "v": 2}
```

The phone follows only an answer whose `pc` is the id it was given at sign-in. It signs in at the address the answer came from, with its key, and keeps that address. It waits 1.5 seconds for an answer, then tries again later at its usual pace. A phone whose PC gave no id (one from before this was added) never asks. Anything but a `find` gets no answer.

Nothing in this is secret, and nothing in it proves the answer came from the PC. Someone on the same WiFi could answer in the PC's place while it is away, and the phone would send them its key. Dacx already trusts the home network that far: the key travels over it in the clear.

## The deck

The keys live on the PC, in `%APPDATA%\Dacx\deck.json`, and are edited in the PC window. The phone asks for them, draws them, and presses a key by its id alone. A path or a key combination never comes from the phone, so nothing it sends is run as one.

```json
{"type": "deck", "action": "get", "rev": "3f9a1c0b2d4e", "cols": 6, "rows": 3}
```

`cols` and `rows` are the grid the phone lays the keys out in, so the PC window can show the same one. `rev` is the deck the phone already has: if nothing changed, the reply is `{"rev": "3f9a1c0b2d4e"}` alone. Otherwise:

```json
{"rev": "8b20e7aa915c", "deck": {"id": "main", "name": "Main"}, "slots": [
  {"id": "media", "kind": "page", "page": "media", "label": "Media", "color": "orange"},
  {"id": "a41f09c2", "kind": "app", "label": "Chrome", "color": "plain", "icon": "5e0c8d1f7a2b", "missing": false},
  null,
  {"id": "mic", "kind": "pc", "action": "mute_mic", "label": "Mute mic", "color": "plain"},
  {"id": "77d0be13", "kind": "shortcut", "label": "Ctrl+Shift+M", "combo": "Ctrl+Shift+M", "color": "pink"},
  {"id": "bright", "kind": "brightness", "label": "Brightness", "color": "plain"}
]}
```

Slots are in reading order and `null` is an empty slot. `color` is a sticky-note colour (`plain`, `orange`, `yellow`, `green`, `pink`, `blue`; a PC from before 0.2.2 may still say `violet`, which the phone draws orange). `icon` is a token for caching an app's icon, which comes from `{"type": "deck", "action": "icon", "keyId": "a41f09c2"}` as `{"png": "<base64>"}`, or `null` when the program has none to read. `missing` means the app isn't where its key says. A `link` key's `icon` is its site's own icon, which the PC fetches and keeps; the address itself is never sent. A `shortcut` key may carry a `glyph` (`new_tab`, `mic`, `record`…), the picture to draw instead of the combination; a phone that doesn't know the name draws the combination.

### A deck per app

Besides the main deck, the PC can keep a deck for an app or a game. While one of its programs is in front on the PC (two reads in a row, 0.3 s apart), `deck get` answers with that deck, and any other program brings the main deck back. Dacx's own window and Windows itself (the desktop, the taskbar, Start, Alt+Tab) leave the deck as it is. Each change is sent as `deck_changed`, as after an edit, so a phone that only knows `deck get` follows the decks too. `deck` names the deck being sent (`id` is `main` for the main deck); a PC from before app decks leaves it out. A press is looked up on every deck, so a key pressed just as the deck changes still does what its face said. Live readings are for the deck being sent.

`switch` in the reply is where the phone can go from here, `{"id": "main", "name": "Main"}` on an app's deck, and `null` when there is nowhere. The phone draws it as a key in the last cell of the grid, or the last empty one when that is taken, and goes there with:

```json
{"type": "deck", "action": "show", "deck": "main"}
```

The reply is `{"shown": "main"}`. The app's deck then stays away until another program has been in front, or until its own key is pressed, and `switch` on the main deck names it meanwhile. Only those two decks can be asked for.

A live key's face is a reading from the PC. The phone asks for every reading on its deck in one message, every two seconds while the deck is on screen and has a live key or a Sound output key:

```json
{"type": "deck", "action": "live"}
```

```json
{"live": {"c3e1a907": {"text": "56", "unit": "°C", "level": 0.56},
          "5b0e22d4": {"text": "9:41", "unit": "PM"},
          "out": {"text": "Headphones"}}}
```

`level` (0 to 1) is the bar along the key, left out where a bar means nothing. `null` is a reading the PC can't take (a GPU reading on a PC without an NVIDIA card). A Sound output key's reading is where the sound is going, which the phone shows as its label. A reading is kept 1.5 seconds, so two phones asking at once read the PC once; the deck's `rev` does not change when a reading does. A PC from before live keys answers `Unknown deck action: live`, and the phone stops asking.

After an edit in the PC window, the PC tells every phone at once, and the phone asks for the deck:

```json
{"type": "deck_changed"}
```

A press is `{"type": "press", "keyId": "a41f09c2"}`. A second tap within 350 ms is sent as a second press with `"twice": true`, which closes an app (below) and means nothing to any other key. What comes back depends on the kind:

| `kind` | What the PC does | Reply |
|---|---|---|
| `app` | Brings the program's window forward (restoring it if minimised), or opens it. With `twice`, asks each of the program's windows to close, as its own X does, so it may stop to ask about unsaved work; nothing is ended by force. Within 2.5 s of being opened it is left open | `focused` or `opened`: the key's id. `closed`: how many windows were asked |
| `link` | Opens the key's page, in the browser whose deck the key is on, or else the default one. http and https only | `opened` |
| `pc` | `mute_mic` toggles the default microphone; `screenshot` presses Win+Print Screen; `lock` locks; `screen_off` turns the screens off; `sound_out` moves the sound to the next output in its list | `micMuted`, `output`, or `done` |
| `shortcut` | Holds the recorded keys down in order and lets them go in reverse. A ready-made key names its program too, which is brought forward first; if it isn't open, nothing is pressed | `sent` |
| `brightness` | Nothing: the phone turns it with the `brightness` command | `brightness` |
| `live` | Nothing: `reading` is `gpu_temp`, `gpu_load`, `cpu`, `ram` or `clock` | `live`: its reading |
| `page` | Nothing: Media, Spotify and Trackpad are pages on the phone. The press only shows in the PC window | `page` |
| `steps` | Runs up to 8 steps in order, each an `app`, `pc` or `shortcut` step or a wait of 100 to 5000 ms (6 s of waits in all). The phone is sent only `count`, never the steps. A step that fails stops the rest, and the error says which (`Step 2 of 4: …`); a second press while it runs is refused | `ran`: the key's id, `steps`: how many ran |

## Commands

After signing in, every command may carry an `"id"`, which comes back on its reply (`{"type": "result", …, "id": 7}` or `{"type": "error", "message": "…", "id": 7}`). Anything that is not a JSON object is answered `{"type": "error", "message": "bad_json"}`.

Match replies by that id, not by their order. Each kind of command waits in a queue of its own, one queue for each phone: `press` and `launch`, `deck`, `volume`, `brightness`, `media`, `spotify`, `pointer`. Within a queue commands run in the order they came; between queues nothing waits, so a slow Spotify never holds up a key. A press on a Steps key waits in no queue, which is how a second press while it runs is refused at once.

| `type` | `action` | Extra fields | Reply |
|---|---|---|---|
| `media` | `state` | | `volume`, `muted`, `session` (`app`, `title`, `artist`, `playing`) |
| `media` | `play` · `pause` · `play_pause` · `next` · `prev` | | `session` |
| `volume` | `set` · `up` · `down` · `mute` | `value` / `step` | `volume` or `muted` |
| `brightness` | `get` · `set` · `up` · `down` | `value` / `step` | `brightness` |
| `spotify` | `status` | | `authorized`, `spotify` (track, art, progress, shuffle, repeat, device…) |
| `spotify` | `play` · `pause` · `next` · `previous` | | `spotify` |
| `spotify` | `seek` · `volume` | `position` (ms) · `value` (0 to 100) | `spotify` |
| `spotify` | `shuffle` · `repeat` | `value`: `true/false` · `off/context/track` | `spotify` |
| `spotify` | `queue` · `devices` | | `current` + `queue` · `devices` |
| `spotify` | `transfer` | `deviceId` | `spotify` |
| `deck` | `get` · `icon` · `live` · `show` | `rev`, `cols`, `rows` · `keyId` · none · `deck` | see "The deck" |
| `pointer` | `move` · `scroll` | `dx`, `dy` (`scroll` in wheel units, 120 a notch) | nothing more |
| `pointer` | `click` · `down` · `up` | `button`: `left`, `right` or `middle` | nothing more |
| `press` | | `keyId`, `twice` | see "The deck" |
| `launch` | | `appId` | `launched` (Dacx Mobile 0.2.0; an app key by its id) |

A mouse button still held when its phone drops off is let go.

The QR code is `dacx://<ip>:<port>?code=<6 digits>`.

[Back to the front page](../README.md)
