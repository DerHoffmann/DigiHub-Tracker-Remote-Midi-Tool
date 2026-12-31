#!/usr/bin/env bash
# Builds the Linux packages (Debian, Ubuntu, WSL Debian, Raspberry Pi OS):   bash build_linux.sh
#
# Result in dist-linux/:
#   DigiHub-Tracker-Remote-Midi-Tool_<Version>_linux_<Prozessor>.tar.gz   ready-made program, only for this processor
#   DigiHub-Tracker-Remote-Midi-Tool_<Version>_linux_source.tar.gz     runs everywhere, also on the Raspberry Pi
# Setup: unpack the package, then  sudo sh install.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
export PYTHONDONTWRITEBYTECODE=1
OUT="$PWD/dist-linux" NAME=DigiHub-Tracker-Remote-Midi-Tool ARCH=$(uname -m)
WORK=$(mktemp -d)                      # outside the project: Windows drives lose file permissions
trap 'rm -rf "$WORK"' EXIT
VERSION=$(python3 -c "import pult; print(pult.PULT_VERSION)")
echo "DigiHub-Tracker-Remote-Midi-Tool $VERSION for Linux ($ARCH)"

echo "[1/4] Checking packages..."
need=()
command -v objdump >/dev/null || need+=(binutils)
dpkg -s python3-venv >/dev/null 2>&1 || need+=(python3-venv)
python3 -c "import rtmidi" 2>/dev/null || need+=(python3-rtmidi)
python3 -c "import PIL.ImageFont" 2>/dev/null || need+=(python3-pil)
LIB=$(python3 -c "import sys; print('libpython%d.%d' % sys.version_info[:2])")          # needed by PyInstaller
python3 -c "import ctypes, sysconfig; ctypes.CDLL(sysconfig.get_config_var('INSTSONAME'))" 2>/dev/null || need+=("$LIB")
if [ ${#need[@]} -gt 0 ]; then
    echo "Missing: ${need[*]}"
    $([ "$(id -u)" = 0 ] || echo sudo) apt-get install -y "${need[@]}"
fi

# Stream Deck: protocols of the models (MIT license), also goes into the source package
python3 -m venv --system-site-packages "$WORK/venv"
"$WORK/venv/bin/pip" install -q --disable-pip-version-check --no-deps --target "$WORK/deck" "$(grep '^streamdeck==' requirements.txt | cut -d';' -f1)"
export PYTHONPATH="$WORK/deck"

echo "[2/4] Tests..."
python3 -c "
import socket
s = socket.create_server(('127.0.0.1', 0)); s.settimeout(1)
socket.create_connection(s.getsockname(), 1)" 2>/dev/null && python3 tests/test_pult.py 2>/dev/null && python3 tests/test_box.py 2>/dev/null && python3 tests/test_ansicht.py 2>/dev/null && python3 tests/test_streamdeck.py 2>/dev/null || {
    # WSL in "Mirrored" mode: 127.0.0.1 does not work there, so test in a separate network
    unshare -rn sh -c 'ip link set lo up && python3 tests/test_pult.py && python3 tests/test_box.py && python3 tests/test_ansicht.py && python3 tests/test_streamdeck.py' > "$WORK/test.log" 2>&1 || { cat "$WORK/test.log"; echo "ERROR: tests"; exit 1; }
}
echo "Tests passed"

echo "[3/4] Building program..."
"$WORK/venv/bin/pip" install -q --disable-pip-version-check pyinstaller
"$WORK/venv/bin/python" -m PyInstaller --noconfirm --clean --onefile --name "$NAME" --paths "$PWD" --specpath "$WORK" --workpath "$WORK/build" \
    --distpath "$WORK/dist" --log-level WARN --collect-submodules midi_pulte --hidden-import rtmidi --add-data "$PWD/pult/box.html:." --add-data "$PWD/pult/jsqr.js:." --add-data "$PWD/pult/jsqr-LICENSE.txt:." \
    --exclude-module pult.fenster --exclude-module webview --add-data "$PWD/pult/DejaVuSans-Bold.ttf:." --add-data "$PWD/pult/DejaVuSans-LICENSE.txt:." --add-data "$PWD/pult/elgato-icons.ttf:." --add-data "$PWD/pult/elgato-icons-LICENSE.txt:." \
    --add-data "$(echo "$WORK"/deck/streamdeck-*.dist-info/licenses/LICENSE):streamdeck" --exclude-module pystray digihub_pult.py
"$WORK/dist/$NAME" --version

echo "[4/4] Creating packages..."
mkdir -p "$OUT"
paket() {                              # $1 = suffix; content is in $WORK/$1
    cp linux/install.sh linux/digihub-pult.service linux/70-digihub-streamdeck.rules "$WORK/$1/"
    cp -r linux/box "$WORK/$1/"
    cp README.md "$WORK/$1/" 2>/dev/null || true
    chmod -R u=rwX,go=rX "$WORK/$1"
    tar -C "$WORK" --owner=0 --group=0 --transform "s,^$1,${NAME}_$VERSION," -czf "$OUT/${NAME}_${VERSION}_linux_$1.tar.gz" "$1"
}
mkdir "$WORK/$ARCH" "$WORK/source" "$WORK/source/pult"
cp "$WORK/dist/$NAME" "$WORK/$ARCH/"
chmod 755 "$WORK/$ARCH/$NAME"
paket "$ARCH"
cp digihub_pult.py "$WORK/source/"
cp pult/{__init__,ansicht,anzeige,bericht,box,diagnose,einrichten,kern,konfig,midi,schirm,streamdeck,update,warten,web}.py pult/{DejaVuSans-Bold.ttf,DejaVuSans-LICENSE.txt,elgato-icons.ttf,elgato-icons-LICENSE.txt,box.html,jsqr.js,jsqr-LICENSE.txt} "$WORK/source/pult/"
cp -r midi_pulte "$WORK/deck/StreamDeck" "$WORK/source/"
cp "$WORK"/deck/streamdeck-*.dist-info/licenses/LICENSE "$WORK/source/StreamDeck/"
(cd "$WORK/source" && python3 -B -c "import digihub_pult, pult.ansicht, pult.box, pult.einrichten, pult.midi, pult.streamdeck, StreamDeck.DeviceManager") || { echo "ERROR: a file is missing in the source package"; exit 1; }
paket source
cp linux/install.sh "$OUT/install.sh"          # own file in the release: downloads the right package
ls -l "$OUT"
