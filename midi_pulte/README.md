# MIDI desks

One file per MIDI desk. The program finds new files in this folder by itself, you only need to run `build.bat` and `build_linux.sh` again.

## Devices

The "Regiepulte" (control desks) page in the tracker always shows 8x8 buttons. If a device has fewer, only the fields in the column "Fields on the page" work, counted from the top left. **Put start and stop on one of these fields**, otherwise you can't reach them from the desk.

| File | Device | Buttons used | Fields on the page | Lights |
|---|---|---|---|---|
| `apc_mini_mk2.py` | Akai APC mini mk2 | 8x8 grid, right column, bottom row | all, plus the border buttons | colours, dim and bright; border buttons on and off only |
| `launchpad_x.py` | Novation Launchpad X | 8x8 grid | all | colours, dim and bright |
| `ableton_push.py` | Ableton Push, first generation only | 8x8 pads | all | colours, dim and bright |
| `apc40_mk2.py` | Akai APC40 mkII | 8x5 clip grid | rows 1 to 5 | colours, dim and bright |
| `apc_key25_mk2.py` | Akai APC Key 25 mk2 | 8x5 grid | rows 1 to 5 | colours, dim and bright |
| `apc40.py` | Akai APC40 | 8x5 clip grid | rows 1 to 5 | green, red, yellow, on and off only |
| `launch_control_xl3.py` | Novation Launch Control XL 3 | two rows below the faders | rows 1 and 2 | colours, dim and bright |
| `launch_control_xl.py` | Novation Launch Control XL | two rows below the faders | rows 1 and 2 | red, yellow, green, dim and bright |
| `launch_control.py` | Novation Launch Control | 8 pads | row 1 | red, yellow, green, dim and bright |
| `nanokontrol2.py` | Korg nanoKONTROL2 | S, M, R, transport | rows 1 to 3, row 4 fields 1 to 5 | single colour, on and off only |
| `x_touch_compact.py` | Behringer X-Touch Compact | three rows at the top, one at the bottom, transport | rows 1 to 4, row 5 fields 1 to 6 | single colour, on and off only |
| `x_touch_mini.py` | Behringer X-Touch Mini | two button rows | rows 1 and 2 | single colour, on and off only |
| `traktor_x1.py` | NI Traktor Kontrol X1 (first version) | FX to PLAY/SYNC | rows 1 to 5, fields 1 to 4 each | single colour, on and off only |
| `midi_fighter_twister.py` | DJ TechTools Midi Fighter Twister | 16 push encoders | rows 1 to 4, fields 1 to 4 each | colours, dim and bright |
| `faderfox_uc4.py` | Faderfox UC4 | 8 green buttons | row 1 | single colour, on and off only |
| `faderfox_ec4.py` | Faderfox EC4 | 16 push encoders | rows 1 to 4, fields 1 to 4 each | none, only a star in the display |

**Lights that are on and off only:** available buttons stay off, only active ones light up. With single-colour lights, "no connection" and "key rejected" look the same, the program window shows which one it is.

Knobs and faders are not used. Exceptions: the faders of the APC mini mk2 and the 9 endless knobs of the first Ableton Push can control vMix volumes through the tracker. The **Faderfox PC4** only has knobs and no buttons, so there is no profile for it.

## Device settings

All profiles assume factory settings. Also required:

- **Korg nanoKONTROL2:** in the KORG KONTROL Editor set `Control Mode` to `CC`, `LED Mode` to `External` and the channel to 1, then write it to the device.
- **Traktor Kontrol X1:** Windows only. The Native Instruments Controller Editor must be running, switch the device to MIDI mode with SHIFT + HOTCUE.
- **Ableton Push:** connect its own power supply. Ableton Live is not needed, the program switches the device to User Mode. Push 2 and 3 are different devices and not supported yet.
- **Faderfox EC4 and UC4:** select setup 1 and group 1.
- **Midi Fighter Twister:** bank 1, newer firmware for dim and bright lights.

## What has been tested

Only the APC mini mk2 has been tested on the real device: buttons, colours, dim and bright, blinking, and holding stop for 1 second. The tracker was simulated. On the first Ableton Push, the switch to User Mode and presses in all rows as well as the numbers of its 9 knobs and the text display were checked on the real device, not yet a complete session with the tracker. Very light presses are ignored, because the pads also react when only brushed. All other profiles were written from documentation and only tested in simulation. The following details are not in the manufacturers' documentation and come from other sources:

- Ableton Push: all commands
- Launch Control and Launch Control XL: note numbers of the buttons
- nanoKONTROL2: numbers of the buttons
- Midi Fighter Twister: brightness values
- X-Touch Mini and Compact: global channel 1 as factory setting
- Names of the MIDI ports

## Adding a desk

Copy and adapt a similar file. Files starting with `_` are not desks.

- `NAME`: display name
- `TASTEN` (buttons): `{(status, number): field}`. Status is `0x90` to `0x9F` for notes, `0xB0` to `0xBF` for control change, including the channel. Fields are 0 to 63, row by row from the top left, then 64 to 71 for a right border column and 72 to 79 for a bottom border row.
- `passt(port)` (matches): does this MIDI port belong to the device?
- `taste(nachricht)` (button): → `(field, pressed)` or `None`
- `lampe(n, farbe, art)` (light): → list of MIDI messages, empty for fields the device doesn't have. `art` is `aus` (off), `schwach` (dim), `hell` (bright) or `blinkt` (blinking). Colours: `green red orange yellow blue cyan purple pink white`
- `DIMMBAR` (optional, dimmable): fields whose light is reduced after a long time without activity. They also know the `art` `mittel` and `gedimmt` (very dim) for the waiting animation
- `HELLIGKEIT` (optional, brightness): `"fine"` or `"steps"`. `lampe` then takes the brightness in percent as fourth argument
- `FADER` (optional): `{(status, number): fader}`, 0 to 8 from the left
- `REGLER` (optional): `{(status, number): knob}`, 0 to 8, for endless knobs that send 1, 2, ... to the right and 127, 126, ... to the left
- `SCHIRM = 4` and `schirm(zeile, text)` (optional): text display with 4 lines of 68 characters → one MIDI message
- `START`, `ENDE` (optional): messages sent when connecting and disconnecting
- `SELBST_BLINKEN = True` (optional): the device can't blink, the program does it instead.

Then add the device to `GERAETE` in `tests/test_pult.py`.
