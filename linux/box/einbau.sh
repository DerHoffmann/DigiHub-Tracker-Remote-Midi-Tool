#!/bin/sh
# Installs hotspot and web interface. Only for the Raspberry Pi image: called by bild_bauen.sh and, on a device
# that already has them, by install.sh during an update.
set -e
H=$(cd "$(dirname "$0")" && pwd)
Z=/usr/local/lib/digihub-box
mkdir -p $Z /etc/NetworkManager/dnsmasq-shared.d
install -m 644 "$H/starts.sh" "$H/fw.nft" "$H/bild.py" "$H/werte.py" "$H/ausgang.py" "$H/schirm.sh" $Z/
install -m 644 "$H/hotspot-dns.conf" /etc/NetworkManager/dnsmasq-shared.d/digihub.conf
install -m 644 "$H"/digihub-*.service /etc/systemd/system/
# address and QR code: before the login on the monitor and after the login in the terminal. The web interface writes both files
# Wi-Fi without power saving: otherwise answers and live picture arrive in bursts
mkdir -p /etc/NetworkManager/conf.d
printf '[connection]\nwifi.powersave=2\n' > /etc/NetworkManager/conf.d/digihub-wlan.conf
for k in /sys/class/net/wl*; do [ ! -e "$k" ] || iw dev "${k##*/}" set power_save off 2>/dev/null || true; done
mkdir -p /etc/issue.d /etc/update-motd.d
ln -sfn /run/digihub-web/issue /etc/issue.d/digihub.issue
printf '#!/bin/sh\ncat /run/digihub-web/motd 2>/dev/null || true\n' > /etc/update-motd.d/90-digihub
chmod 755 /etc/update-motd.d/90-digihub
if [ ! -e /etc/digihub-midi.conf ]; then
    printf '# DigiHub-Tracker-Remote-Midi-Tool: ports of the setup page. After a change: sudo systemctl restart digihub-box\n# If a port is used by another program, the page takes the next free one (from 8080 and 8443).\nWEB_PORT=80\nHTTPS_PORT=443\n' > /etc/digihub-midi.conf
fi
install -m 644 "$H/71-digihub-hdmi.rules" /etc/udev/rules.d/
udevadm control --reload 2>/dev/null && udevadm trigger --settle --subsystem-match=input 2>/dev/null || true
systemctl daemon-reload
systemctl enable digihub-starts digihub-fw digihub-box 2>/dev/null
systemctl try-restart digihub-schirm 2>/dev/null || true          # the room view, only if it is switched on
