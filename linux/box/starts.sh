#!/bin/sh
# Counts short starts, very early at boot. The web interface resets the counter after a minute.
# Three in a row open the hotspot with the start password (see pult/box.py).
O=/var/lib/digihub-box
mkdir -p -m 700 $O
n=$(cat $O/starts 2>/dev/null)
case "$n" in ""|*[!0-9]*) n=0;; esac           # the first start after a long run is number 1
n=$((n + 1))
echo $n > $O/starts.new && sync $O/starts.new && mv $O/starts.new $O/starts && sync $O
echo $n > /run/digihub-starts
