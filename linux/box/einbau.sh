#!/bin/sh
# Installs hotspot and web interface. Only for the Raspberry Pi image: called by bild_bauen.sh and, on a device
# that already has them, by install.sh during an update.
set -e
H=$(cd "$(dirname "$0")" && pwd)
Z=/usr/local/lib/digihub-box
mkdir -p $Z /etc/NetworkManager/dnsmasq-shared.d
install -m 644 "$H/starts.sh" "$H/fw.nft" $Z/
install -m 644 "$H/hotspot-dns.conf" /etc/NetworkManager/dnsmasq-shared.d/digihub.conf
install -m 644 "$H"/digihub-*.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable digihub-starts digihub-fw digihub-box 2>/dev/null
