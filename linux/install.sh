#!/bin/sh
# DigiHub-Tracker-Remote-Midi-Tool als Dienst einrichten (Raspberry Pi OS, Debian, Ubuntu).
#   sudo sh install.sh pult.json     einrichten
#   sudo sh install.sh               aktualisieren, Einstellungen bleiben
#   sudo sh install.sh --entfernen   Dienst und Programm entfernen
set -e
[ "$(id -u)" = 0 ] || { echo "Bitte mit sudo starten: sudo sh install.sh pult.json"; exit 1; }
HIER=$(cd "$(dirname "$0")" && pwd)
ZIEL=/opt/digihub-pult
DATEN=/var/lib/digihub-pult
DIENST=/etc/systemd/system/digihub-pult.service

if [ "$1" = "--entfernen" ]; then
    systemctl disable --now digihub-pult 2>/dev/null || true
    rm -f "$DIENST"
    rm -rf "$ZIEL"
    systemctl daemon-reload
    echo "Entfernt. Adresse und Schluessel liegen noch in $DATEN."
    exit 0
fi
if [ -n "$1" ] && [ ! -f "$1" ]; then echo "Datei nicht gefunden: $1"; exit 1; fi

echo "[1/3] Programm kopieren ..."
id digihub-pult >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin digihub-pult
systemctl stop digihub-pult 2>/dev/null || true
rm -rf "$ZIEL"
mkdir -p "$ZIEL"
if [ -f "$HIER/DigiHub-Tracker-Remote-Midi-Tool" ]; then                      # fertiges Programm (passt nur zum Prozessor, fuer den es gebaut ist)
    cp "$HIER/DigiHub-Tracker-Remote-Midi-Tool" "$ZIEL/digihub-pult"
else                                                      # Quelltext-Paket: laeuft auf jedem Prozessor, braucht python3-rtmidi
    apt-get install -y -q python3 python3-rtmidi
    cp "$HIER/digihub_pult.py" "$ZIEL/"
    cp -r "$HIER/pult" "$HIER/midi_pulte" "$ZIEL/"
    printf '#!/bin/sh\nexec /usr/bin/python3 %s/digihub_pult.py "$@"\n' "$ZIEL" > "$ZIEL/digihub-pult"
fi
chmod -R a+rX "$ZIEL"
chmod 755 "$ZIEL/digihub-pult"
"$ZIEL/digihub-pult" --version >/dev/null || { echo "Das Programm startet auf diesem Geraet nicht. Bitte das Quelltext-Paket nehmen."; exit 1; }

echo "[2/3] Einstellungen ..."
install -d -o digihub-pult -g audio -m 700 "$DATEN"
if [ -n "$1" ]; then
    DIGIHUB_PULT_ORDNER="$DATEN" "$ZIEL/digihub-pult" --import "$1"
    chown -R digihub-pult:audio "$DATEN"
fi

echo "[3/3] Dienst starten ..."
install -m 644 "$HIER/digihub-pult.service" "$DIENST"
systemctl daemon-reload
systemctl enable digihub-pult
systemctl restart digihub-pult
echo "Fertig. Protokoll ansehen: journalctl -u digihub-pult -f"
