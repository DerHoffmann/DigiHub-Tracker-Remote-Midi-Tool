#!/usr/bin/env bash
# Builds the Raspberry Pi image, based on Raspberry Pi OS Lite. Needs root on a 64-bit ARM Linux (GitHub does this):
#   sudo bash linux/bild_bauen.sh <..._linux_aarch64.tar.gz> <folder for the image>
set -euo pipefail
BASIS=https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-12-24/2026-12-24-raspios-trixie-arm64-lite.img.xz
SUMME=32c714792587ada27dc9fb56fce9fe6f5232705d2321635ee6866078427e8e34
PAKET=$(readlink -f "$1") ZIEL=$(readlink -f "$2")
NAME=$(basename "$PAKET" _linux_aarch64.tar.gz)_raspberry-pi.img
W=$(mktemp -d) R="" LOOP=""
ende() {
    [ -z "$R" ] || umount -R "$R" 2>/dev/null || true
    [ -z "$LOOP" ] || losetup -d "$LOOP" 2>/dev/null || true
    rm -rf --one-file-system "$W"
}
trap ende EXIT

echo "[1/4] Raspberry Pi OS Lite ..."
curl -fsSL --retry 3 -o "$W/basis.img.xz" "$BASIS"
echo "$SUMME  $W/basis.img.xz" | sha256sum -c -
xz -dc -T0 "$W/basis.img.xz" > "$ZIEL/$NAME"
rm "$W/basis.img.xz"
truncate -s +400M "$ZIEL/$NAME"                        # room for the program, the Pi enlarges it to the whole card anyway
parted -s "$ZIEL/$NAME" resizepart 2 100%
LOOP=$(losetup -fP --show "$ZIEL/$NAME")
udevadm settle
e2fsck -fp "${LOOP}p2" || [ $? -le 1 ]
resize2fs "${LOOP}p2"
mkdir "$W/root" && R="$W/root"
mount "${LOOP}p2" "$R"
mount "${LOOP}p1" "$R/boot/firmware"
mount -t proc proc "$R/proc"
mount -t sysfs sys "$R/sys"
mount --bind /dev "$R/dev"
mount -t devpts devpts "$R/dev/pts"
mv "$R/etc/resolv.conf" "$W/resolv.conf" 2>/dev/null || true
cat /etc/resolv.conf > "$R/etc/resolv.conf"

echo "[2/4] Program ..."
im() { chroot "$R" /usr/bin/env DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 PATH=/usr/sbin:/usr/bin:/sbin:/bin "$@"; }
im apt-get update -q
im apt-get install -y -q --no-install-recommends network-manager nftables dnsmasq-base avahi-daemon iw rfkill whiptail curl ca-certificates
mkdir -p "$R/tmp/paket" "$R/usr/local/lib/digihub-box"
tar -xzf "$PAKET" -C "$R/tmp/paket" --strip-components=1
im setsid sh /tmp/paket/install.sh < /dev/null          # starts nothing here, systemd does not run in the chroot
rm -rf "$R/tmp/paket"

echo "[3/4] System ..."
echo digihub-midi > "$R/etc/hostname"
sed -i 's/^127\.0\.1\.1.*/127.0.1.1\tdigihub-midi/' "$R/etc/hosts"
grep -q digihub-midi "$R/etc/hosts" || printf '127.0.1.1\tdigihub-midi\n' >> "$R/etc/hosts"
if [ -d "$R/etc/cloud/cloud.cfg.d" ]; then printf 'preserve_hostname: true\nmanage_etc_hosts: false\n' > "$R/etc/cloud/cloud.cfg.d/99-digihub.cfg"; fi
if [ -f "$R/boot/firmware/user-data" ]; then sed -i 's/^hostname:.*/hostname: digihub-midi/' "$R/boot/firmware/user-data"; fi
# write as little as possible to the card: someone will pull the plug
mkdir -p "$R/etc/systemd/journald.conf.d"
printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=20M\n' > "$R/etc/systemd/journald.conf.d/digihub.conf"
mkdir -p "$R/etc/rpi/swap.conf.d"
printf '[Main]\nMechanism=zram\n' > "$R/etc/rpi/swap.conf.d/digihub.conf"
im systemctl mask apt-daily.timer apt-daily-upgrade.timer man-db.timer NetworkManager-wait-online.service
# radio: allowed in Germany until another country is chosen on the page
grep -q ieee80211_regdom "$R/boot/firmware/cmdline.txt" || sed -i '1s/$/ cfg80211.ieee80211_regdom=DE/' "$R/boot/firmware/cmdline.txt"
im apt-get clean
rm -rf "$R"/var/lib/apt/lists/* "$R"/etc/ssh/ssh_host_* "$R"/var/log/journal/*
: > "$R/etc/machine-id"                                # every device gets its own
rm -f "$R/etc/resolv.conf"; mv "$W/resolv.conf" "$R/etc/resolv.conf" 2>/dev/null || true
echo "--- for the log"
cat "$R/boot/firmware/cmdline.txt"; ls "$R/boot/firmware" | tr '\n' ' '; echo; ls "$R/etc/rpi" "$R/etc/cloud/cloud.cfg.d" 2>/dev/null || true
im systemctl list-unit-files --state=enabled --no-legend | awk '{print $1}' | tr '\n' ' '; echo
im systemctl is-enabled ssh || true
df -h "$R" | tail -1
fstrim "$R" || true
umount -R "$R"; R=""
losetup -d "$LOOP"; LOOP=""

echo "[4/4] Packing ..."
xz -T0 -6 -k "$ZIEL/$NAME"
ls -l "$ZIEL"
