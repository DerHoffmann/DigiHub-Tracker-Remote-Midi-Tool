#!/bin/sh
# DigiHub-Tracker-Remote-Midi-Tool as a service (Raspberry Pi OS, Debian, Ubuntu).
#
# Without a package, this file alone is enough. It downloads the right package from GitHub:
#   curl -fsSLO https://github.com/DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool/releases/latest/download/install.sh
#   sudo sh install.sh
#
#   sudo sh install.sh               install, then set up step by step. If it is already set up: update, settings are kept
#   sudo sh install.sh --setup       install and set up again
#   sudo sh install.sh pult.json     install with the access data from the tracker, no questions
#   sudo sh install.sh --update      download and install the latest version
#   sudo sh install.sh --remove      remove service and program
# Afterwards:  sudo digihub-midi     change settings, status, autostart, update
#              sudo digihub-midi --reset-password     Raspberry Pi image: new password for the setup page and the hotspot
#              sudo digihub-midi --web-port           Raspberry Pi image: other port for the setup page, also in /etc/digihub-midi.conf
#              sudo digihub-midi --qr                 Raspberry Pi image: address and QR code of the setup page
#              sudo digihub-midi --debug on           detailed log, --debug off turns it off again
#              sudo digihub-midi --report > report.txt     debug report without keys, PINs and passwords
set -e
[ "$(id -u)" = 0 ] || { echo "Please run with sudo: sudo sh install.sh"; exit 1; }
NAME=DigiHub-Tracker-Remote-Midi-Tool
QUELLE=${DIGIHUB_QUELLE:-https://github.com/DerHoffmann/$NAME/releases/latest/download}          # other address: only for tests
HIER=$(cd "$(dirname "$0")" && pwd)
ZIEL=/opt/digihub-pult
DATEN=/var/lib/digihub-pult
DIENST=/etc/systemd/system/digihub-pult.service
BEFEHL=/usr/local/bin/digihub-midi
REGEL=/etc/udev/rules.d/70-digihub-streamdeck.rules          # lets the service use an Elgato Stream Deck
export DIGIHUB_PULT_ORDNER="$DATEN"

MODUS=""
DATEI=""
case "$1" in
    --remove|--entfernen)
        systemctl disable --now digihub-pult 2>/dev/null || true
        rm -f "$DIENST" "$BEFEHL" "$REGEL"
        rm -rf "$ZIEL"
        systemctl daemon-reload
        echo "Removed. Address and key are still in $DATEN."
        exit 0;;
    --reset-password)
        [ -x "$ZIEL/digihub-pult" ] || { echo "The program is not installed."; exit 1; }
        exec "$ZIEL/digihub-pult" --reset-password;;
    --web-port|--qr)
        [ -x "$ZIEL/digihub-pult" ] || { echo "The program is not installed."; exit 1; }
        [ "$1" = --qr ] && exec "$ZIEL/digihub-pult" --web-info
        exec "$ZIEL/digihub-pult" --web-port;;
    --report|--debug)
        [ -x "$ZIEL/digihub-pult" ] || { echo "The program is not installed."; exit 1; }
        exec "$ZIEL/digihub-pult" "$@";;
    --setup|--update|--menu) MODUS="$1";;
    "") ;;
    -*) echo "Unknown option: $1"; exit 1;;
    *)  DATEI=$(readlink -f "$1") || DATEI="$1"
        [ -f "$DATEI" ] || { echo "File not found: $1"; exit 1; };;
esac

if [ "$MODUS" = "--menu" ]; then                          # called by digihub-midi
    code=0
    "$ZIEL/digihub-pult" --menu || code=$?
    [ "$code" = 10 ] || exit "$code"
    MODUS=--update
fi

holen() {                                                 # $1 = file name, $2 = target
    if command -v curl >/dev/null; then curl -fsSL --retry 2 --connect-timeout 15 -o "$2" "$QUELLE/$1"
    else wget -q -T 15 -O "$2" "$QUELLE/$1"; fi
}
paket_laden() {                                           # $1 = aarch64, x86_64 or source; result: $PAKET
    datei=$(awk '{print $2}' "$TEMP/SHA256SUMS" | grep "_linux_$1\.tar\.gz$" | head -n 1)
    [ -n "$datei" ] || return 1
    echo "      $datei"
    holen "$datei" "$TEMP/$datei" || return 1
    (cd "$TEMP" && grep "  $datei\$" SHA256SUMS | sha256sum -c --quiet -) || { echo "The download is damaged, nothing was changed. Please try again."; exit 1; }
    mkdir -p "$TEMP/$1"
    tar -xzf "$TEMP/$datei" -C "$TEMP/$1" --strip-components=1
    PAKET="$TEMP/$1"
}
laeuft_hier() {                                           # does the program of this package start on this device?
    [ ! -f "$PAKET/$NAME" ] || "$PAKET/$NAME" --version >/dev/null 2>&1
}

