#!/usr/bin/env bash
# Baut die Linux-Pakete (Debian, Ubuntu, WSL Debian, Raspberry Pi OS):   bash build_linux.sh
#
# Ergebnis in dist-linux/:
#   DigiHub-Tracker-Remote-Midi-Tool_<Version>_linux_<Prozessor>.tar.gz   fertiges Programm, nur fuer diesen Prozessor
#   DigiHub-Tracker-Remote-Midi-Tool_<Version>_linux_quelltext.tar.gz     laeuft ueberall, auch auf dem Raspberry Pi
# Einrichten: Paket entpacken, dann  sudo sh install.sh pult.json
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
export PYTHONDONTWRITEBYTECODE=1
OUT="$PWD/dist-linux" NAME=DigiHub-Tracker-Remote-Midi-Tool ARCH=$(uname -m)
WORK=$(mktemp -d)                      # ausserhalb des Projekts: auf Windows-Laufwerken gehen Dateirechte verloren
trap 'rm -rf "$WORK"' EXIT
VERSION=$(python3 -c "import pult; print(pult.PULT_VERSION)")
echo "DigiHub-Tracker-Remote-Midi-Tool $VERSION fuer Linux ($ARCH)"

echo "[1/4] Pakete pruefen..."
need=()
command -v objdump >/dev/null || need+=(binutils)
dpkg -s python3-venv >/dev/null 2>&1 || need+=(python3-venv)
python3 -c "import rtmidi" 2>/dev/null || need+=(python3-rtmidi)
LIB=$(python3 -c "import sys; print('libpython%d.%d' % sys.version_info[:2])")          # braucht PyInstaller
python3 -c "import ctypes, sysconfig; ctypes.CDLL(sysconfig.get_config_var('INSTSONAME'))" 2>/dev/null || need+=("$LIB")
if [ ${#need[@]} -gt 0 ]; then
    echo "Es fehlt: ${need[*]}"
    sudo apt-get install -y "${need[@]}"
fi

echo "[2/4] Tests..."
python3 -c "
import socket
s = socket.create_server(('127.0.0.1', 0)); s.settimeout(1)
socket.create_connection(s.getsockname(), 1)" 2>/dev/null && python3 tests/test_pult.py 2>/dev/null || {
    # WSL im Modus "Mirrored": 127.0.0.1 geht dort nicht, deshalb in einem eigenen Netz testen
    unshare -rn sh -c 'ip link set lo up && python3 tests/test_pult.py' > "$WORK/test.log" 2>&1 || { cat "$WORK/test.log"; echo "FEHLER: Tests"; exit 1; }
}
echo "Tests in Ordnung"

echo "[3/4] Programm bauen..."
python3 -m venv --system-site-packages "$WORK/venv"
"$WORK/venv/bin/pip" install -q --disable-pip-version-check pyinstaller
"$WORK/venv/bin/python" -m PyInstaller --noconfirm --clean --onefile --name "$NAME" --paths "$PWD" --specpath "$WORK" --workpath "$WORK/build" \
    --distpath "$WORK/dist" --log-level WARN --collect-submodules midi_pulte --hidden-import rtmidi \
    --exclude-module pult.fenster --exclude-module webview --exclude-module PIL --exclude-module pystray digihub_pult.py
"$WORK/dist/$NAME" --version

echo "[4/4] Pakete packen..."
mkdir -p "$OUT"
paket() {                              # $1 = Endung; Inhalt liegt in $WORK/$1
    cp linux/install.sh linux/digihub-pult.service "$WORK/$1/"
    cp README.md "$WORK/$1/" 2>/dev/null || true
    chmod -R u=rwX,go=rX "$WORK/$1"
    tar -C "$WORK" --owner=0 --group=0 --transform "s,^$1,${NAME}_$VERSION," -czf "$OUT/${NAME}_${VERSION}_linux_$1.tar.gz" "$1"
}
mkdir "$WORK/$ARCH" "$WORK/quelltext" "$WORK/quelltext/pult"
cp "$WORK/dist/$NAME" "$WORK/$ARCH/"
chmod 755 "$WORK/$ARCH/$NAME"
paket "$ARCH"
cp digihub_pult.py "$WORK/quelltext/"
cp pult/{__init__,kern,konfig,midi}.py "$WORK/quelltext/pult/"
cp -r midi_pulte "$WORK/quelltext/"
paket quelltext
ls -l "$OUT"
