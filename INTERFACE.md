# Interface between DigiHub-Tracker-Remote-Midi-Tool and DigiHub Tracker

The desk asks, the tracker answers. All requests are `POST` with JSON on the API control port. The key is sent in the `X-Pult-Key` header, never in the address. The tracker derives the room from the key only.

Buttons 0 to 63 are the 8x8 grid, row by row from the top left. Buttons 64 to 71 are the right border column from top to bottom, 72 to 79 the bottom border row from left to right. Only the Akai APC mini mk2 has the border buttons so far.

Fields marked *(1.5.0)* are new in version 1.5.0 of the tool. If the tracker does not send them, the tool behaves as before.

## POST /pult/status (every second)

Request: `{"apc": true, "device": "APC mini mk2", "rev": "<loaded layout>", "version": "1.0.0"}`

Response: `{"rev": "<current layout>", "lamps": "<64 characters>", "name": "...", "room": "...", "room_ok": true, "running": false}`

The request also contains *(1.5.0)*:

- `model`: name of the device profile, for example `"Akai APC mini mk2"`, empty without a device. `device` is the name of the MIDI port.
- `faders` *(1.7.0)*: `true`, this version can send faders
- `fields`: 80 characters, `1` if the device has this button, otherwise `0`. Only sent while a device is open.
- `knobs` *(1.13)*: `true`, this version can send the steps of endless knobs
- `display` *(1.13)*: `true` if the open device has a text display. Only then the tracker sends `screen`.
- `lang` *(1.13)*: `"de"` or `"en"`, language of the button names in `screen`
- `sys` *(1.11)*: information about the computer for the diagnosis in the tracker, read every 10 seconds. Every entry is optional and missing if it is unknown. It never contains computer names, user names, keys or serial numbers.
  - `os`: `windows mac linux raspberry`, `name`: for example `"Windows 11 Pro"` or `"Raspberry Pi 3B+ (Debian 13)"`, `board`: for example `"Raspberry Pi 3 Model B Rev 1.2"`
  - `temp`: °C, Raspberry Pi only. `uptime`: seconds since the computer started
  - `volt_low`, `volt_was`: undervoltage now, or since the start, Raspberry Pi only
  - `slow`: the processor is being slowed down right now, `disk_mb`: free space on the SD card, `ram_mb`: free memory, `wifi_dbm`: signal, only if the Raspberry Pi is connected by Wi-Fi. Raspberry Pi only *(1.11.1)*
  - `warn`: list of current problems, empty if all is well, Raspberry Pi only *(1.11.1)*: `volt` undervoltage, `slow` processor slowed down, `hot` 80 °C or more, `readonly` SD card can only be read, probably defective, `disk` less than 200 MB free, `memory` less than 60 MB free, `wifi` signal below -75 dBm
  - `usb_ma`: highest current of the MIDI device by its own USB description, Linux only
  - `error`: current problem with the MIDI device, at most 200 characters

The response may also contain *(1.5.0)*:

- `bright` *(1.12.0)*: brightness of the desk in percent, 10 to 100, missing = 100
- `dim_min`, `off_min`: minutes without activity until the lights are dimmed or switched off, 0 or missing = never
- `live`: `true` = somebody is watching in the tracker, send MIDI values to `/pult/live`
- `faders` *(1.7.0)*: list of assigned faders, for example `[0, 3]`. Empty or missing = the tool sends no faders.
- `knobs` *(1.13)*: `true` = the tracker knows `/pult/regler`. Otherwise the tool sends no steps. Knobs are listed in `faders`.
- `screen` *(1.13)*: content of the text display, only if the request contained `display`. Every entry is optional, the tool decides on the arrangement.
  - `lines`: 4 texts written in the tracker, one per line, empty = automatic content. A new text wakes the desk, unless only its numbers differ, such as a clock or the time left *(1.14)*. Faults, warnings and values of turned knobs take priority.
  - `scene`, `zone`: names, empty if there is none. `held`: `true` if the zone is held. `left`: seconds until the schedule ends the room, or `null`
  - `fault`, `warn`: lists of texts
  - `faders`: `{"0": {"name": "Master", "level": 65, "max": 100}}`, `level` is 0 to 100 as in vMix or `null`
  - `keys`: `{"0": "Start: running"}`, text of each assigned button
- `learn`: `true` = MIDI learn is running. The tool sends no commands and discards held and waiting button presses.

