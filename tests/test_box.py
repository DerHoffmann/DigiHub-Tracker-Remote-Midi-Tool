"""Weboberflaeche des Raspberry-Pi-Images: echtes HTTP, aber nmcli und iw sind nachgestellt.   python tests/test_box.py"""
import http.client
import ipaddress
import io
import json
import logging
import os
import socket
import ssl
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pult import ansicht, anzeige, box, einrichten, konfig, web  # noqa: E402

QR = (('http://10.42.0.1', 21, '5871ac98a18da2f9'), ('http://192.168.178.100:8080', 25, '949e8933cfbab260'), ('WIFI:T:WPA;S:DigiHub-Midi-AB12;P:digihub-setup;;', 29, '6b550347ced16350'))
GUT = '{"ip": "10.0.0.7", "port": 8101, "schluessel": "geheim-1", "name": "Saal"}'


def lesen(datei):
    with open(datei, "rb") as f:
        return f.read()


class Funk:
    """Verhaelt sich wie nmcli und iw auf einem Pi mit einem WLAN-Chip"""

    def __init__(self):
        self.lan, self.an, self.profile, self.richtig, self.gast, self.rufe = False, "", {}, "richtig-1", False, []

    def __call__(self, *a, zeit=0):
        self.rufe.append(a)
        if a[0] == "iw":
            return 0, "Station aa:bb" if self.gast and "station" in a else ""
        if a[0] != "nmcli":
            return 0, ""
        a = a[1:]
        if a[-1] == "dev":
            return 0, f"eth0:ethernet:{'connected' if self.lan else 'unavailable'}:LAN\nwlan0:wifi:{'connected' if self.an else 'disconnected'}:{self.an}\nlo:loopback:unmanaged:\n"
        if "list" in a:
            return (1, "busy") if self.an == box.HOTSPOT else (0, "Saal\\: Nord:80:WPA2\nSaal\\: Nord:40:WPA2\nFirma:70:WPA2 802.1X\nGast:20:\nNeu:30:WPA3\n:90:WPA2\n")
        if a[:2] == ("con", "add"):
            self.profile[a[a.index("con-name") + 1]] = a
            return 0, ""
        name = next((x for x in a if x in (box.HOTSPOT, box.WLAN, box.WLAN_NEU)), "")
        if "delete" in a:
            if self.an == name:
                self.an = ""
            return (0, "") if self.profile.pop(name, None) else (10, "unknown")
        if "modify" in a:
            self.profile[box.WLAN] = self.profile.pop(name)
            self.an = box.WLAN
        elif "up" in a:
            p = self.profile.get(name, ())
            if not p or name != box.HOTSPOT and "802-11-wireless-security.psk" in p and self.richtig not in p:
                return 4, "Secrets were required"
            self.an = name
        elif "down" in a:
            if self.an != name:
                return 10, "not an active connection"
            self.an = "" if self.an == name else self.an
        elif "show" in a and name:
            return (0, "Saal: Nord") if name in self.profile else (10, "")
        elif "IP4.ADDRESS" in a:
            return 0, "192.168.1.50/24\n"
        return 0, ""


