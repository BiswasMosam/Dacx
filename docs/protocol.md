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
