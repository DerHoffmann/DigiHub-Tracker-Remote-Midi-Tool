#!/usr/bin/env bash
# Boots the finished image in a container (systemd-nspawn) with simulated Wi-Fi (mac80211_hwsim), only for the build on GitHub.
#   sudo bash tests/bild_probe.sh <image.img>
# Real: systemd, NetworkManager, dnsmasq, hotspot, web interface. Not real: MIDI, kernel, Wi-Fi chip and boot of a Raspberry Pi.
set -uo pipefail
cd "$(dirname "$0")/.."
W=$(mktemp -d) SCHLECHT=0
R=$W/root K="$W/keks"
mkdir "$R"
pruefe() { local was=$1; shift; if "$@"; then echo "ok     $was"; else echo "FEHLER $was"; SCHLECHT=1; return 1; fi; }
bis() { local n=$1; shift; for _ in $(seq "$n"); do "$@" && return 0; sleep 1; done; return 1; }
im() { systemd-run -q -M probe --pipe --wait "$@" 2>&1; }
api() { ip netns exec handy curl -s -m 10 -b "$K" -c "$K" -H 'X-DigiHub: 1' -d "${2:-{\}}" "http://$ADR/api/$1"; }
hat() { api "$1" "${3:-}" | grep -q "$2"; }

cp --sparse=always "$1" "$W/probe.img"
LOOP=$(losetup -fP --show "$W/probe.img"); udevadm settle
mount "${LOOP}p2" "$R"
sed -i "/PARTUUID/d" "$R/etc/fstab"                        # the card is not there in the container
# GitHub's kernel has no MIDI: only the MIDI service runs from the source, with an empty rtmidi
mkdir -p "$R/srv/quelle" "$R/etc/systemd/system/digihub-pult.service.d"
cp -r digihub_pult.py pult midi_pulte "$R/srv/quelle/"
printf 'class MidiIn:\n    def get_ports(self):\n        return []\nMidiOut = MidiIn\n' > "$R/srv/quelle/rtmidi.py"
printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 -B /srv/quelle/digihub_pult.py --service\n' > "$R/etc/systemd/system/digihub-pult.service.d/probe.conf"
chmod -R a+rX "$R/srv/quelle"
modprobe mac80211_hwsim radios=2 || { echo "FEHLER kein nachgestelltes WLAN"; exit 1; }
sleep 1
P=($(ls /sys/class/ieee80211 | sort)); echo "Funk: ${P[*]}"
handyfunk() { ls "/sys/class/ieee80211/${P[1]}/device/net"; }
H=$(handyfunk)
python3 - <<'PY' &
import sys, threading
sys.path.insert(0, "tests")
from unittest import mock
sys.modules.setdefault("rtmidi", mock.Mock())
import http.server, test_pult
class T(test_pult.Tracker):
    def __init__(self):
        super().__init__()
        self.server_close()
        http.server.ThreadingHTTPServer.__init__(self, ("0.0.0.0", 8100), test_pult.Antwort)
T().serve_forever()
PY
TRACKER=$!

starten() {
    SYSTEMD_NSPAWN_API_VFS_WRITABLE=1 systemd-nspawn -q -bD "$R" -M probe --network-veth --capability=all --console=pipe > "$W/konsole.log" 2>&1 &
    bis 30 test -n "$(machinectl show probe -p Leader --value 2>/dev/null)" || true
    bis 30 sh -c 'machinectl show probe -p Leader --value 2>/dev/null | grep -q .'
    LEADER=$(machinectl show probe -p Leader --value)
    iw phy "${P[0]}" set netns "$LEADER"
    ip addr replace 10.77.0.1/24 dev ve-probe; ip link set ve-probe up
}
stoppen() { machinectl poweroff probe; bis 40 sh -c '! machinectl show probe >/dev/null 2>&1' || machinectl terminate probe; sleep 3; }
allein() { ip netns pids handy | xargs -r kill 2>/dev/null; sleep 1; }          # stops everything the phone or the router runs
handy_an() {                                           # $1 = Passwort
    ip netns add handy 2>/dev/null; iw phy "${P[1]}" set netns name handy 2>/dev/null
    ip netns exec handy sh -c "ip link set lo up; ip link set $H up"; allein
    SSID=$(ip netns exec handy iw dev "$H" scan 2>/dev/null | sed -n 's/^\tSSID: \(DigiHub-Midi-.*\)/\1/p' | head -1)
    [ -n "$SSID" ] || return 1
    wpa_passphrase "$SSID" "$1" > "$W/wpa.conf"
    ip netns exec handy wpa_supplicant -B -i "$H" -c "$W/wpa.conf" >/dev/null
    bis 12 sh -c "ip netns exec handy iw dev $H link | grep -q ^Connected" || return 1
    ip netns exec handy timeout 20 dhclient -1 -v "$H" 2>&1 | grep bound
}
hotspot_aus() { local a; a=$(im nmcli -t -f NAME con show --active) && [[ "$a" == *lan* && "$a" != *hotspot* ]]; }
log() { echo "--- Protokoll"; im journalctl --no-pager -b -u digihub-box -u digihub-pult -u NetworkManager -u digihub-starts -u digihub-fw | tail -${1:-60}; im nmcli dev; }