class BoxTest(unittest.TestCase):
    def setUp(self):
        d = self.d = tempfile.mkdtemp(prefix="dh_box_")
        for p in (mock.patch.dict(os.environ, {"DIGIHUB_PULT_ORDNER": os.path.join(d, "pult")}), mock.patch.multiple(box, ORDNER=d, STARTS=os.path.join(d, "starts"),
                  STARTS_JETZT=os.path.join(d, "jetzt"), STAND=os.path.join(d, "stand.json")), mock.patch.object(einrichten, "_systemctl"),
                  mock.patch.multiple(web, CONF=os.path.join(d, "midi.conf"), LAUF=os.path.join(d, "web")), mock.patch.object(box.time, "sleep"), mock.patch.object(box, "aktiv", return_value=False)):
            p.start()
            self.addCleanup(p.stop)
        self.funk, self.keks = Funk(), ""
        self.neu_starten()

    def neu_starten(self, starts=1):
        with open(box.STARTS_JETZT, "w", encoding="ascii") as f:
            f.write(str(starts))
        self.netz = box.Netz(box.Ablage(), self.funk)
        self.box = box.Box(self.netz.ablage, self.netz)
        s = box.Server(self.box, ("127.0.0.1", 0))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.port = s.server_address[1]

    def http(self, art, pfad, d=None, **kopf):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(c.close)
        c.request(art, pfad, None if d is None else json.dumps(d), {"X-DigiHub": "1", "Cookie": self.keks, **{k.replace("_", "-"): v for k, v in kopf.items()}})
        r = c.getresponse()
        return r, r.read()

    def api(self, was, d=None, status=200, **kopf):
        r, roh = self.http("POST", "/api/" + was, d or {}, **kopf)
        self.assertEqual(r.status, status, roh)
        if r.getheader("Set-Cookie"):
            self.assertIn("HttpOnly", r.getheader("Set-Cookie"))
            self.keks = r.getheader("Set-Cookie").split(";")[0]
        return json.loads(roh) if status == 200 else None

    def einrichten(self):
        self.assertEqual(self.api("passwort", {"passwort": "mein-passwort"}), {"ok": True})
        self.assertEqual(self.api("tracker", {"datei": GUT}), {"ok": True})

    def spaeter(self, s):
        return mock.patch.object(box.time, "monotonic", return_value=time.monotonic() + s)

    def psk(self):
        p = self.funk.profile[box.HOTSPOT]
        return p[p.index("802-11-wireless-security.psk") + 1]

    # ---------------------------------------------------- Weboberflaeche
    def test_ohne_anmeldung_geht_nichts(self):
        self.assertEqual(self.api("start"), {"angemeldet": False, "offen": True, "neu": True, "sprache": "", "start": box.START})
        for was in ("stand", "tracker", "wlan", "suchen", "neustart", "fertig", "update", "update_suchen", "wlan_vergessen", "display"):
            self.api(was, status=401)
        self.einrichten()
        self.keks = ""
        self.assertEqual(self.api("start"), {"angemeldet": False, "offen": False, "neu": False, "sprache": "", "start": box.START})
        self.api("passwort", {"passwort": "fremder-versuch"}, status=401)
        self.assertEqual(self.api("anmelden", {"passwort": "falsch-falsch"}), {"fehler": "passwort_falsch"})
        self.assertEqual(self.api("anmelden", {"passwort": "mein-passwort"}), {"ok": True})
        self.assertTrue(self.api("start")["angemeldet"])
        for _ in range(5):
            self.api("anmelden", {"passwort": "x"})
        self.assertEqual(self.api("anmelden", {"passwort": "mein-passwort"}), {"fehler": "warten"})

    def test_fremde_seiten_und_netze(self):
        self.api("start", status=403, X_DigiHub="")
        self.api("start", status=403, Host="boese.example")
        for h in ("digihub-midi.local", "digihub-midi-2.local", "192.168.1.50", "10.42.0.1:80"):
            self.api("start", Host=h)
        with mock.patch.object(box.Anfrage, "client", return_value=None):
            self.api("start", status=403)
            self.assertEqual(self.http("GET", "/")[0].status, 403)

    def test_https(self):
        crt, key = box.zertifikat()
        vorher = lesen(key)
        self.assertEqual((box.zertifikat(), lesen(key)), ((crt, key), vorher))        # bleibt nach einem Neustart gleich
        s = box.ServerTls(self.box, (crt, key), ("127.0.0.1", 0))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        tls = ssl.create_default_context(cafile=crt)
        tls.check_hostname = False
        port = s.server_address[1]
        stumm = socket.create_connection(("127.0.0.1", port))                                     # schickt nichts und haelt niemanden auf
        self.addCleanup(stumm.close)

        def hin(name):
            return tls.wrap_socket(socket.create_connection(("127.0.0.1", port), timeout=10), server_hostname=name)
        c = http.client.HTTPSConnection("127.0.0.1", port, timeout=10, context=tls)
        self.addCleanup(c.close)
        c.request("GET", "/")
        self.assertIn(b"<!doctype html>", c.getresponse().read())
        c.request("POST", "/api/passwort", json.dumps({"passwort": "mein-passwort"}), {"X-DigiHub": "1"})
        r = c.getresponse()
        self.assertEqual((r.status, json.loads(r.read())), (200, {"ok": True}))
        self.keks = r.getheader("Set-Cookie").split(";")[0]
        self.assertTrue(self.api("start")["angemeldet"])                                          # dieselbe Anmeldung gilt auf Port 80
        tls.check_hostname = True
        hin("digihub-midi.local").close()
        with self.assertRaises(ssl.SSLError):
            hin("www.example.com")
        with open(crt, "w") as f:
            f.write("kaputt")
        box.zertifikat()
        self.assertNotEqual(lesen(key), vorher)

    def test_code_scannen_laedt_nur_eigenes(self):
        r, roh = self.http("GET", "/jsqr.js")
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "text/javascript; charset=utf-8"))
        self.assertIn(b"jsQR", roh)
        self.assertIn("script-src 'unsafe-inline' 'self'; img-src blob:", self.http("GET", "/")[0].getheader("Content-Security-Policy"))
        self.api("passwort", {"passwort": "mein-passwort"})
        self.assertEqual(self.api("tracker", {"datei": json.dumps(json.loads(GUT), separators=(",", ":")), "midi": ""}), {"ok": True})      # so steht es im Code

    def test_seite_und_automatisch_oeffnen(self):
        r, roh = self.http("GET", "/")
        self.assertEqual((r.status, b"<!doctype html>" in roh), (200, True))
        self.assertEqual(self.http("GET", "/../box.py")[0].status, 404)
        with mock.patch.object(box.Anfrage, "client", return_value=ipaddress.ip_address("10.42.0.20")):       # am Hotspot
            for host, pfad in (("captive.apple.com", "/hotspot-detect.html"), ("connectivitycheck.gstatic.com", "/generate_204"), ("captive.apple.com", "/")):
                r = self.http("GET", pfad, Host=host)[0]
                self.assertEqual((r.status, r.getheader("Location")), (302, "http://10.42.0.1/"))

    def test_passwort_regeln(self):
        for pw, f in (("kurz", "passwort_form"), ("x" * 64, "passwort_form"), ("schön-lang", "passwort_form"), (box.STARTPASSWORT, "passwort_start")):
            self.assertEqual(self.api("passwort", {"passwort": pw}), {"fehler": f})

    def test_passwort_im_terminal(self):
        self.einrichten()
        self.box.ablage.setzen(land="AT")
        rufe, fragen = [], lambda *a: mock.Mock(side_effect=a)

        def lauf(*a):
            rufe.append(a[:2] + a[-1:])
            return 0, ""
        for a in (("kurz",), ("mit-ümlaut-drin",), (box.STARTPASSWORT,), ("neues-passwort", "anderes-passwort")):
            self.assertTrue(box.passwort_im_terminal(fragen(*a), lauf))
        self.assertEqual((rufe, box.Ablage().d["passwort"]), ([], "mein-passwort"))              # nichts angefasst
        self.neu_starten(starts=3)
        self.assertEqual(box.passwort_im_terminal(fragen("neues-passwort", "neues-passwort"), lauf), "")
        self.assertEqual(rufe, [("systemctl", "stop", "digihub-box"), ("nmcli", "con", box.HOTSPOT), ("systemctl", "start", "digihub-box")])
        self.assertFalse(os.path.exists(box.STARTS_JETZT))
        self.assertFalse(box.Netz(box.Ablage(), self.funk).rettung)
        self.neu_starten()
        self.assertEqual(self.box.ablage.land, "AT")                                             # alles andere bleibt
        self.keks = ""
        self.api("stand", status=401)
        self.assertEqual(self.api("anmelden", {"passwort": "mein-passwort"}), {"fehler": "passwort_falsch"})
        self.assertEqual(self.api("anmelden", {"passwort": "neues-passwort"}), {"ok": True})
        self.assertEqual(self.api("stand")["ip"], json.loads(GUT)["ip"])
        self.assertIn("did not start", box.passwort_im_terminal(fragen("neues-passwort", "neues-passwort"), lambda *a: (1, "")))

    def test_tracker(self):
        self.einrichten()
        einrichten._systemctl.assert_called_with("restart", "digihub-pult")
        self.assertEqual(konfig.laden(), {"profil": 1, "ip": "10.0.0.7", "port": 8101, "midi": "", "schluessel": "geheim-1"})
        with open(box.STAND, "w", encoding="utf-8") as f:
            json.dump({"zustand": "verbunden"}, f)
        r, roh = self.http("POST", "/api/stand", {})
        self.assertNotIn(b"geheim-1", roh)                                          # der Schluessel geht nie an die Seite
        self.assertEqual((json.loads(roh)["hat_schluessel"], json.loads(roh)["pult"]), (True, {"zustand": "verbunden"}))
        self.api("tracker", {"ip": "10.0.0.8", "port": "8100", "schluessel": "", "midi": "APC"})
        self.assertEqual(konfig.laden(), {"profil": 1, "ip": "10.0.0.8", "port": 8100, "midi": "APC", "schluessel": "geheim-1"})
        for d, f in (({"datei": "{"}, "datei"), ({"datei": "[]"}, "datei"), ({"ip": "http://x", "port": 1}, "ip"), ({"ip": "a", "port": "x"}, "port")):
            self.assertEqual(self.api("tracker", d), {"fehler": f})

    def test_sprache(self):
        self.api("sprache", {"wahl": "en"}, status=401)
        self.einrichten()
        self.assertEqual(self.api("start")["sprache"], "")
        self.assertEqual(self.api("sprache", {"wahl": "en", "browser": "de"}), {"ok": True})
        self.assertEqual((self.api("start")["sprache"], self.box.anzeige()[2], konfig.deutsch_ohne_fenster()), ("en", False, False))
        self.assertEqual(self.api("sprache", {"wahl": "", "browser": "de"}), {"ok": True})
        self.assertTrue(konfig.deutsch_ohne_fenster())
        self.assertEqual(self.api("sprache", {"wahl": "fr"}), {"fehler": "speichern"})

    def test_profil(self):
        self.api("profil", {"profil": 2}, status=401)
        self.einrichten()
        einrichten._systemctl.reset_mock()
        self.assertEqual(self.api("profil", {"profil": 1}), {"ok": True})
        einrichten._systemctl.assert_not_called()                                    # schon gewaehlt: nicht unterbrechen
        self.assertEqual(self.api("profil", {"profil": 2}), {"ok": True})
        einrichten._systemctl.assert_called_once_with("restart", "digihub-pult")
        s = self.api("stand")
        self.assertEqual((s["profil"], s["titel"], s["ip"], s["hat_schluessel"]), (2, ["10.0.0.7", ""], "", False))
        self.assertEqual(self.api("tracker", {"ip": "10.0.0.9", "port": 8100, "schluessel": ""}), {"fehler": "schluessel"})      # nie der von Profil 1
        self.assertEqual(self.api("tracker", {"datei": GUT.replace("geheim-1", "geheim-2")}), {"ok": True})
        self.assertEqual((konfig.laden(1)["schluessel"], konfig.laden(2)["schluessel"]), ("geheim-1", "geheim-2"))
        for falsch in (0, 3, "2", True, None):
            self.assertEqual(self.api("profil", {"profil": falsch}), {"fehler": "speichern"})

    # ---------------------------------------------------- Firmware
    def paket(self, *mehr, ohne="", art="w:gz"):
        puffer, o = io.BytesIO(), box.PROGRAMM + "_1.18/"
        with tarfile.open(fileobj=puffer, mode=art) as t:
            for name in (o + box.PROGRAMM, o + "install.sh", o + "digihub-pult.service", o + "box/einbau.sh", *mehr):
                m = name if isinstance(name, tarfile.TarInfo) else tarfile.TarInfo(name)
                if m.name != o + ohne:
                    m.size = 3 if m.isfile() else 0
                    t.addfile(m, io.BytesIO(b"abc") if m.isfile() else None)
        return puffer.getvalue()

    def import_(self, roh, laenge=None, status=200, **kopf):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(c.close)
        c.putrequest("POST", "/api/firmware")
        for k, v in {"X-DigiHub": "1", "Cookie": self.keks, "Content-Length": str(laenge or len(roh)), **kopf}.items():
            c.putheader(k, v)
        c.endheaders()
        c.send(roh)
        if laenge:
            c.sock.shutdown(socket.SHUT_WR)                      # mittendrin abgebrochen
        r = c.getresponse()
        self.assertEqual(r.status, status)
        return json.loads(r.read()) if status == 200 else None

    def test_firmware_importieren(self):
        gut, rufe, ordner = self.paket(), [], os.path.join(self.d, "firmware")
        antwort = {"--version": (0, "1.18\n"), "systemd-run": (0, "")}

        def lauf(*a, **k):
            rufe.append(a)
            return next(v for n, v in antwort.items() if n in a)
        with mock.patch.object(box, "ausfuehren", side_effect=lauf):
            self.import_(gut, status=401)
            self.einrichten()
            self.import_(gut, status=403, **{"X-DigiHub": "0"})
            with mock.patch.object(box, "MAX_FIRMWARE", 10):
                self.import_(gut, status=413)
            link = tarfile.TarInfo(box.PROGRAMM + "_1.18/link")
            link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
            schlecht = [(b"\xfd7zXZ\0" + b"x" * 99, "fw_img"), (b"PK" * 50, "fw_fremd"), (gut[:len(gut) // 2], "fw_kaputt"), (gut[:20] + b"\xff" * 40, "fw_kaputt"), (self.paket(ohne="install.sh"), "fw_fremd"),
                        (self.paket(ohne=box.PROGRAMM), "fw_fremd"), (self.paket(box.PROGRAMM + "_1.18/../../boese"), "fw_fremd"), (self.paket("/etc/boese"), "fw_fremd"), (self.paket(link), "fw_fremd")]
            for roh, fehler in schlecht:
                self.assertEqual((self.import_(roh), os.path.exists(ordner)), ({"fehler": fehler}, False), fehler)
            self.assertEqual(self.import_(gut[:50], laenge=len(gut)), {"fehler": "fw_kaputt"})
            with mock.patch.object(box, "MAX_ENTPACKT", 5):
                self.assertEqual(self.import_(gut), {"fehler": "fw_fremd"})
            self.assertEqual(rufe, [])                                               # bis hier wurde nichts ausgefuehrt
            antwort["--version"] = (1, "Exec format error")                          # Paket fuer einen anderen Prozessor
            self.assertEqual(self.import_(gut), {"fehler": "fw_geraet"})
            self.assertFalse(any("systemd-run" in a for a in rufe))
            antwort["--version"] = (0, "1.18\n")
            self.assertEqual(self.import_(gut), {"ok": True, "version": "1.18"})
            self.assertEqual((rufe[-1][0], rufe[-1][1], rufe[-1][-1]), ("systemd-run", "--unit=digihub-update", ordner))
            self.assertTrue(os.path.isfile(os.path.join(ordner, "paket", "box", "einbau.sh")))
            with mock.patch.object(box, "aktiv", return_value=True):                 # laeuft schon: dessen Dateien bleiben
                self.assertEqual(self.import_(gut), {"fehler": "taetig"})
            self.assertTrue(os.path.isdir(ordner))
            antwort["systemd-run"] = (1, "")
            self.assertEqual((self.import_(gut), os.path.exists(ordner)), ({"fehler": "update"}, False))

    def test_raum_am_hdmi(self):
        self.api("schirm", {"an": True, "pin": "4711"}, status=401)
        self.einrichten()
        rufe, da = [], mock.patch.object(box, "schirm_da", return_value=True)
        with da as schirm_da, mock.patch.object(box, "ausfuehren", side_effect=lambda *a, **k: rufe.append(a) or (0, "")), \
                mock.patch.object(ansicht, "STAND", os.path.join(self.d, "schirm.json")):
            self.assertEqual(self.api("stand")["schirm"], {"an": False, "bedienen": False, "skala": 100, "skalen": list(konfig.SKALA), "guete": 0, "gueten": list(konfig.GUETE), "hat_pin": False, "zustand": "", "raum": "", "bild": "", "bilder": []})
            self.assertEqual(self.api("schirm", {"an": True}), {"fehler": "pin_fehlt"})
            self.assertEqual(self.api("schirm", {"an": True, "pin": "12"}), {"fehler": "pin"})
            self.assertEqual((rufe, konfig.ansicht()["an"]), ([], False))
            self.assertEqual(self.api("schirm", {"an": True, "pin": "4711"}), {"ok": True})
            self.assertEqual(rufe, [("timedatectl", "set-timezone", "Europe/Berlin"), ("systemctl", "enable", "--now", "digihub-schirm")])
            rufe.clear()
            self.assertEqual(self.api("stand")["schirm"]["zustand"], "start")
            with open(ansicht.STAND, "w", encoding="utf-8") as f:
                json.dump({"zustand": "laeuft", "raum": "Saal", "bilder": ["Bühne", "Kanzel"]}, f)
            r, roh = self.http("POST", "/api/stand", {})
            self.assertNotIn(b"4711", roh)                                          # die PIN geht nie an die Seite
            self.assertEqual(json.loads(roh)["schirm"], {"an": True, "bedienen": False, "skala": 100, "skalen": list(konfig.SKALA), "guete": 0, "gueten": list(konfig.GUETE), "hat_pin": True, "zustand": "laeuft", "raum": "Saal", "bild": "", "bilder": ["Bühne", "Kanzel"]})
            self.assertEqual(self.api("schirm", {"bedienen": True}), {"ok": True})
            self.assertEqual((rufe, konfig.ansicht()), ([], {"an": True, "schirm": None, "bedienen": True, "skala": 100, "guete": 0, "bild": {}}))
            self.assertEqual(self.api("schirm", {"bild": "Kanzel"}), {"ok": True})
            self.api("schirm", {"bild": 5})
            self.api("schirm", {"skala": 125})
            self.api("schirm", {"skala": 126})
            self.api("schirm", {"guete": 480})
            self.api("schirm", {"guete": 481})
            self.assertEqual(self.api("stand")["schirm"]["guete"], 480)
            self.assertEqual((rufe, self.api("stand")["schirm"]["skala"]), ([], 125))
            self.assertEqual((rufe, self.api("stand")["schirm"]["bild"], konfig.ansicht()["bedienen"]), ([], "Kanzel", True))       # laeuft weiter, nichts startet neu
            self.api("profil", {"profil": 2})
            self.assertEqual(self.api("stand")["schirm"]["bild"], "")                    # anderer Raum, andere Kameras
            self.api("profil", {"profil": 1})
            self.assertEqual(self.api("stand")["schirm"]["bild"], "Kanzel")
            rufe.clear()
            self.api("schirm", {"an": False})
            self.assertEqual(rufe.pop(), ("systemctl", "disable", "--now", "digihub-schirm"))
            schirm_da.return_value = False                                          # aelteres Image: Pakete nachladen
            self.api("schirm", {"an": True})
            self.assertEqual((rufe[-1][0], rufe[-1][-2:]), ("systemd-run", ("/usr/local/lib/digihub-box/schirm.sh", "--start")))
            self.assertEqual(self.api("stand")["schirm"]["zustand"], "einbau_fehlt")

    def test_ssh(self):
        """Nie mit dem Startpasswort, und auf Geraeten nur mit Update erst nach dem Einschalten"""
        rufe, worte = [], []
        da = os.path.join(self.d, "ab_werk")
        regeln = os.path.join(self.d, "regeln")
        with mock.patch.multiple(box, SSH_AB_WERK=da, SSH_REGELN=regeln, kennwort_setzen=lambda *a: worte.append(a) or "", ausfuehren=lambda *a, **k: rufe.append(a) or (0, "")):
            self.api("ssh", {"an": True}, status=401)
            self.einrichten()
            self.assertEqual((self.api("stand")["ssh"], worte), (False, []))
            self.assertEqual(self.api("ssh", {"an": True}), {"ok": True})
            self.assertEqual((worte, rufe), ([("digihub", "mein-passwort")], [("ssh-keygen", "-A"), ("systemctl", "enable", "ssh"), ("systemctl", "restart", "ssh")]))
            self.assertIn(b"PermitRootLogin no", lesen(regeln))
            self.assertTrue(self.api("stand")["ssh"])
            self.api("passwort", {"passwort": "neues-passwort"})                       # gilt gleich auch fuer SSH
            self.assertEqual(worte[-1], ("digihub", "neues-passwort"))
            self.api("ssh", {"an": False})
            self.assertEqual((rufe[-1], self.api("stand")["ssh"]), (("systemctl", "disable", "--now", "ssh"), False))
            worte.clear()
            self.api("passwort", {"passwort": "drittes-passwort"})
            self.assertEqual(worte, [])
            self.box.ablage.d = {}                                                    # neues Image
            open(da, "w").close()
            self.box.ssh_abgleichen()
            self.assertEqual((self.api("start")["offen"], worte), (True, []))
            self.api("passwort", {"passwort": "mein-passwort"})
            self.assertEqual((worte, self.api("stand")["ssh"]), ([("digihub", "mein-passwort")], True))
            self.assertEqual(box.passwort_im_terminal(mock.Mock(return_value="terminal-passwort"), lambda *a: (0, "")), "")
            self.neu_starten()
            self.box.ssh_abgleichen()
            self.box.ssh_abgleichen()                                                  # nur einmal
            self.assertEqual(worte[1:], [("digihub", "terminal-passwort")])
            with mock.patch.object(box, "kennwort_setzen", return_value="kaputt"), self.assertLogs(level="WARNING"):
                self.keks = ""
                self.api("anmelden", {"passwort": "terminal-passwort"})
                self.assertEqual(self.api("ssh", {"an": True}), {"fehler": "ssh"})

    def test_debug_und_bericht(self):
        wurzel = logging.getLogger()
        self.addCleanup(wurzel.setLevel, wurzel.level)
        self.api("bericht", status=401)
        self.api("debug", {"an": True}, status=401)
        self.einrichten()
        self.assertEqual(self.api("debug", {"an": True}), {"ok": True})
        self.assertEqual((self.api("stand")["debug"], wurzel.level), (True, logging.DEBUG))
        self.api("debug", {"an": False})
        self.assertEqual((self.api("stand")["debug"], wurzel.level), (False, logging.INFO))
        with mock.patch.object(box, "ausfuehren", side_effect=lambda *a, **k: (0, f"{a[0]}: mein-passwort geheim-1")):
            r = self.api("bericht")
        self.assertRegex(r["name"], r"^DigiHub-Midi-debug_.*\.txt$")
        self.assertIn("journalctl: *** ***", r["text"])
        for g in ("mein-passwort", "geheim-1"):
            self.assertNotIn(g, r["text"])

    def test_einmal_neu_starten_nach_dem_einrichten(self):
        def verbunden(z):
            with open(box.STAND, "w", encoding="utf-8") as f:
                json.dump({"zustand": z}, f)
        self.api("passwort", {"passwort": "mein-passwort"})
        verbunden("verbunden")
        self.assertFalse(self.api("stand")["abschluss"])                              # noch kein Tracker eingetragen
        self.api("tracker", {"datei": GUT})
        verbunden("getrennt")
        self.assertFalse(self.api("stand")["abschluss"])
        verbunden("verbunden")
        self.assertTrue(self.api("stand")["abschluss"])
        with mock.patch.object(box.threading, "Timer") as uhr:
            self.assertEqual(self.api("neustart"), {"ok": True})
        uhr.return_value.start.assert_called_once()
        self.neu_starten()
        self.keks = ""
        self.api("anmelden", {"passwort": "mein-passwort"})
        self.assertFalse(self.api("stand")["abschluss"])

    # ---------------------------------------------------- Hotspot
    def test_erster_start_und_wlan(self):
        self.netz.schritt()
        self.assertEqual((self.funk.an, self.psk()), (box.HOTSPOT, box.STARTPASSWORT))
        self.assertEqual([(n["ssid"], n["art"]) for n in self.netz.liste], [("Saal: Nord", "psk"), ("Firma", "firma"), ("Neu", "sae"), ("Gast", "offen")])
        self.einrichten()
        for d, f in (({"ssid": ""}, "ssid"), ({"ssid": "Firma", "passwort": "x" * 9}, "wlan_art"), ({"ssid": "Saal: Nord", "passwort": "kurz"}, "wlan_passwort")):
            self.assertEqual(self.api("wlan", d), {"fehler": f})
        self.assertFalse(self.netz.verbinden("Saal: Nord", "falsch-falsch", "DE"))                     # Hotspot kommt zurueck, jetzt mit eigenem Passwort
        self.assertEqual((self.funk.an, self.netz.fehler, self.psk()), (box.HOTSPOT, "Saal: Nord", "mein-passwort"))
        self.assertTrue(self.netz.verbinden("Saal: Nord", "richtig-1", "AT"))
        self.assertEqual((self.funk.an, self.netz.fehler, self.netz.ablage.land), (box.WLAN, "", "AT"))
        self.assertNotIn(box.WLAN_NEU, self.funk.profile)
        with self.spaeter(100):
            self.netz.schritt()
        self.assertEqual(self.funk.an, box.WLAN)
        self.assertFalse(self.netz.verbinden("Gast 2", "falsch-falsch", "DE"))                         # das alte WLAN bleibt
        self.assertEqual(self.funk.an, box.WLAN)

    def test_neustart_der_seite_bei_laufendem_hotspot(self):
        """Update oder anderer Port: der Hotspot laeuft im NetworkManager weiter, die Seite weiss davon nichts mehr"""
        self.netz.schritt()
        self.einrichten()
        for lan, danach in ((False, box.HOTSPOT), (True, "")):
            self.funk.an, self.funk.lan = box.HOTSPOT, lan
            self.neu_starten()
            self.netz.vorbereiten()
            self.assertEqual(self.funk.an, "")
            self.netz.schritt()
            self.assertEqual((self.funk.an, self.netz.hotspot), (danach, bool(danach)))
            self.assertTrue(self.netz.liste)                      # die Suche klappt nur ohne Hotspot

    def test_wlan_weg_und_wieder_da(self):
        self.netz.schritt()
        self.einrichten()
        self.netz.verbinden("Saal: Nord", "richtig-1", "DE")
        self.funk.an = ""
        self.netz.schritt()
        self.assertEqual(self.funk.an, "")                                          # kurze Aussetzer oeffnen nichts
        with self.spaeter(70):
            self.netz.schritt()
            self.assertEqual((self.funk.an, self.psk()), (box.HOTSPOT, "mein-passwort"))
        self.funk.gast = True
        with self.spaeter(500):
            self.netz.schritt()
            self.assertEqual(self.funk.an, box.HOTSPOT)                             # jemand ist gerade am Hotspot
            self.funk.gast = False
            self.netz.schritt()
        self.assertEqual(self.funk.an, box.WLAN)

    def test_lan(self):
        self.funk.lan = True
        self.netz.schritt()
        self.assertEqual(self.funk.an, box.HOTSPOT)                                 # noch nicht eingerichtet: beides
        self.einrichten()
        self.assertEqual(self.api("stand")["netz"]["lan"], "192.168.1.50")
        with self.spaeter(400):
            self.netz.schritt()
        self.assertEqual(self.funk.an, "")
        self.neu_starten()
        with self.spaeter(100):
            self.netz.schritt()
        self.assertEqual(self.funk.an, "")                                          # eingerichtet und im LAN: kein Hotspot
        self.funk.lan = False
        self.keks = ""
        self.api("anmelden", {"passwort": "mein-passwort"})
        self.assertEqual(self.api("fertig"), {"fehler": "kein_lan"})

    def test_dreimal_neu_starten(self):
        self.funk.lan = True
        self.einrichten()
        self.neu_starten(2)
        self.netz.schritt()
        self.assertEqual(self.funk.an, "")
        self.neu_starten(3)
        self.netz.schritt()
        self.assertEqual((self.funk.an, self.psk()), (box.HOTSPOT, box.STARTPASSWORT))
        self.keks = ""
        self.api("passwort", {"passwort": "aus-dem-lan"}, status=401)               # neues Passwort nur am Hotspot
        with mock.patch.object(box.Anfrage, "client", return_value=ipaddress.ip_address("10.42.0.20")):
            self.assertEqual(self.api("start"), {"angemeldet": False, "offen": True, "neu": False, "sprache": "", "start": box.START})
            self.assertEqual(self.api("passwort", {"passwort": "neues-passwort"}), {"ok": True})
            self.keks = ""
            self.api("passwort", {"passwort": "noch-eins-1"}, status=401)           # nur einmal
        self.assertTrue(self.netz.ablage.passwort_stimmt("neues-passwort"))
        self.assertEqual(konfig.laden()["schluessel"], "geheim-1")                  # die Einstellungen bleiben

    # ---------------------------------------------------- Display
    def test_display_zeigt_nie_das_eigene_passwort(self):
        self.netz.schritt()
        self.assertIn("PW: " + box.STARTPASSWORT, [z[1] for z in anzeige.inhalt(*self.box.anzeige())])
        self.api("passwort", {"passwort": "mein-passwort", "sprache": "en"})
        self.assertIn("PW: " + box.STARTPASSWORT, [z[1] for z in anzeige.inhalt(*self.box.anzeige())])      # er laeuft noch damit
        self.netz.hotspot_an()
        texte = [z[1] for z in anzeige.inhalt(*self.box.anzeige())]
        self.assertIn("PW: your own password", texte)
        self.assertNotIn("mein-passwort", " ".join(texte))
        self.assertEqual((self.api("display", {"typ": "x"}), self.api("display", {"typ": "sh1106"})), ({"fehler": "speichern"}, {"ok": True}))
        self.assertEqual(self.api("stand")["display"], "sh1106")

    # ---------------------------------------------------- Web-Port, Begruessung, QR-Code
    def conf(self, text):
        with open(web.CONF, "w", encoding="utf-8") as f:
            f.write(text)

    def test_ports_aus_der_datei(self):
        normal = {"http": 80, "https": 443}
        self.assertEqual(web.gewuenscht(), normal)
        for text, soll in (("WEB_PORT=8088\n", {"http": 8088, "https": 443}), ("# WEB_PORT=1\n WEB_PORT = \"81\" # x\nHTTPS_PORT=444", {"http": 81, "https": 444}),
                           ("WEB_PORT=abc\nHTTPS_PORT=70000", normal), ("WEB_PORT=0", normal), ("WEB_PORT=443", normal), ("\x00", normal)):
            self.conf(text)
            self.assertEqual(web.gewuenscht(), soll, text)
        web.speichern({"http": 8088, "https": 8444})
        self.assertEqual(web.gewuenscht(), {"http": 8088, "https": 8444})

    def test_belegter_port(self):
        besetzt = {80, 443, 8080, 8443}

        def bauen(p):
            if p in besetzt:
                raise OSError(web.errno.EADDRINUSE, "belegt")
            return f"s{p}"
        with self.assertLogs(level="WARNING"):
            self.assertEqual((web.oeffnen("http", bauen), web.oeffnen("https", bauen)), (("s8081", 8081), ("s8444", 8444)))
        self.conf("WEB_PORT=8088")
        self.assertEqual(web.oeffnen("http", bauen), ("s8088", 8088))
        besetzt = {80}
        self.conf("")
        with mock.patch.object(web.time, "sleep", side_effect=lambda s: besetzt.clear()):          # kurz nach einem Neustart: abwarten, nicht ausweichen
            self.assertEqual(web.oeffnen("http", bauen), ("s80", 80))
        with self.assertRaises(OSError):
            web.oeffnen("http", mock.Mock(side_effect=OSError(web.errno.EINVAL, "anderer Fehler")))

    def test_anderer_port_ueberall(self):
        self.box.ports = {"http": 8080, "https": 8443}
        self.einrichten()
        self.assertEqual(self.api("stand")["adresse"], "http://digihub-midi.local:8080")
        with mock.patch.object(box.Anfrage, "client", return_value=ipaddress.ip_address("10.42.0.9")):
            r, _ = self.http("GET", "/hotspot-detect.html", Host="captive.apple.com")
        self.assertEqual((r.status, r.getheader("Location")), (302, "http://10.42.0.1:8080/"))
        self.funk.lan = True
        zeilen = [z[1] for z in anzeige.inhalt(*self.box.anzeige())]
        self.assertIn("192.168.1.50:8080", zeilen)
        self.assertIn("http://10.42.0.1:8080", [z[1] for z in anzeige.inhalt({"hotspot": "x", "port": 8080}, {})])
        self.assertLessEqual(max(map(len, ("http://10.42.0.1:8080", "192.168.178.100:8080"))), 21)          # breiter ist das Display nicht

    def test_begruessung(self):
        alle = {"http": 80, "https": 443}
        qr, z = web.begruessung({"hotspot": "DigiHub-Midi-AB12"}, alle, True, "digihub-setup")
        self.assertEqual(qr, "WIFI:T:WPA;S:DigiHub-Midi-AB12;P:digihub-setup;;")
        self.assertIn("http://10.42.0.1", " ".join(z))
        self.assertEqual(web.begruessung({"hotspot": "DigiHub-Midi-AB12"}, alle)[0], "http://10.42.0.1")
        qr, z = web.begruessung({"lan": "192.168.1.50", "hotspot": "H"}, {"http": 8080, "https": 443}, False, "digihub-setup")
        self.assertEqual(qr, "http://192.168.1.50:8080")
        self.assertIn("Port 80 is used by another program, the page runs on 8080", " ".join(z))
        self.assertEqual(web.begruessung({}, alle)[0], "")
        self.assertEqual(web.DE.keys(), web.EN.keys())

    def test_begruessung_zeigt_nie_das_eigene_passwort(self):
        self.netz.schritt()
        with mock.patch.object(box, "ausfuehren") as rufe:
            self.box.gruss()
            self.box.gruss()                                          # nichts Neues: der Monitor wird nicht noch einmal gezeichnet
            rufe.assert_called_once_with("agetty", "--reload")
            self.assertIn("digihub-setup", web.lesen("motd"))
            self.api("passwort", {"passwort": "mein-passwort"})
            self.netz.hotspot_an()
            self.box.gruss()
        for name in ("motd", "issue"):
            self.assertIn("10.42.0.1", web.lesen(name))
            self.assertNotIn("mein-passwort", web.lesen(name))
            self.assertNotIn("digihub-setup", web.lesen(name))
        self.assertTrue(web.lesen("issue").isascii())                 # die Schrift am Monitor kann nicht jedes Zeichen

    def test_qr_code(self):
        """Muster einmal mit dem Leser der Einrichtungsseite (jsqr.js) geprueft, fuer alle Laengen von 1 bis 106 Zeichen"""
        import hashlib
        for text, groesse, summe in QR:
            m = web.qr_code(text)
            self.assertEqual((len(m), hashlib.sha256("".join("01"[x] for z in m for x in z).encode()).hexdigest()[:16]), (groesse, summe))
        self.assertRaises(ValueError, web.qr_code, "x" * 107)
        breit = web.qr_zeichnen(web.qr_code("x"), leerzeichen=True).split("\n")
        self.assertEqual((len(breit), {box.re.sub("\033\\[[0-9]+m", "", z) for z in breit}), (25, {" " * 50}))
        self.assertEqual({len(z) for z in web.qr_zeichnen(web.qr_code("x")).split("\n")}, {25 + len("\033[30;107m\033[0m")})

    def ports_dialog(self, *eingaben, belegt=()):
        """-> (Texte der Fragen mit Vorschlag, Hinweise)"""
        d, rest, fragen, hinweise = mock.Mock(), list(eingaben), [], []
        d.eingabe = lambda titel, text, wert: (fragen.append((text, wert)), rest.pop(0) or wert)[1]
        d.hinweis = lambda titel, text: hinweise.append(text)
        with mock.patch.object(web, "frei", side_effect=lambda p: p not in belegt), mock.patch.object(einrichten, "web_warten", side_effect=web.gewuenscht), \
                mock.patch.object(einrichten, "_systemctl", return_value=True):
            einrichten.web_ports_fragen(d, einrichten.EN, lambda *a: (0, 'LISTEN 0 511 0.0.0.0:80 0.0.0.0:* users:(("nginx",pid=7,fd=6))\n'))
        self.assertEqual(rest, [])
        return fragen, hinweise

    def test_ports_fragen(self):
        fragen, _ = self.ports_dialog("", "")
        self.assertEqual(([w for _, w in fragen], web.gewuenscht()), (["80", "443"], {"http": 80, "https": 443}))
        fragen, hinweise = self.ports_dialog("", "", belegt={80, 8080})
        self.assertIn("Port 80 is in use (by nginx). Suggestion: 8081", fragen[0][0])
        self.assertEqual(web.gewuenscht(), {"http": 8081, "https": 443})
        self.assertIn("http://digihub-midi.local:8081", hinweise[-1])
        _, hinweise = self.ports_dialog("abc", "80", "9000", "9000", "9443", belegt={80})
        self.assertEqual(web.gewuenscht(), {"http": 9000, "https": 9443})
        self.assertEqual(hinweise[0], einrichten.EN["f_port"])
        self.assertIn("Port 80 is in use", hinweise[1])
        self.assertEqual(hinweise[2], einrichten.EN["web_gleich"])
        web.ablegen("ports.json", '{"http": 9000, "https": 9443}')
        self.assertEqual([w for _, w in self.ports_dialog("", "", belegt={9000, 9443})[0]], ["9000", "9443"])          # die eigenen zaehlen nicht als belegt

    def test_display_dimmt_nach_3_minuten(self):
        netz, pult, oled = {"lan": "192.168.1.50", "wlan": "", "hotspot": ""}, {"zustand": "verbunden", "raum": "1", "geraet": "APC"}, mock.Mock()
        a = anzeige.Anzeige(lambda: (netz, pult, True, ""), lambda: "auto", lambda typ: oled)
        def nach(s):
            oled.reset_mock()
            with mock.patch.object(anzeige.time, "monotonic", return_value=1000.0 + s):
                a.schritt()
            return [c.args[0] for c in oled.dimmen.call_args_list]
        self.assertEqual([nach(0), nach(179), nach(181), nach(400)], [[], [], [True], []])
        pult["zustand"] = "getrennt"                                                # eine Stoerung macht hell und bleibt hell
        self.assertEqual([nach(401), nach(900)], [[False], []])
        pult["zustand"] = "verbunden"
        self.assertEqual([nach(901), nach(1000), nach(1090)], [[], [], [True]])

    def test_display_bekommt_das_richtige_bild(self):
        """Ein nachgebildeter Displayspeicher: was ankommt, muss das gemalte Bild sein, beim SH1106 zwei Spalten weiter"""
        for status, typ, rand in ((0x43, "ssd1306", 0), (0x48, "sh1106", 2)):
            speicher, ort = [bytearray(132) for _ in range(8)], [0, 0]
            def schreiben(fd, b):
                if b[0] == 0x40:
                    speicher[ort[0]][ort[1]:ort[1] + len(b) - 1] = b[1:]
                elif b[1] & 0xF0 == 0xB0:
                    ort[:] = [b[1] & 15, b[2] | (b[3] & 15) << 4]
                return len(b)
            with mock.patch.dict(sys.modules, fcntl=mock.Mock()), mock.patch.object(anzeige, "os", mock.Mock(
                    open=mock.Mock(return_value=9), read=mock.Mock(return_value=bytes([status])), write=mock.Mock(side_effect=schreiben))) as o:
                d = anzeige.Oled()
                bild = anzeige.malen(anzeige.inhalt({"lan": "192.168.1.50"}, {"zustand": "verbunden", "raum": "1"}), 1)
                d.zeigen(bild)
                self.assertEqual((d.typ, b"".join(bytes(s[rand:rand + 128]) for s in speicher)), (typ, bild))
                o.write.reset_mock()
                d.zeigen(bild)
                o.write.assert_not_called()                                         # unveraendert: nichts senden

    def test_display_fehlt_oder_wird_abgezogen(self):
        self.assertEqual(len(anzeige.SCHRIFT), 95 * 5)
        oeffnen = mock.Mock(side_effect=OSError("nichts da"))
        a = anzeige.Anzeige(lambda: ({}, {}, True, ""), lambda: "auto", oeffnen)
        with mock.patch.object(anzeige.time, "sleep", side_effect=[None, None, SystemExit]), self.assertRaises(SystemExit):
            a.laufen()
        self.assertEqual(oeffnen.call_count, 1)                                     # nicht staendig suchen
        self.assertEqual(len(anzeige.malen([(0, "ÄÖÜ€" * 9, True), (7, "x" * 40, False)], 2)), 1024)

    def test_stand_vom_dienst(self):
        p = mock.Mock(sperre=threading.RLock())
        p.stand.return_value = {"zustand": "verbunden"}
        p.midi.geraete.return_value = [("APC", True)]
        a = box.stand_schreiben(p, self.d)
        with open(os.path.join(self.d, "stand.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"zustand": "verbunden", "geraete": [["APC", True]]})
        os.remove(os.path.join(self.d, "stand.json"))
        box.stand_schreiben(p, self.d, a)
        self.assertFalse(os.path.exists(os.path.join(self.d, "stand.json")))        # nichts Neues: nicht schreiben


if __name__ == "__main__":
    unittest.main()
