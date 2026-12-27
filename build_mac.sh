#!/usr/bin/env bash
# Builds the Mac app (Apple silicon):   bash build_mac.sh
# Result: dist/DigiHub-Tracker-Remote-Midi-Tool.app and dist/DigiHub-Tracker-Remote-Midi-Tool_<version>_mac_arm64.dmg
# Needed once: Python 3.12 (python.org or brew install python@3.12)
set -euo pipefail
cd "$(dirname "$0")"
NAME=DigiHub-Tracker-Remote-Midi-Tool ID=io.github.derhoffmann.digihub-midi ARCH=$(uname -m)      # ID as in pult/mac.py
PY=venv/bin/python APP="dist/$NAME.app"

echo "[1/4] Installing packages..."
[ -x "$PY" ] || python3.12 -m venv venv
"$PY" -m pip install -q --disable-pip-version-check -r requirements.txt pyinstaller pillow
VERSION=$("$PY" -c "import pult; print(pult.PULT_VERSION)")

echo "[2/4] Tests..."
"$PY" tests/test_pult.py

echo "[3/4] $NAME.app $VERSION: building..."
"$PY" -m PyInstaller --noconfirm --clean --windowed --name "$NAME" --osx-bundle-identifier "$ID" --icon "$PWD/pult/pult.ico" --paths "$PWD" \
    --specpath build --workpath build --log-level WARN --collect-submodules midi_pulte --hidden-import Security --exclude-module pystray --exclude-module PIL \
    --add-data "$PWD/pult/fenster.html:." digihub_pult.py
PLIST="$APP/Contents/Info.plist"
setze() { plutil -replace "$1" "$2" "$3" "$PLIST"; }
setze CFBundleShortVersionString -string "$VERSION"
setze CFBundleVersion -string "$VERSION"
setze LSMinimumSystemVersion -string 11.0
setze LSMultipleInstancesProhibited -bool YES
setze CFBundleDevelopmentRegion -string en
setze CFBundleLocalizations -json '["en", "de"]'
# macOS 15 and newer asks before a program may talk to devices in the local network
setze NSLocalNetworkUsageDescription -string "Needed to connect the MIDI desk to the DigiHub Tracker in your network."
mkdir -p "$APP/Contents/Resources/de.lproj" "$APP/Contents/Resources/en.lproj"
echo 'NSLocalNetworkUsageDescription = "Nötig, um das MIDI-Pult mit dem DigiHub Tracker in deinem Netzwerk zu verbinden.";' > "$APP/Contents/Resources/de.lproj/InfoPlist.strings"
echo 'NSLocalNetworkUsageDescription = "Needed to connect the MIDI desk to the DigiHub Tracker in your network.";' > "$APP/Contents/Resources/en.lproj/InfoPlist.strings"
codesign --force --deep --sign - "$APP"          # only a local signature, there is no Apple developer account
codesign --verify --deep --strict "$APP"
"$APP/Contents/MacOS/$NAME" --version

echo "[4/4] Creating dmg..."
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
ditto "$APP" "$WORK/$NAME.app"
ln -s /Applications "$WORK/Applications"
DMG="dist/${NAME}_${VERSION}_mac_$ARCH.dmg"
for i in 1 2 3; do                               # hdiutil is sometimes "busy" for a moment
    hdiutil create -quiet -ov -volname "$NAME" -srcfolder "$WORK" -format UDZO "$DMG" && break
    [ "$i" -lt 3 ] || exit 1
    sleep 5
done
ls -l "$DMG"