ADR=10.42.0.1
starten
hoch() { systemctl -q -M probe is-active digihub-box 2>/dev/null; }
pruefe "System faehrt hoch" bis 170 hoch || { tail -80 "$W/konsole.log"; im systemctl list-jobs; log; exit 1; }
im journalctl --no-pager -b | grep -iE "timed out|expecting device|dependency failed|failed" | head -20
im systemd-analyze critical-chain digihub-box.service --no-pager | head -20
anmeldung() { im passwd -S digihub; perl -e 'open F,$ARGV[0]; while(<F>){@a=split /:/; exit(crypt($ARGV[1],$a[1]) ne $a[1]) if $a[0] eq "digihub"} exit 1' "$R/etc/shadow" "${1:-digihub-setup}"; }
pruefe "fester Benutzer mit Startpasswort" anmeldung
keine_frage() { [ "$(im systemctl is-enabled userconfig.service)" = masked ] && [ "$(im systemctl is-enabled getty@tty1.service)" = enabled ]; }
pruefe "keine Frage nach einem Benutzer" keine_frage
pruefe "Starts gezaehlt" sh -c "grep -qx 1 $R/var/lib/digihub-box/starts"
pruefe "HDMI-Ausgang zaehlt nicht als Maus" grep -q LIBINPUT_IGNORE_DEVICE "$R/etc/udev/rules.d/71-digihub-hdmi.rules"
pruefe "Regel fuer HDMI ist gueltig" im udevadm verify /etc/udev/rules.d/71-digihub-hdmi.rules
pruefe "Handy am Hotspot mit dem Startpasswort" bis 12 handy_an digihub-setup || log 120
echo "Hotspot: ${SSID:-}"
pruefe "Seite" sh -c "ip netns exec handy curl -s -m 10 http://$ADR/ | grep -q 'DigiHub Midi'"
pruefe "Seite auch mit https" bis 10 sh -c "ip netns exec handy curl -sk -m 10 https://$ADR/ | grep -q 'DigiHub Midi'"
motd() { [[ "$(im cat /run/digihub-web/motd)" == *"$SSID"*digihub-setup* ]]; }
pruefe "Begruessung mit Hotspot und QR-Code" bis 15 motd
pruefe "Begruessung im Terminal" sh -c "systemd-run -q -M probe --pipe --wait run-parts /etc/update-motd.d | grep -q '▀'"
vor_anmeldung() { im script -qec "agetty --show-issue" /dev/null | grep -q digihub-setup; }
pruefe "Begruessung vor der Anmeldung am Monitor" vor_anmeldung
pruefe "Seite oeffnet sich von selbst" sh -c "ip netns exec handy curl -s -m 10 -o /dev/null -w '%{redirect_url}' --resolve captive.apple.com:80:$ADR http://captive.apple.com/hotspot-detect.html | grep -qx http://$ADR/"
pruefe "jeder Name fuehrt zur Seite" sh -c "ip netns exec handy dig +short +time=5 @$ADR captive.apple.com | grep -qx $ADR"
pruefe "ohne Anmeldung gesperrt" sh -c "ip netns exec handy curl -s -o /dev/null -w '%{http_code}' -H 'X-DigiHub: 1' -d '{}' http://$ADR/api/stand | grep -qx 401"
ssh_zu() { ! timeout 5 ip netns exec handy bash -c "</dev/tcp/$ADR/22" 2>/dev/null; }
pruefe "SSH ist zu, solange das Startpasswort gilt" ssh_zu
pruefe "Passwort festlegen" hat passwort ok '{"passwort": "probe-passwort"}'
pruefe "SSH-Benutzer hat das eigene Passwort" anmeldung probe-passwort
ssh_geht() { [[ "$(ip netns exec handy timeout 5 bash -c "exec 3<>/dev/tcp/$ADR/22; head -c 7 <&3" 2>/dev/null)" == SSH-2.0 ]]; }
pruefe "SSH ist jetzt an" bis 15 ssh_geht || im systemctl status ssh --no-pager
ssh_mit() { printf '#!/bin/sh\necho "%s"\n' "$1" > "$W/frage"; chmod 700 "$W/frage"; ip netns exec handy env DISPLAY=:0 SSH_ASKPASS="$W/frage" SSH_ASKPASS_REQUIRE=force setsid -w timeout 20 ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o NumberOfPasswordPrompts=1 "digihub@$ADR" id -un 2>/dev/null | grep -qx digihub; }
pruefe "SSH mit dem eigenen Passwort" ssh_mit probe-passwort
nicht_mit_start() { ! ssh_mit digihub-setup; }
pruefe "SSH nicht mit dem Startpasswort" nicht_mit_start
pruefe "vom Hotspot kein Weg ins LAN" sh -c "! ip netns exec handy curl -s -m 4 http://10.77.0.1:8100/ >/dev/null"
im nmcli con add type ethernet ifname host0 con-name lan ipv4.method manual ipv4.addresses 10.77.0.2/24 >/dev/null; im nmcli con up lan
pruefe "auch mit LAN kein Weg vom Hotspot ins LAN" sh -c "! ip netns exec handy curl -s -m 4 http://10.77.0.1:8100/ >/dev/null"
pruefe "Zugangsdaten importieren" hat tracker ok '{"datei": "{\"ip\": \"10.77.0.1\", \"port\": 8100, \"schluessel\": \"geheim\"}"}'
pruefe "Pult-Dienst verbindet sich mit dem Tracker" bis 25 hat stand '"zustand": "verbunden"' || { api stand; log; }
pruefe "Seite im LAN" sh -c "curl -s -m 10 http://10.77.0.2/ | grep -q 'DigiHub Midi'"
pruefe "WLAN-Liste antwortet" hat suchen netze
# room view: real cage, WebKit and service, but without graphics hardware (the container has no HDMI and no screens)
aus_ab_werk() { [ "$(im systemctl is-enabled digihub-schirm)" = disabled ]; }
pruefe "Raum-Ansicht ab Werk aus" aus_ab_werk
pruefe "Raum-Ansicht nur mit PIN" hat schirm pin_fehlt '{"an": true}'
mkdir -p "$R/etc/systemd/system/digihub-schirm.service.d"
printf '[Unit]\nConditionPathExists=\n[Service]\nPAMName=\nTTYPath=\nStandardInput=null\nUtmpIdentifier=\nExecStartPre=\nExecStopPost=\nEnvironment=XDG_RUNTIME_DIR=/run/digihub-schirm WLR_BACKENDS=headless WLR_RENDERER=pixman LIBGL_ALWAYS_SOFTWARE=1\n' > "$R/etc/systemd/system/digihub-schirm.service.d/probe.conf"
im systemctl daemon-reload
# the container cannot show this fault itself (no real screen), so check the setting as systemd sees it
ohne_maus() { im systemctl show -p Environment digihub-schirm | grep -qw WLR_LIBINPUT_NO_DEVICES=1; }
pruefe "Raum-Ansicht startet auch ohne Maus und Tastatur" ohne_maus
pruefe "Raum-Ansicht einschalten" hat schirm ok '{"an": true, "pin": "4711"}'
pruefe "Raum-Ansicht laeuft und fragt den Tracker" bis 40 hat stand '"zustand": "web_aus"' || { api stand; im journalctl --no-pager -b -u digihub-schirm | tail -40; }
pruefe "Raum-Ansicht ausschalten" hat schirm ok '{"an": false}'
pruefe "Raum-Ansicht ist aus" sh -c '! systemctl -q -M probe is-active digihub-schirm'
# the browser hands texts back to the program (list of the cameras for the setup page), not only yes and no
printf '#!/bin/sh\n(echo "{\\"tu\\": \\"html\\", \\"wert\\": \\"<p>x</p>\\"}"; sleep 8; echo "{\\"tu\\": \\"js\\", \\"wert\\": \\"JSON.stringify([1, 2])\\"}"; echo "{\\"tu\\": \\"js\\", \\"wert\\": \\"1 > 2\\"}"; sleep 4) | python3 /usr/local/lib/digihub-box/bild.py de\n' > "$R/root/text.sh"
chmod +x "$R/root/text.sh"
texte() { im mkdir -p -m 700 /run/text; im timeout 60 env XDG_RUNTIME_DIR=/run/text WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 LIBGL_ALWAYS_SOFTWARE=1 cage -s -- /root/text.sh | tee "$W/text"; grep -qF '{"wert": "[1,2]"}' "$W/text" && grep -qF '{"wert": false}' "$W/text"; }
pruefe "Browser gibt Texte zurueck" texte
rm -f "$R/root/text.sh"
# live picture: the page of the tracker reads the stream itself, WebKit needs the relay in bild.py for it
cp tests/strom_probe.py "$R/root/strom.py"
strom() { im timeout 60 env XDG_RUNTIME_DIR=/run/text WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 LIBGL_ALWAYS_SOFTWARE=1 cage -s -- python3 /root/strom.py | tee "$W/strom"; grep -q "STROM OK" "$W/strom"; }
pruefe "Live-Bild kommt im Browser an" strom
rm -f "$R/root/strom.py"
pruefe "Debug-Modus einschalten" hat debug ok '{"an": true}'
bericht() { api bericht > "$W/bericht"; wc -c "$W/bericht"; grep -q "===== Log" "$W/bericht" && grep -q "Debug mode on" "$W/bericht" && ! grep -qE "probe-passwort|geheim\b|4711" "$W/bericht"; }
pruefe "Fehlerbericht ohne Passwoerter" bericht
im_terminal() { im digihub-midi --report | grep -q "===== Log" && im digihub-midi --debug off | grep -q "Debug mode off"; }
pruefe "Fehlerbericht im Terminal" im_terminal
pruefe "Hotspot ausschalten" hat fertig ok
sleep 6
pruefe "Hotspot ist aus" hotspot_aus

