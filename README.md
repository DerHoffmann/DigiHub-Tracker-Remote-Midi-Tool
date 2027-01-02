# DigiHub-Tracker-Remote-Midi-Tool

[![Build](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/actions/workflows/build.yml)
[![Latest release](https://img.shields.io/github/v/release/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool?label=release)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/releases/latest)
[![Release date](https://img.shields.io/github/release-date/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool?label=released)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/total?label=downloads)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/releases)
[![Last commit](https://img.shields.io/github/last-commit/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/main?label=last%20commit)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/commits/main)
[![Open issues](https://img.shields.io/github/issues/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool?label=issues)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/issues)
[![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Raspberry%20Pi%20%7C%20Linux-blue)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/releases/latest)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![MIDI desks](https://img.shields.io/badge/MIDI%20desks-16-8A2BE2)](midi_pulte/README.md)

| Branch | Build | Last commit | What it is |
|---|---|---|---|
| [`main`](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/tree/main) | [![Build main](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/actions/workflows/build.yml?query=branch%3Amain) | [![Last commit main](https://img.shields.io/github/last-commit/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/main?label=)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/commits/main) | Released version for Windows, macOS, Linux and Raspberry Pi |
| [`pi-image`](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/tree/pi-image) | [![Build pi-image](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/actions/workflows/build.yml/badge.svg?branch=pi-image)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/actions/workflows/build.yml?query=branch%3Api-image) | [![Last commit pi-image](https://img.shields.io/github/last-commit/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/pi-image?label=)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/commits/pi-image) | Ready-made SD card for the Raspberry Pi with hotspot, setup page and OLED display, already part of `main` |
| [`mac-version`](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/tree/mac-version) | [![Build mac-version](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/actions/workflows/build.yml/badge.svg?branch=mac-version)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/actions/workflows/build.yml?query=branch%3Amac-version) | [![Last commit mac-version](https://img.shields.io/github/last-commit/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/mac-version?label=)](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/commits/mac-version) | First macOS version, already part of `main` |

Standalone software that connects a MIDI desk in a room to the DigiHub Tracker. What the buttons do is set centrally in the tracker. The Akai APC mini mk2 is the best fit, 15 more devices are listed in [midi_pulte/README.md](midi_pulte/README.md). On the Raspberry Pi and Linux, an [Elgato Stream Deck](#elgato-stream-deck) works too.

**Requirement:** the tracker needs the `/pult/...` endpoints described in [INTERFACE.md](INTERFACE.md). Without them the program reports "No connection".

## Download

Everything is on the page of the **[latest release](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/releases/latest)**, under **Assets**.

| Device | File | Installation |
|---|---|---|
| **Raspberry Pi, ready-made SD card** (easiest) | `..._raspberry-pi_master.img.xz` | [Write it to an SD card, set it up with your phone](#raspberry-pi-image) |
| Windows | `..._Setup_<version>.exe` | [Run the setup](#windows) |
| Mac with Apple silicon | `..._mac_arm64.dmg` | [Drag it to Applications](#mac) |
| Raspberry Pi or Linux that is already set up | no download needed | [Two commands in the terminal](#raspberry-pi-and-linux) |

## Windows

Run `DigiHub-Tracker-Remote-Midi-Tool_Setup_<version>.exe` (no administrator rights needed) or start `DigiHub-Tracker-Remote-Midi-Tool.exe` directly. The window is in German on a German Windows and in English everywhere else.

1. Create a desk in the tracker. It shows the key for this desk.
2. Download `pult.json` there and press **Import access data** in the window. The program connects right away and offers to delete the file, because it contains the key in plain text. Or enter the IP address, API port and key by hand and press **Connect**.
3. If needed, select the MIDI desk and turn on **Start with Windows**.

**If something hangs:**

- **Reload layout** fetches the layout again and sets all lights again. You don't need it after a change in the tracker, changes arrive on their own within about a second.
- **Reset USB** restarts the MIDI desk, like unplugging it and plugging it in again. Windows asks for administrator rights.

**Room on a screen** *(1.15)*: shows the tracker's tablet page of the room in full screen, with live picture and status, for example on a monitor in the room. Open **Room on a screen** in the window, enter the **PIN of the room operator** (set for the room in the tracker) and press **Show room**.

- The screen signs in by itself, also after a restart of the tracker or the PC, and always shows the room of the selected profile. The web interface of the tracker has to be turned on.
- It is for viewing only. For touch screens, turn on **Allow operating**.
- With several monitors it uses the second one unless you choose another. Esc closes the view.
- The PIN for technicians is not accepted, because everybody at the screen would then have full access. A rejected PIN is never tried again by itself, because the tracker locks sign-in for everyone after three wrong ones. The PIN is stored encrypted, one for each profile.

**Updates:** the program asks GitHub for the latest release after starting and then every 6 hours. If there is a new version, Windows shows a notification and the window offers a button to update. Nothing is installed without pressing it, because the desk is disconnected for a few seconds. The download is verified with the checksum from GitHub. Versions before 1.6.0 have to be updated once with the setup. On Linux, update with `sudo digihub-midi`.

The program runs only once. Starting it a second time shows the existing window and says that it is already running.

Closing the window keeps the program running next to the clock. A Windows notification says so the first time after each start. To quit, press **Quit program** in the window or right-click the icon. Settings and log are in `%LOCALAPPDATA%\DigiHubPult` (the program was called "DigiHub Pult" up to version 1.1.0). The key is stored encrypted.

## Mac

For Macs with Apple silicon (M1 and newer). Open `DigiHub-Tracker-Remote-Midi-Tool_<version>_mac_arm64.dmg` and drag the program to **Applications**. The window and the setup are the same as on Windows.

- **First start:** macOS blocks the program at first, because it is not signed with a paid Apple developer account. Open **System Settings > Privacy & Security**, scroll down and choose **Open Anyway**. This can be necessary again after an update.
- **Local network:** macOS asks whether the program may find devices in your local network. Please allow it, otherwise it can't reach the tracker. You can change this later under **Privacy & Security > Local Network**.
- **Minimize** the window to the Dock and the desk keeps running. **Closing** the window or pressing **Quit program** quits the program. With **Start at login** it starts minimized.
- **Updates:** the window tells you about a new version and opens the download page. Quit the program and replace it in **Applications**. macOS may then ask once for your password, because the key is stored in the keychain.
- There is no **Reset USB** button, unplug the desk and plug it in again instead.

Settings and log are in `~/Library/Application Support/DigiHub-Tracker-Remote-Midi-Tool`.

## Raspberry Pi image

A ready-made SD card for the Raspberry Pi 3, 4, 5 and Zero 2 W, set up with a phone and without a terminal. On a real Raspberry Pi 3B+ it starts and the page can be reached in the network. The OLED display and scanning the code are not confirmed there yet.

**You need:** a Raspberry Pi with its power supply, an SD card with at least 8 GB and a phone. **Everything on the SD card is erased.**

1. Download `DigiHub-Tracker-Remote-Midi-Tool_<version>_raspberry-pi_master.img.xz` from the [latest release](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/releases/latest) (about 850 MB, no need to unpack it).
2. Write it to the SD card with one of these programs. Copying the file onto the card is not enough.
   - [balenaEtcher](https://etcher.balena.io/): **Flash from file**, choose the SD card, **Flash!**
   - [Raspberry Pi Imager](https://www.raspberrypi.com/software/): choose **Use custom** as the operating system, then the SD card. Skip its additional settings, they are not needed.
3. Put the card into the Raspberry Pi, plug in the MIDI desk and then the power. After a minute or two it opens the hotspot `DigiHub-Midi-....`, password `digihub-setup`.
4. Join it with your phone. The setup page opens by itself, otherwise open `http://10.42.0.1`.
5. Choose a password, scan the code in the tracker under Remote MIDI (needs a tracker version that shows it) or import its `pult.json`, then choose your Wi-Fi. The hotspot turns off.

Afterwards the page is at `http://digihub-midi.local` in the same network. With a **LAN cable** the device gets its address by DHCP and the page works there, too. `https://` also works: the device creates its own certificate, so the browser shows a warning once that you have to confirm.

- **QR code** *(1.16)*: a monitor on the HDMI output shows the address and a QR code before the login, the terminal shows them after the login. While the hotspot runs with the start password, the code joins your phone to it, otherwise it opens the page. Again at any time: `sudo digihub-midi --qr`. Your own password is never shown.
- **Port 80 or 443 already in use** *(1.16)*: the page then takes the next free port from 8080 (https: 8443) and shows it on the monitor, in the terminal and on the small display. `sudo digihub-midi --web-port` checks the ports, suggests a free one and saves your choice. The ports are in `/etc/digihub-midi.conf` (`WEB_PORT`, `HTTPS_PORT`); after editing the file run `sudo systemctl restart digihub-box`.
- **Import firmware** *(1.17.1)*: updates the program and the page without internet. On the page under **Firmware**, press **Import firmware** and choose the file `..._raspberry-pi_update.bin` from the release (about 16 MB). The device checks the file first, all settings are kept. The large `..._master.img.xz` is only for writing a new SD card.
- **Debug mode** *(1.17.1)*: on the page under **Troubleshooting** (Windows and Mac: button in the window, Linux: `sudo digihub-midi --debug on`). It writes a detailed log. **Download debug report** saves everything needed to find a fault in one text file, without keys, PINs and passwords (Linux: `sudo digihub-midi --report > report.txt`). On the Raspberry Pi, the monitor then also shows CPU, memory, graphics, network and the live picture (pictures per second, data rate, gaps) with one line that says what is slowing it down *(1.17.2)*.
- **Hotspot again:** if there is no network for a minute, the hotspot comes back with your own password.
- **Password forgotten:** with a keyboard and screen, or over SSH if you turned it on, run `sudo digihub-midi --reset-password` and choose a new one. It applies to the page and the hotspot, all settings are kept *(1.11.2)*.
- **Without a terminal:** unplug the power and plug it in again three times in a row, waiting about 20 seconds each time. The hotspot then opens with the start password `digihub-setup` and lets you choose a new password. Your settings are kept.
- **Small display (optional):** an I²C OLED with 128×64 pixels, SSD1306 (0.96″) or SH1106 (1.3″), is found automatically and shows the connection, room, desk and IP address, or the hotspot and its start password. Wiring: VCC to pin 1 (3.3 V), SDA to pin 3, SCL to pin 5, GND to pin 6, with the power off. It dims after 3 minutes with a good connection and gets bright again when something changes. If the picture is shifted, choose the type on the page.
- **Monitor on the HDMI output** *(1.15)*: under **Room on the HDMI output** on the page, enter the PIN of the room operator and press **Show room**. The room then appears in full screen, also after every start, without mouse or keyboard. For touch screens there is **Allow operating**. You can also choose the picture and the size of the view, 50 to 200 % *(1.17.1)*. The output always runs at 1080p with 50 Hz, even on 2K and 4K monitors (60 Hz if the monitor cannot do 50) *(1.17.2)*. **Quality of the live picture** *(1.17.2)*: automatic (480p when the network is slow, up to 1080p when it is stable) or fixed. This needs a tracker that offers several sizes, otherwise its own size is used. Devices set up with an older image load the missing part from the internet when you turn it on for the first time. Until the room is shown, the bottom left corner shows the IPv4 address of the device, and the screen says so if the tracker does not know the key or has blocked the desk. Tried on a real Raspberry Pi 3. A Pi 4 or 5 is recommended, a Zero 2 W is probably too slow. The login stays on screen 1 (Ctrl+Alt+F1).
- The hotspot only leads to this page, not into your LAN. The page is not encrypted (HTTP), so use it in your own network only.
- With a keyboard and screen you can log in as `digihub`, password `digihub-setup`. As soon as you choose your own password on the page, it also applies here, and SSH is turned on: `ssh digihub@digihub-midi.local` *(1.17.1)*. SSH never accepts the start password and can be turned off on the page under **Troubleshooting**. On a device that was only updated, SSH stays off until you turn it on there. Updates of this program are on the page, the operating system does not update itself.

## Raspberry Pi and Linux

Runs as a service without a window. Everything is done in the terminal, also over SSH. Two commands:

```
curl -fsSLO https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/releases/latest/download/install.sh
sudo sh install.sh
```

The script downloads the right package for your device, checks it and installs it. Then it asks step by step for IP address, port, key and MIDI desk, and tests the connection to the tracker. Finally it turns on the service, which starts by itself after every boot.

| Command | What it does |
|---|---|
| `sudo digihub-midi` | menu: change settings, status, autostart, update |
| `sudo digihub-midi --update` | install the latest version, settings are kept |
| `sudo digihub-midi --remove` | remove service and program |
| `sudo systemctl restart digihub-pult` | reconnect |
| `journalctl -u digihub-pult -f` | log |

**Without questions**, for example for several devices: `sudo sh install.sh pult.json`. `pult.json` is the file with IP, port and key that the tracker offers for download. Delete it afterwards, it contains the key in plain text.

**Without internet on the device:** download a package on another PC, copy it over, unpack it and run `sudo sh install.sh` inside.

- Raspberry Pi with a 64-bit system: `..._linux_aarch64.tar.gz`
- Linux PC: `..._linux_x86_64.tar.gz`
- anything else, for example a 32-bit system: `..._linux_source.tar.gz` (Python files instead of a ready-made program)

On Linux the key is stored unencrypted in a file that only the service can read.

## Elgato Stream Deck

*(1.17)* On the **Raspberry Pi and Linux**, a Stream Deck can be used instead of a MIDI desk, without the Elgato software. The keys show the texts and colours from the tracker, the meaning is the same as in the table below. Without a connection, the waiting ring runs across the keys. Each key also shows a symbol for its function *(1.17.1)*: outline = available, filled = active, closed lock = zone held. The symbols are from [Elgato Icons](https://github.com/elgatosf/icons) (MIT license).

**Not yet tried on a real Stream Deck.** The Mini and the 15-key model were tested with a virtual USB device, the 32-key model not at all. Please [report](https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/issues) how it works on yours.

1. Create a normal desk in the tracker under **Remote MIDI** and set up the device as usual.
2. Plug in only the Stream Deck. If a MIDI desk is connected too, the MIDI desk is used unless you select the Stream Deck.
3. Assign the keys in the tracker. Its page shows 8 fields per row, and a Stream Deck uses the first ones of each row:

| Model | Fields |
|---|---|
| Mini, 6 keys | first 3 fields in rows 1 and 2 |
| Stream Deck, 15 keys | first 5 fields in rows 1 to 3 |
| XL, 32 keys | all 8 fields in rows 1 to 4 |

The Stream Deck +, Neo and Pedal are not supported. On Windows and Mac, this program does not use a Stream Deck.

## What the lights mean

| Light | Meaning |
|---|---|
| dim | available |
| bright | active |
| zone blinks | being held |
| slow blue ring spreading from the middle | no connection, waiting for the tracker, button presses are discarded |
| the same ring in purple | key rejected or desk blocked, retries every minute |
| one button blinks red briefly | command was not carried out |
| off | not assigned, or the scene/zone no longer exists |

**Light test:** when a desk is plugged in or the program starts, all buttons light up briefly in red, green, blue and white, so you can see that every light works. Desks with fewer colours only show the ones they have. Pressing a button ends the test early, and the button works as usual.

**Language:** German or English, by default the same as your system. You can also choose it yourself at the bottom of the window, on the Raspberry Pi page under Device, or on Linux with `sudo digihub-midi` *(1.14)*.

**Two profiles** *(1.14)*: switch between Profile 1 and Profile 2 at the top of the window or of the Raspberry Pi page, for example a desk for one room and one for the technician. Each profile has its own IP address, port and key. Switching disconnects from the old room at once, and nothing is switched in either room. The choice is kept after a restart, and existing settings become Profile 1. The MIDI desk setting applies to both. On Linux without a window: `sudo digihub-midi`.

**Brightness:** set per desk in the tracker (1.67.11 or newer), from 10 to 100 %. Akai APC mini mk2 and Ableton Push are dimmed evenly *(1.12.1)*, the lowest level of the Push is a bit brighter so that its lights stay visible *(1.12.2)*, some desks only know bright and darker, some have no adjustable lights *(1.12.0)*.

**Saving the lights:** the tracker sets after how many minutes without activity the lights are dimmed or switched off. Any press or change brings them back. If the desk is completely dark, **the first press only wakes it up**, so press again to trigger something. This also applies to stop. Fault and warning buttons keep blinking. Without a connection, only the middle lights up now and then after 5 minutes.

**Waiting ring:** on desks with fewer colours it uses the nearest colour they have, so blue and purple can look the same. The window or the log shows the reason.

**Faders:** in the tracker you can assign faders to a vMix volume, for example the master or a bus. Nothing is assigned by default. A fader has no motor, so it only takes over once it reaches the current volume. This works with the Akai APC mini mk2.

**Knobs and display of the Ableton Push (first generation)** *(1.13)*: the 9 endless knobs control vMix volumes and are assigned in the tracker like faders. They work at once and never make the volume jump. The display shows name and volume below each knob, then room, scene, zone, time left and messages. In the tracker you can also write your own text into each of the 4 lines. All this needs tracker 1.68.0 or newer, with an older one the display only shows the room and its state.

**MIDI learn:** while it is running in the tracker, the desk switches nothing.

Desks without dimmable lights leave available buttons off. Stop must be held for 1 second.

## Building

| Command | Result |
|---|---|
| `build.bat` | `dist\DigiHub-Tracker-Remote-Midi-Tool.exe` and `dist\DigiHub-Tracker-Remote-Midi-Tool_Setup_<version>.exe` (Python 3.12, Inno Setup 6) |
| `bash build_mac.sh` | `dist/DigiHub-Tracker-Remote-Midi-Tool.app` and the `.dmg` (on a Mac, Python 3.12) |
| `bash build_linux.sh` | two packages in `dist-linux/` |
| `build_raspberry.bat` or `sudo bash build_raspberry.sh` | the Raspberry Pi image in `dist-raspberry/`, on a normal PC (Windows with WSL Debian, or Linux) |
| `python tests/test_pult.py`, `python tests/test_box.py` | tests, no MIDI device or tracker needed |

The version is set in `pult/__init__.py`.

GitHub builds on every push, the packages are attached to each run under **Actions**. For a release, raise the version and push a matching tag, for example `v1.3.0`. GitHub then creates a draft with all packages. It only becomes public after you click **Publish release**.

## Folders

- `midi_pulte/`: all MIDI desks, one file per device. Adding a device: [midi_pulte/README.md](midi_pulte/README.md)
- `pult/`: core, MIDI, settings, window for Windows and Mac
- `linux/`: installer and service

Names and comments in the code are in German.
