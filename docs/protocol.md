# The messages Dacx speaks

JSON over a WebSocket on port 9876. A client that sends an `Origin` header is refused with HTTP 403: every browser sends one, and the phone's socket does not, so a web page can't try codes.

## Pairing

The first message signs in. A new phone gives the 6-digit code on the PC's screen:

```json
{"type": "auth", "code": "372231", "name": "Dacx Mobile", "v": 2}
```

The PC answers with a key for this phone, and shows a new code, so a code pairs one phone:

```json
{"type": "auth_ok", "clientId": "…", "host": "DESKTOP-NAME", "v": 2, "key": "…"}
```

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

## Commands

After signing in, every command may carry an `"id"`, which comes back on its reply (`{"type": "result", …, "id": 7}` or `{"type": "error", "message": "…", "id": 7}`).

| `type` | `action` | Extra fields | Reply |
|---|---|---|---|
| `media` | `state` | | `volume`, `muted`, `session` (`app`, `title`, `artist`, `playing`) |
| `media` | `play` · `pause` · `play_pause` · `next` · `prev` | | `session` |
| `volume` | `set` · `up` · `down` · `mute` | `value` / `step` | `volume` or `muted` |
| `brightness` | `set` · `up` · `down` | `value` / `step` | `brightness` |
| `spotify` | `status` | | `authorized`, `spotify` (track, art, progress, shuffle, repeat, device…) |
| `spotify` | `play` · `pause` · `next` · `previous` | | `spotify` |
| `spotify` | `seek` · `volume` | `position` (ms) · `value` (0 to 100) | `spotify` |
| `spotify` | `shuffle` · `repeat` | `value`: `true/false` · `off/context/track` | `spotify` |
| `spotify` | `queue` · `devices` | | `current` + `queue` · `devices` |
| `spotify` | `transfer` | `deviceId` | `spotify` |
| `launch` | | `appId` | `launched` |

The QR code is `dacx://<ip>:<port>?code=<6 digits>`.

[Back to the front page](../README.md)
