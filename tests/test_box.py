"""Weboberflaeche des Raspberry-Pi-Images: echtes HTTP, aber nmcli und iw sind nachgestellt.   python tests/test_box.py"""
import http.client
import ipaddress
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pult import box, einrichten, konfig  # noqa: E402

GUT = '{"ip": "10.0.0.7", "port": 8101, "schluessel": "geheim-1", "name": "Saal"}'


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
                  mock.patch.object(box.time, "sleep"), mock.patch.object(box, "aktiv", return_value=False)):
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
        self.assertEqual(self.api("start"), {"angemeldet": False, "offen": True, "neu": True})
        for was in ("stand", "tracker", "wlan", "suchen", "neustart", "fertig", "update", "update_suchen", "wlan_vergessen"):
            self.api(was, status=401)
        self.einrichten()
        self.keks = ""
        self.assertEqual(self.api("start"), {"angemeldet": False, "offen": False, "neu": False})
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

    def test_tracker(self):
        self.einrichten()
        einrichten._systemctl.assert_called_with("restart", "digihub-pult")
        self.assertEqual(konfig.laden(), {"ip": "10.0.0.7", "port": 8101, "midi": "", "schluessel": "geheim-1"})
        with open(box.STAND, "w", encoding="utf-8") as f:
            json.dump({"zustand": "verbunden"}, f)
        r, roh = self.http("POST", "/api/stand", {})
        self.assertNotIn(b"geheim-1", roh)                                          # der Schluessel geht nie an die Seite
        self.assertEqual((json.loads(roh)["hat_schluessel"], json.loads(roh)["pult"]), (True, {"zustand": "verbunden"}))
        self.api("tracker", {"ip": "10.0.0.8", "port": "8100", "schluessel": "", "midi": "APC"})
        self.assertEqual(konfig.laden(), {"ip": "10.0.0.8", "port": 8100, "midi": "APC", "schluessel": "geheim-1"})
        for d, f in (({"datei": "{"}, "datei"), ({"datei": "[]"}, "datei"), ({"ip": "http://x", "port": 1}, "ip"), ({"ip": "a", "port": "x"}, "port")):
            self.assertEqual(self.api("tracker", d), {"fehler": f})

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
            self.assertEqual(self.api("start"), {"angemeldet": False, "offen": True, "neu": False})
            self.assertEqual(self.api("passwort", {"passwort": "neues-passwort"}), {"ok": True})
            self.keks = ""
            self.api("passwort", {"passwort": "noch-eins-1"}, status=401)           # nur einmal
        self.assertTrue(self.netz.ablage.passwort_stimmt("neues-passwort"))
        self.assertEqual(konfig.laden()["schluessel"], "geheim-1")                  # die Einstellungen bleiben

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