`lamps` has 64 or 80 characters, 80 only if the request contained `fields`. One character per button: `.` off, `d` dim (available), `b` bright (active), `h` blinking (held). If `rev` differs from the loaded one, the desk fetches the layout immediately.

## POST /pult/belegung (layout)

Request: `{}`. Response: `{"rev": "...", "keys": {"0": {"fn": "start", "color": "green"}}}`

- `fn`: `start stop scene hold release`. Only the tracker knows which scene or zone is meant.
- `fn`: `fault warn ending` only show something (fault, warning, room is about to end). They blink with `h`, otherwise they are `.`. Pressing them sends no command.
- `keys` may contain buttons 64 to 79 *(1.5.0)*.
- `color`: `green red orange yellow blue cyan purple pink white`

## POST /pult/befehl (command)

Request: `{"key": 0, "rev": "...", "held": false}`. Response: `{"ok": true, "ignored": false, "running": true}`

- `held` is `true` if the button was held for 1 second. The tracker rejects stop without `held`.
- `ignored: true`: the tracker's double-press protection was triggered.
- The desk never repeats a command.

## POST /pult/live *(1.5.0)*

Only while `live` or `learn` is `true` and only if something happened, at most every 100 ms.

Request: `{"events": [{"midi": [144, 56, 127], "key": 0, "down": true}, {"midi": [176, 48, 90], "fader": 0, "value": 90}, {"midi": [144, 122, 127]}]}`

- `midi`: the raw message, at most 3 bytes, no SysEx and no clock
- `key`, `down`: for buttons the profile knows, even if they are not assigned or dark
- `fader` (0 to 8 from the left), `value` (0 to 127): for faders, only the last value per request
- `fader`, `step` *(1.13)*: for endless knobs, negative to the left
- At most 50 events per request.

Response: `{"ok": true, "live": true, "learn": false}`, applied immediately. The tool ignores errors here and never repeats a request.

## POST /pult/fader *(1.7.0)*

Request: `{"rev": "...", "values": {"0": 90}, "reset": true}`. Response: `{"ok": true}`

- `values`: raw values 0 to 127 of assigned faders that were moved, `0` to `8` from the left. Only the last value per fader, at most every 100 ms. The end value of a movement is always sent.
- `reset`: only sent as `true` if movements may be missing: first request after the start, desk plugged in again, new layout, after MIDI learn, an error or a lost connection. The tracker then lets the faders pick up the current value again, so the volume doesn't jump.
- The tool never repeats a request. After 404 (vMix is off) or 409 (layout changed or MIDI learn) it asks for the status again first.
- What a fader controls, its upper limit and the pick-up are handled by the tracker only. The tool never talks to vMix.
- On a dark desk a fader works immediately and also wakes up the lights.

## POST /pult/regler *(1.13)*

Endless knobs only report steps, so they need no pick-up. Request: `{"rev": "...", "steps": {"0": 3, "8": -1}}`. Response: `{"ok": true}`

- `steps`: sum of the steps of each assigned knob since the last request, 1 step = 1 of 100, negative to the left. At most every 100 ms.
- The tracker adds the steps to the current volume in vMix and stops at the upper limit. If vMix is already louder than the limit, the knob only turns it down, without a jump.
- Never repeated, errors as with `/pult/fader`.

## Dimming *(1.5.0)*

The tool measures the inactivity itself. Activity is any button press or fader movement, a change of `lamps`, `running` or `rev`, and a new connection.

- After `dim_min` the lights drop to a quarter of the set brightness; active buttons stay brighter than available ones *(1.12.0)*. Lights that can't be dimmed stay as they are.
- After `off_min` they are off. The first button press then only wakes the desk up and triggers nothing, not even holding stop.
- `fault`, `warn` and `ending` keep blinking brightly.
- Without a connection or with a rejected key, a slow ring spreads from the middle. After 5 minutes only the middle lights up now and then.

## Errors

Response: `{"error": "plain text"}`

| Status | Meaning | Desk |
|---|---|---|
| 401 | wrong key or desk blocked | slow purple ring, 1 minute pause |
| 409 | `rev` is outdated or MIDI learn is running, nothing was switched | button blinks red briefly, layout is reloaded |
| 400, 404 | command not possible | button blinks red briefly |
| 503 | module or API control is off | slow blue ring, keeps trying |

## pult.json

`{"ip": "192.168.1.10", "port": 8100, "schluessel": "...", "name": "Main hall"}` (`schluessel` is the key)
