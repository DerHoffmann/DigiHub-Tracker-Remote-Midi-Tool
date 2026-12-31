#!/usr/bin/env bash
# Builds the Raspberry Pi image, based on Raspberry Pi OS Lite. Needs root on a 64-bit ARM Linux (GitHub does this)
# or a PC that emulates one (build_raspberry.sh does this):
#   sudo bash linux/bild_bauen.sh <Linux package for aarch64 or source> <folder for the image>
# Result: the master image for a new SD card (_raspberry-pi_master.img.xz) and the update file for the button "Import firmware"
# on the setup page (_raspberry-pi_update.bin, the same content as the Linux package).
# ROH=1 also keeps the unpacked image, BASIS_ORDNER=<folder> keeps the downloaded Raspberry Pi OS for next time
set -euo pipefail
BASIS=https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-12-24/2026-12-24-raspios-trixie-arm64-lite.img.xz
SUMME=32c714792587ada27dc9fb56fce9fe6f5232705d2321635ee6866078427e8e34
PAKET=$(readlink -f "$1") ZIEL=$(readlink -f "$2")
NAME=$(basename "$PAKET" | sed "s/_linux_.*//")_raspberry-pi_master.img
W=$(mktemp -d -p /var/tmp) R="" LOOP=""
BILD="$W/$NAME" XZ="${BASIS_ORDNER:-$W}/$(basename "$BASIS")"
ende() {
    [ -z "$R" ] || umount -R "$R" 2>/dev/null || true
    [ -z "$LOOP" ] || losetup -d "$LOOP" 2>/dev/null || true
    rm -rf --one-file-system "$W"
}
trap ende EXIT

echo "[1/4] Raspberry Pi OS Lite ..."
if ! echo "$SUMME  $XZ" | sha256sum -c --status - 2>/dev/null; then
    echo "Downloading $(basename "$BASIS") ..."
    curl -fsSL --retry 3 -o "$XZ.neu" "$BASIS"
    echo "$SUMME  $XZ.neu" | sha256sum -c --quiet -
    mv "$XZ.neu" "$XZ"
fi
xz -dc -T0 "$XZ" > "$BILD"
truncate -s +900M "$BILD"                                # room for the program, the Pi enlarges it to the whole card anyway
parted -s "$BILD" resizepart 2 100%
LOOP=$(losetup -fP --show "$BILD")
udevadm settle 2>/dev/null || true
for _ in 1 2 3 4 5 6 7 8 9 10; do [ -b "${LOOP}p2" ] && break; sleep 0.5; done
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
im sh /usr/local/lib/digihub-box/schirm.sh              # room view on the HDMI output, off until it is switched on
rm -rf "$R/tmp/paket"

echo "[3/4] System ..."
echo digihub-midi > "$R/etc/hostname"
sed -i 's/^127\.0\.1\.1.*/127.0.1.1\tdigihub-midi/' "$R/etc/hosts"
grep -q digihub-midi "$R/etc/hosts" || printf '127.0.1.1\tdigihub-midi\n' >> "$R/etc/hosts"
if [ -d "$R/etc/cloud/cloud.cfg.d" ]; then printf 'preserve_hostname: true\nmanage_etc_hosts: false\n' > "$R/etc/cloud/cloud.cfg.d/99-digihub.cfg"; fi
if [ -f "$R/boot/firmware/user-data" ]; then sed -i 's/^hostname:.*/hostname: digihub-midi/' "$R/boot/firmware/user-data"; fi
# a fixed user for keyboard and screen, so that the first boot does not ask for one. SSH stays off until
# somebody chooses a password of their own on the setup page (pult/box.py), then this user gets it too
im usermod -l digihub -d /home/digihub -m -s /bin/bash pi
im groupmod -n digihub pi
sed -i 's/^pi:/digihub:/' "$R/etc/subuid" "$R/etc/subgid"
if [ -f "$R/etc/sudoers.d/010_pi-nopasswd" ]; then sed -i 's/^pi /digihub /' "$R/etc/sudoers.d/010_pi-nopasswd"; fi
echo digihub:digihub-setup | im chpasswd
im systemctl disable ssh
touch "$R/usr/local/lib/digihub-box/ssh"
im systemctl disable userconfig.service
im systemctl mask userconfig.service
im systemctl enable getty@tty1.service
# write as little as possible to the card: someone will pull the plug
mkdir -p "$R/etc/systemd/journald.conf.d"
printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=20M\n' > "$R/etc/systemd/journald.conf.d/digihub.conf"
mkdir -p "$R/etc/rpi/swap.conf.d"
printf '[Main]\nMechanism=zram\n' > "$R/etc/rpi/swap.conf.d/digihub.conf"
im systemctl mask apt-daily.timer apt-daily-upgrade.timer man-db.timer NetworkManager-wait-online.service
# I2C for the small OLED display
sed -i 's/^#\?dtparam=i2c_arm=.*/dtparam=i2c_arm=on/' "$R/boot/firmware/config.txt"
grep -q '^dtparam=i2c_arm=on' "$R/boot/firmware/config.txt" || printf '\n[all]\ndtparam=i2c_arm=on\n' >> "$R/boot/firmware/config.txt"
echo i2c-dev > "$R/etc/modules-load.d/digihub-i2c.conf"
# radio: allowed in Germany until another country is chosen on the page
grep -q ieee80211_regdom "$R/boot/firmware/cmdline.txt" || sed -i '1s/$/ cfg80211.ieee80211_regdom=DE/' "$R/boot/firmware/cmdline.txt"
im apt-get clean
rm -rf "$R"/var/lib/apt/lists/* "$R"/etc/ssh/ssh_host_* "$R"/var/log/journal/*
: > "$R/etc/machine-id"                                # every device gets its own
rm -f "$R/etc/resolv.conf"; mv "$W/resolv.conf" "$R/etc/resolv.conf" 2>/dev/null || true
echo "--- for the log"
grep i2c "$R/boot/firmware/config.txt"; cat "$R/boot/firmware/cmdline.txt"; ls "$R/boot/firmware" | tr '\n' ' '; echo; ls "$R/etc/rpi" "$R/etc/cloud/cloud.cfg.d" 2>/dev/null || true
im systemctl list-unit-files --state=enabled --no-legend | awk '{print $1}' | tr '\n' ' '; echo
im systemctl is-enabled ssh || true
im id digihub; im passwd -S digihub; cat "$R/etc/cloud/cloud.cfg.d/99_raspberry-pi.cfg" 2>/dev/null || true
df -h "$R" | tail -1
fstrim "$R" || true
umount -R "$R"; R=""
losetup -d "$LOOP"; LOOP=""

echo "[4/4] Packing ..."
nice xz -T0 -6 -c "$BILD" > "$ZIEL/$NAME.xz.neu"
mv "$ZIEL/$NAME.xz.neu" "$ZIEL/$NAME.xz"
cp "$PAKET" "$ZIEL/${NAME%_master.img}_update.bin"
if [ "${ROH:-}" = 1 ]; then mv "$BILD" "$ZIEL/"; fi
ls -l "$ZIEL"
