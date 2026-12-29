#!/bin/sh
# Packages for the room view on the HDMI output. In the image they are already there; on a device set up with an older image
# the web interface runs this once, when the view is switched on.   sh schirm.sh [--start]
set -e
export DEBIAN_FRONTEND=noninteractive
[ "$1" != --start ] || apt-get update -q
apt-get install -y -q --no-install-recommends cage python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 libgl1-mesa-dri libegl1 libgles2 libpam-systemd kbd fonts-dejavu-core
[ "$1" != --start ] || systemctl enable --now digihub-schirm