# another program takes port 80 and 443
im systemctl stop digihub-box; sleep 1
for p in 80 443; do im systemd-run -q --unit=fremd$p /usr/bin/python3 -m http.server $p; done; sleep 2
im systemctl start digihub-box
pruefe "Port 80 belegt: Seite auf 8080" bis 40 sh -c "curl -s -m 5 http://10.77.0.2:8080/ | grep -q 'DigiHub Midi'"
pruefe "Port 443 belegt: https auf 8443" bis 20 sh -c "curl -sk -m 5 https://10.77.0.2:8443/ | grep -q 'DigiHub Midi'"
belegt() { im digihub-midi --qr | tee /dev/stderr | grep -q "8080"; }
pruefe "Terminal nennt den anderen Port" belegt
wer_ist_es() { im ss -Hltnp 'sport = :80' | grep -q python3; }
pruefe "belegendes Programm wird gefunden" wer_ist_es
im systemctl stop fremd80 fremd443
sed -i 's/^WEB_PORT=.*/WEB_PORT=8090/' "$R/etc/digihub-midi.conf"; im systemctl restart digihub-box
pruefe "Port aus der Einstellungsdatei" bis 30 sh -c "curl -s -m 5 http://10.77.0.2:8090/ | grep -q 'DigiHub Midi'"
sed -i 's/^WEB_PORT=.*/WEB_PORT=80/' "$R/etc/digihub-midi.conf"; im systemctl restart digihub-box
pruefe "wieder auf Port 80" bis 30 sh -c "curl -s -m 5 http://10.77.0.2/ | grep -q 'DigiHub Midi'"

