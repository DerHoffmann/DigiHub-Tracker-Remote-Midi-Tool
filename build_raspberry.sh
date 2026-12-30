#!/usr/bin/env bash
# Builds the Raspberry Pi image on a normal PC (Debian, Ubuntu, WSL Debian). On Windows: build_raspberry.bat
#   sudo bash build_raspberry.sh
# Result: dist-raspberry/DigiHub-Tracker-Remote-Midi-Tool_<version>_raspberry-pi_master.img.xz for a new SD card
#         and ..._raspberry-pi_update.bin for the button "Import firmware" on the setup page
# The first run downloads Raspberry Pi OS Lite (about 560 MB, kept in build/) and needs about 6 GB of free space while building.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
[ "$(id -u)" = 0 ] || { echo "Please run with sudo: sudo bash build_raspberry.sh"; exit 1; }
VERSION=$(sed -n 's/^PULT_VERSION = "\(.*\)".*/\1/p' pult/__init__.py)

# WSL without internet of its own ("Mirrored" mode): let Windows open the connections
if [ -z "${https_proxy:-}" ] && grep -qi microsoft /proc/version && ! timeout 6 bash -c '</dev/tcp/deb.debian.org/80' 2>/dev/null; then
    WINPY="$PWD/venv/Scripts/python.exe"
    [ -f "$WINPY" ] || { echo "WSL has no internet connection. Run build.bat once, then this script can use the one of Windows."; exit 1; }
    echo "WSL has no internet connection, using the one of Windows"
    exec unshare -n sh -c 'ip link set lo up && exec python3 linux/wsl_netz.py "$0" bash build_raspberry.sh' "$WINPY"
fi

echo "== Tools"
need=()
for p in curl parted xz-utils e2fsprogs; do dpkg -s "$p" >/dev/null 2>&1 || need+=("$p"); done
[ "$(uname -m)" = aarch64 ] || dpkg -s qemu-user >/dev/null 2>&1 || need+=(qemu-user)
if [ ${#need[@]} -gt 0 ]; then
    echo "Missing: ${need[*]}"
    apt-get update -q
    apt-get install -y -q --no-install-recommends "${need[@]}"
fi
# ARM programs run through qemu. Registered by hand: the Debian service would remove WSL's own entry for Windows programs.
B=/proc/sys/fs/binfmt_misc
if [ "$(uname -m)" != aarch64 ] && ! grep -qs '^flags:.*F' $B/qemu-aarch64; then
    [ -e $B/register ] || mount -t binfmt_misc binfmt_misc $B
    [ ! -e $B/qemu-aarch64 ] || echo -1 > $B/qemu-aarch64
    printf '%s' ':qemu-aarch64:M::\x7fELF\x02\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x02\x00\xb7\x00:\xff\xff\xff\xff\xff\xff\xff\x00\xff\xff\xff\xff\xff\xff\xff\xff\xfe\xff\xff\xff:/usr/bin/qemu-aarch64:F' > $B/register
fi

echo "== Program $VERSION"
bash build_linux.sh

echo "== Image"
mkdir -p dist-raspberry build
BASIS_ORDNER="$PWD/build" bash linux/bild_bauen.sh "dist-linux/DigiHub-Tracker-Remote-Midi-Tool_${VERSION}_linux_source.tar.gz" dist-raspberry
echo "Done: dist-raspberry/. Write it to an SD card with the Raspberry Pi Imager (Use custom)."