echo "[1/4] Program ..."
if [ "$MODUS" != "--update" ] && [ -f "$HIER/digihub-pult.service" ] && { [ -f "$HIER/$NAME" ] || [ -f "$HIER/digihub_pult.py" ]; }; then
    PAKET="$HIER"
    laeuft_hier || { echo "The program does not start on this device. Please use the source package."; exit 1; }
else
    TEMP=$(mktemp -d)
    trap 'rm -rf "$TEMP"' EXIT
    holen SHA256SUMS "$TEMP/SHA256SUMS" || { echo "GitHub can't be reached or has no release for Linux. Nothing was changed."; exit 1; }
    case "$(dpkg --print-architecture 2>/dev/null)" in arm64) art=aarch64;; amd64) art=x86_64;; *) art=source;; esac
    { paket_laden "$art" && laeuft_hier; } || { [ "$art" != source ] && paket_laden source; } || { echo "The download failed. Nothing was changed."; exit 1; }
fi
[ -f "$PAKET/$NAME" ] || apt-get install -y -q python3 python3-rtmidi python3-pil          # source package: runs on any processor
command -v whiptail >/dev/null || apt-get install -y -q whiptail || true

echo "[2/4] Installing ..."
id digihub-pult >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin digihub-pult
NEU=$(mktemp -d "$ZIEL.XXXXXX")
if [ -f "$PAKET/$NAME" ]; then
    cp "$PAKET/$NAME" "$NEU/digihub-pult"
else
    cp "$PAKET/digihub_pult.py" "$NEU/"
    cp -r "$PAKET/pult" "$PAKET/midi_pulte" "$PAKET/StreamDeck" "$NEU/"
    printf '#!/bin/sh\nexec /usr/bin/python3 %s/digihub_pult.py "$@"\n' "$ZIEL" > "$NEU/digihub-pult"
fi
cp "$PAKET/install.sh" "$NEU/install.sh"
chmod -R a+rX "$NEU"
chmod 755 "$NEU" "$NEU/digihub-pult"
systemctl stop digihub-pult 2>/dev/null || true
rm -rf "$ZIEL"
mv "$NEU" "$ZIEL"
install -m 644 "$PAKET/digihub-pult.service" "$DIENST"
install -m 644 "$PAKET/70-digihub-streamdeck.rules" "$REGEL"
udevadm control --reload 2>/dev/null && udevadm trigger --subsystem-match=hidraw 2>/dev/null || true
mkdir -p "$(dirname "$BEFEHL")"
printf '#!/bin/sh\n[ "$(id -u)" = 0 ] || exec sudo "$0" "$@"\n[ $# -gt 0 ] || set -- --menu\nexec sh %s/install.sh "$@"\n' "$ZIEL" > "$BEFEHL"
chmod 755 "$BEFEHL"
if [ -d /usr/local/lib/digihub-box ] && [ -d "$PAKET/box" ]; then sh "$PAKET/box/einbau.sh"; fi          # only in the Raspberry Pi image
systemctl daemon-reload
"$ZIEL/digihub-pult" --version

echo "[3/4] Settings ..."
install -d -o digihub-pult -g audio -m 700 "$DATEN"
modprobe snd-seq 2>/dev/null || true                      # otherwise the MIDI desk may be missing in the list
if [ -n "$DATEI" ]; then
    "$ZIEL/digihub-pult" --import "$DATEI"
elif [ "$MODUS" = "--setup" ] || [ ! -f "$DATEN/einstellungen.json" ]; then
    if (: < /dev/tty) 2>/dev/null; then
        "$ZIEL/digihub-pult" --setup || echo "Setup not finished. Continue any time with: sudo digihub-midi"
    else
        echo "No terminal for questions. Set it up with: sudo digihub-midi"
    fi
fi
chown -R digihub-pult:audio "$DATEN"

echo "[4/4] Starting service, also after every boot ..."
systemctl enable digihub-pult 2>/dev/null
systemctl restart digihub-pult
if [ -d /usr/local/lib/digihub-box ]; then systemctl restart digihub-box; fi
sleep 2
if systemctl is-active -q digihub-pult; then echo "Done, the service is running."; else echo "The service is not running. More about it: journalctl -u digihub-pult -n 30"; fi
echo "Change settings, status, update: sudo digihub-midi"
if [ -d /usr/local/lib/digihub-box ] && [ -t 1 ]; then "$ZIEL/digihub-pult" --web-info fragen || true; fi          # QR code for the phone