# WLAN: das zweite Funkgeraet wird zum Router
allein; ip netns exec handy ip addr flush dev "$H"
printf 'interface=%s\nssid=Saal: Nord\nhw_mode=g\nchannel=1\nwpa=2\nwpa_key_mgmt=WPA-PSK\nrsn_pairwise=CCMP\nwpa_passphrase=richtig-123\n' "$H" > "$W/ap.conf"
ip netns exec handy hostapd -B "$W/ap.conf" | tail -3
ip netns exec handy ip addr add 10.88.0.1/24 dev "$H"
ip netns exec handy dnsmasq --conf-file=/dev/null --port=0 --interface="$H" --dhcp-range=10.88.0.10,10.88.0.20 --pid-file= --dhcp-leasefile="$W/leases"
apil() { curl -s -m 60 -b "$W/lan" -c "$W/lan" -H 'X-DigiHub: 1' -d "${2:-{\}}" "http://10.77.0.2/api/$1"; }
hatl() { apil "$1" "${3:-}" | grep -q "$2"; }
pruefe "im LAN anmelden" hatl anmelden ok '{"passwort": "probe-passwort"}'
pruefe "WLAN wird gefunden" bis 5 hatl suchen 'Saal: Nord'
pruefe "falsches WLAN-Passwort angenommen" hatl wlan ok '{"ssid": "Saal: Nord", "passwort": "falsch-123", "land": "DE"}'
pruefe "falsches WLAN-Passwort gemeldet" bis 80 hatl stand '"fehler": "Saal: Nord"' || log
pruefe "WLAN verbinden" hatl wlan ok '{"ssid": "Saal: Nord", "passwort": "richtig-123", "land": "DE"}'
pruefe "im WLAN mit Adresse" bis 60 hatl stand '"wlan": "10.88.0' || { apil stand; log; }
# import the update file on the page, with the real program and the real installation
U=$(ls "$(dirname "$1")"/*_raspberry-pi_update.bin)
fw() { curl -s -m 100 -b "$W/lan" -H 'X-DigiHub: 1' -H 'Content-Type: application/octet-stream' --data-binary "@$1" http://10.77.0.2/api/firmware | tee /dev/stderr; }
kennung() { curl -s -m 5 -H 'X-DigiHub: 1' -d '{}' http://10.77.0.2/api/start | grep -o '"start": "[0-9a-f]*"'; }
head -c 5000000 "$U" > "$W/halb.bin"
halb() { fw "$W/halb.bin" | grep -q fw_kaputt; }
pruefe "Firmware: halbe Datei wird abgelehnt" halb
printf 'alt' > "$R/opt/digihub-pult/alt"; VOR=$(kennung)
ganz() { fw "$U" | grep -q '"ok": true'; }
pruefe "Firmware: Update-Datei wird angenommen" ganz
neu_da() { local k; k=$(kennung) && [ -n "$k" ] && [ "$k" != "$VOR" ] && [ ! -e "$R/opt/digihub-pult/alt" ]; }
pruefe "Firmware: neu installiert und neu gestartet" bis 60 neu_da || { cat "$R/run/digihub-update.log"; im cat /run/digihub-update.log; }
pruefe "Firmware: Installation ist fertig" bis 30 sh -c '! systemctl -q -M probe is-active digihub-update'
im cat /run/digihub-update.log | tail -5
pruefe "Firmware: nichts bleibt liegen" test ! -e "$R/var/lib/digihub-box/firmware"
pruefe "Firmware: Passwort gilt noch" hatl anmelden ok '{"passwort": "probe-passwort"}'
pruefe "Firmware: Einstellungen und WLAN sind noch da" bis 60 hatl stand '"ip": "10.77.0.1".*"wlan": "10.88.0'
sleep 45                                               # jetzt laeuft es laenger als eine Minute
pruefe "langer Start zaehlt nicht" sh -c "! test -e $R/var/lib/digihub-box/starts"

# dreimal kurz neu starten
allein; ip netns exec handy ip addr flush dev "$H"
for n in 1 2 3; do
    machinectl terminate probe; sleep 4                # wie Strom weg
    P[0]=$(ls /sys/class/ieee80211 | head -1)
    starten
    [ $n = 3 ] || sleep 12
done
bis 170 hoch
pruefe "fester Benutzer auch nach mehreren Starts" anmeldung probe-passwort; grep -E ":/bin/bash$" "$R/etc/passwd"
pruefe "dreimal gezaehlt" bis 20 sh -c "grep -qx 3 $R/var/lib/digihub-box/starts"
pruefe "Rettung: Hotspot wieder mit dem Startpasswort" bis 15 handy_an digihub-setup || log
rm -f "$K"
pruefe "Rettung: neues Passwort" hat passwort ok '{"passwort": "zweites-passwort"}'
pruefe "Rettung: Einstellungen sind noch da" hat stand '"ip": "10.77.0.1"'
neu_im_terminal() { printf 'drittes-passwort\ndrittes-passwort\n' | im digihub-midi --reset-password | tee /dev/stderr | grep -q '^Done'; }
pruefe "Passwort im Terminal zuruecksetzen" neu_im_terminal
rm -f "$K"                                                 # das Handy meldet sich ganz neu an
pruefe "Hotspot nimmt das neue Passwort" bis 15 handy_an drittes-passwort || log
pruefe "altes Passwort gilt nicht mehr" hat anmelden passwort_falsch '{"passwort": "zweites-passwort"}'
pruefe "auch das Startpasswort oeffnet nichts" hat start '"offen": false'
pruefe "neues Passwort gilt auf der Seite" hat anmelden '"ok": true' '{"passwort": "drittes-passwort"}'
pruefe "SSH hat das neue Passwort aus dem Terminal" bis 20 anmeldung drittes-passwort
pruefe "Einstellungen sind nach dem Zuruecksetzen noch da" hat stand '"ip": "10.77.0.1"'
log 40
machinectl terminate probe; kill $TRACKER; sleep 3
umount -R "$R"; losetup -d "$LOOP"
exit $SCHLECHT
