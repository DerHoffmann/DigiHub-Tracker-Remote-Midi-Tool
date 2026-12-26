# Interface between DigiHub-Tracker-Remote-Midi-Tool and DigiHub Tracker

The desk asks, the tracker answers. All requests are `POST` with JSON on the API control port. The key is sent in the `X-Pult-Key` header, never in the address. The tracker derives the room from the key only.

Buttons are numbered 0 to 63, row by row from the top left.

## POST /pult/status (every second)

Request: `{"apc": true, "device": "APC mini mk2", "rev": "<loaded layout>", "version": "1.0.0"}`

Response: `{"rev": "<current layout>", "lamps": "<64 characters>", "name": "...", "room": "...", "room_ok": true, "running": false}`

`lamps` has one character per button: `.` off, `d` dim (available), `b` bright (active), `h` blinking (held). If `rev` differs from the loaded one, the desk fetches the layout immediately.

## POST /pult/belegung (layout)

Request: `{}`. Response: `{"rev": "...", "keys": {"0": {"fn": "start", "color": "green"}}}`

- `fn`: `start stop scene hold release`. Only the tracker knows which scene or zone is meant.
- `color`: `green red orange yellow blue cyan purple pink white`

## POST /pult/befehl (command)

Request: `{"key": 0, "rev": "...", "held": false}`. Response: `{"ok": true, "ignored": false, "running": true}`

- `held` is `true` if the button was held for 1 second. The tracker rejects stop without `held`.
- `ignored: true`: the tracker's double-press protection was triggered.
- The desk never repeats a command.

## Errors

Response: `{"error": "plain text"}`

| Status | Meaning | Desk |
|---|---|---|
| 401 | wrong key or desk blocked | purple, 1 minute pause |
| 409 | `rev` is outdated, nothing was switched | button blinks red briefly, layout is reloaded |
| 400, 404 | command not possible | button blinks red briefly |
| 503 | module or API control is off | red, keeps trying |

## pult.json

`{"ip": "192.168.1.10", "port": 8100, "schluessel": "...", "name": "Main hall"}` (`schluessel` is the key)
