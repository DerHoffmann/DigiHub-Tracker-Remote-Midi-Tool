"""Raum-Ansicht: Anmeldung mit PIN, Wiederverbinden, Speichern. Der Tracker ist nachgestellt."""
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("rtmidi", mock.Mock())
from pult import ansicht, konfig  # noqa: E402


class Web(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def date_time_string(self, timestamp=None):
        return super().date_time_string(time.time() + self.server.uhr)

    def antwort(self, status, d):
        roh = d if isinstance(d, bytes) else json.dumps(d).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    def do_GET(self):
        t = self.server
        if self.path == "/":
            return self.antwort(t.status, t.seite)
        self.antwort(200 if self.headers.get("X-DH-Token") in t.sitzungen else 401, {})

    def do_POST(self):
        t = self.server
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/logout":
            t.sitzungen.discard(self.headers.get("X-DH-Token"))
            return self.antwort(200, {})
        t.pins.append(d["pin"])
        if t.gesperrt:
            return self.antwort(429, {})
        if d["pin"] not in t.rollen:
            return self.antwort(403, {})
        rolle, raum = t.rollen[d["pin"]]
        s = f"s{len(t.pins)}"
        t.sitzungen.add(s)
        self.antwort(200, {"ok": True, "session": s, "role": rolle, "room_lock": raum})


def tracker():
    t = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web)
    t.uhr = 0
    t.status, t.seite, t.gesperrt = 200, b"<html><title>DigiHub Tracker</title>", False
    t.rollen, t.sitzungen, t.pins = {"4711": ("room", "Saal"), "4712": ("room", "Große Aula"), "900001": ("tech", ""), "900002": ("op", "")}, set(), []
    threading.Thread(target=t.serve_forever, daemon=True).start()
    return t


class Fenster:
    def __init__(self):
        self.gezeigt, self.codes, self.esc = [], [], False

    def seite(self, url):
        self.gezeigt.append(url)

    def html(self, text):
        self.gezeigt.append(text)

    def js(self, code):
        self.codes.append(code)
        return self.esc


class AnsichtTest(unittest.TestCase):
    def setUp(self):
        self.t = tracker()
        self.addCleanup(self.t.server_close)
        self.addCleanup(self.t.shutdown)
        self.port = self.t.server_address[1]
        self.c = {"profil": 1, "ip": "127.0.0.1", "port": self.port, "pin": "4711", "bedienen": False, "deutsch": True}
        self.f, self.zu = Fenster(), mock.Mock()
        self.a = ansicht.Ansicht(self.f, lambda: dict(self.c), zu=self.zu)
        p = mock.patch.object(ansicht, "WEB_PORT", self.port)          # nie den echten Tracker auf diesem PC fragen
        p.start()
        self.addCleanup(p.stop)

    def schritte(self, *zeiten):
        for z in zeiten:
            self.a.schritt(z)
        return self.a.zustand

    def test_pult_vom_tracker_abgelehnt(self):
        self.assertEqual([ansicht.abgelehnt(s) for s in ({}, {"zustand": "verbunden"}, {"zustand": "abgelehnt", "meldung": "Schluessel falsch"},
                          {"zustand": "abgelehnt", "meldung": "Dieses Pult ist gesperrt"})], ["", "", "schluessel", "pult_gesperrt"])
        self.assertEqual(self.schritte(0), "laeuft")
        self.c["abgelehnt"] = "schluessel"
        self.schritte(1, 2, 90)
        self.assertIn("<h1>Schlüssel unbekannt</h1>", self.f.gezeigt[-1])
        self.assertEqual((self.t.sitzungen, len(self.t.pins), len(self.f.gezeigt)), (set(), 1, 3))      # abgemeldet, kein neuer Versuch, Seite nur einmal
        self.c["abgelehnt"] = "pult_gesperrt"
        self.schritte(91)
        self.assertIn("<h1>Pult gesperrt</h1>", self.f.gezeigt[-1])
        self.c["abgelehnt"] = ""
        self.assertEqual(self.schritte(92), "laeuft")                                                   # von selbst wieder da
        self.c["pin"] = "0000"
        self.assertEqual(self.schritte(93), "pin_falsch")
        for z in range(100, 400, 50):
            self.c["abgelehnt"] = "" if z % 100 else "schluessel"
            self.schritte(z)
        self.assertEqual((self.t.pins.count("0000"), "PIN stimmt nicht" in self.f.gezeigt[-1]), (1, True))          # die falsche PIN geht nicht noch einmal hinaus

    def test_ip_adresse_auf_der_hinweisseite(self):
        netz = ["2: eth0    inet 192.168.1.50/24 brd 192.168.1.255 scope global dynamic eth0\n3: wlan0    inet 10.42.0.1/24 brd 10.42.0.255 scope global wlan0\n"]
        wo = ansicht.Adressen(lambda: "http://digihub-midi.local", lambda *a, zeit: (0, netz[0]))
        self.c["ip"], f = "", self.f
        a = ansicht.Ansicht(f, lambda: dict(self.c), einrichten=wo)
        a.schritt()
        self.assertIn("http://digihub-midi.local · IPv4: 192.168.1.50, 10.42.0.1<", f.gezeigt[-1])
        n = len(f.gezeigt)
        a.schritt()
        self.assertEqual(len(f.gezeigt), n)                     # baut die Seite nicht staendig neu auf
        netz[0], wo._naechste = "", 0.0                         # Kabel gezogen
        a.schritt()
        self.assertIn("http://digihub-midi.local<", f.gezeigt[-1])
        self.assertEqual(len(f.gezeigt), n + 1)

    def test_meldet_sich_an_und_zeigt_den_raum(self):
        self.assertEqual(self.schritte(0), "laeuft")
        self.assertEqual(self.a.raum, "Saal")
        self.assertEqual(self.f.gezeigt[-1], f"http://127.0.0.1:{self.port}/?desk=s1&room=Saal#tablet")

    def test_nur_ansehen_ist_vorgabe(self):
        self.schritte(0, 1)
        self.assertIn("const nur = true", self.f.codes[-1])
        self.c["bedienen"] = True
        self.schritte(2)
        self.assertIn("const nur = false", self.f.codes[-1])

    def test_falsche_pin_wird_nie_wiederholt(self):
        self.c["pin"] = "1111"
        self.assertEqual(self.schritte(0, 1, 10, 100, 10000), "pin_falsch")
        self.assertEqual(self.t.pins, ["1111"])                        # nach 3 waere der Tracker fuer alle gesperrt
        self.c["pin"] = "4711"
        self.assertEqual(self.schritte(10001), "laeuft")

    def test_pin_fuer_techniker_oder_alle_raeume_wird_abgelehnt(self):
        for pin in ("900001", "900002"):
            self.c["pin"] = pin
            self.assertEqual(self.schritte(0, 100), "pin_rolle")
        self.assertEqual(self.t.pins, ["900001", "900002"])
        self.assertEqual(self.t.sitzungen, set())                      # wieder abgemeldet
        self.assertFalse(any(x.startswith("http") for x in self.f.gezeigt))

    def test_ohne_pin_keine_anfrage(self):
        self.c["pin"] = ""
        self.assertEqual(self.schritte(0, 100), "pin_fehlt")
        self.c["ip"] = ""
        self.assertEqual(self.schritte(200), "leer")
        self.assertEqual(self.t.pins, [])

    def test_gesperrt_wartet_und_macht_dann_weiter(self):
        self.t.gesperrt = True
        self.assertEqual(self.schritte(0, 5, 30, 64), "gesperrt")
        self.assertEqual(len(self.t.pins), 1)
        self.t.gesperrt = False
        self.assertEqual(self.schritte(66), "laeuft")

    def test_sitzung_abgelaufen(self):
        self.schritte(0)
        self.t.sitzungen.clear()
        self.assertEqual(self.schritte(1, 6, 7), "laeuft")
        self.assertEqual(self.t.pins, ["4711"] * 2)
        self.assertIn("desk=s2", self.f.gezeigt[-1])

    def test_kurzer_ausfall_laesst_das_bild_stehen(self):
        self.schritte(0)
        with mock.patch.object(ansicht, "frage", side_effect=OSError):
            self.assertEqual(self.schritte(6, 12), "laeuft")
            self.assertEqual(self.schritte(18, 19), "getrennt")
        self.assertIn("Keine Verbindung", self.f.gezeigt[-1])
        self.assertEqual(self.schritte(30), "laeuft")

    def test_anderes_profil_wechselt_sofort_und_meldet_ab(self):
        self.schritte(0)
        self.c.update(profil=2, pin="4712")
        self.assertEqual(self.schritte(1), "laeuft")
        self.assertEqual(self.a.raum, "Große Aula")
        self.assertIn("room=Gro%C3%9Fe+Aula", self.f.gezeigt[-1])
        self.assertEqual(self.t.sitzungen, {"s2"})

    def test_escape_schliesst(self):
        self.schritte(0)
        self.f.esc = True
        self.assertTrue(self.a.schritt(1))
        self.zu.assert_called_once()

    def test_escape_auch_auf_der_hinweisseite(self):
        self.c["pin"] = ""
        self.schritte(0)
        self.f.esc = True
        self.assertTrue(self.a.schritt(1))

    def test_uhr_geht_nach_dem_tracker(self):
        """Ein Raspberry Pi ohne Internet hat nach dem Einstecken eine alte Uhrzeit"""
        self.schritte(0, 1, 2)
        self.assertIn("__dhUhr = 0;", self.f.codes[-1])
        self.t.uhr = 7200
        self.schritte(10, 11)
        self.assertAlmostEqual(self.a._uhr, 7_200_000, delta=2000)
        self.assertIn(f"__dhUhr = {self.a._uhr};", self.f.codes[-1])

    def test_api_auf_eigenem_port(self):
        """Weboberflaeche und API laufen getrennt: die PIN geht an die Weboberflaeche"""
        api = tracker()
        api.status = 404
        self.addCleanup(api.server_close)
        self.addCleanup(api.shutdown)
        self.assertEqual(ansicht.web_port("127.0.0.1", api.server_address[1]), self.port)

    def test_pin_geht_nur_an_einen_tracker(self):
        self.t.seite = b"<title>Drucker</title>"
        self.assertEqual(self.schritte(0, 6), "web_aus")
        self.assertEqual(self.t.pins, [])

    def test_fehler_im_fenster_beendet_die_ansicht_nicht(self):
        self.f.html = mock.Mock(side_effect=[RuntimeError, None, None, None])
        self.f.js = lambda code: self.f.codes.append(code) or self.a.ende.set()
        with self.assertLogs(level="ERROR"):
            self.a.laufen(0.01)
        self.assertEqual(self.t.sitzungen, set())                      # am Ende abgemeldet

    def test_bild_fuer_den_monitor(self):
        """Die Wahl geht jede Sekunde an die Seite, die Liste der Kameras zurueck an die Seite zum Einrichten"""
        antwort, gemeldet = [""], []
        self.f.js = lambda code: self.f.codes.append(code) or (antwort[0] if "tr-cams" in code else False)
        self.a.melden = lambda *a: gemeldet.append(a)
        self.schritte(0, 1)
        self.assertFalse(any("tr-cams" in x for x in self.f.codes))       # unter Windows gibt es die Wahl nicht
        self.c["bild"] = 'Bühne "A"'
        self.schritte(2)                                                  # die Seite hat noch keine Knoepfe
        self.assertIn('const will = "B\\u00fchne \\"A\\"", nur = true', self.f.codes[-1])
        for antwort[0] in (True, "kaputt", None):                         # aelterer Browserteil oder Unsinn
            self.schritte(3)
        self.assertEqual(gemeldet, [("start", "", []), ("laeuft", "Saal", [])])
        antwort[0] = '["Bühne", "Kanzel"]'
        self.schritte(4, 4.5)
        self.assertEqual(gemeldet[2:], [("laeuft", "Saal", ["Bühne", "Kanzel"])])       # nur einmal
        self.c.update(profil=2, pin="4712", bedienen=True)
        antwort[0] = ""
        self.schritte(5, 6)
        self.assertEqual((gemeldet[-1], self.a.bilder), (("laeuft", "Große Aula", []), []))   # nicht die Kameras des alten Raums
        self.assertIn("nur = false", self.f.codes[-1])

    def test_texte_vollstaendig(self):
        self.assertEqual(ansicht.DE.keys(), ansicht.EN.keys())


class Speichern(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="pult_ansicht_")
        p = mock.patch.dict(os.environ, {"DIGIHUB_PULT_ORDNER": self.d})
        p.start()
        self.addCleanup(p.stop)
        if konfig.MAC:                                                 # nicht in den echten Schluesselbund
            from pult import mac
            bund = {}
            for name, neu in (("schluessel_speichern", bund.__setitem__), ("schluessel_lesen", lambda k: bund.get(k, ""))):
                q = mock.patch.object(mac, name, neu)
                q.start()
                self.addCleanup(q.stop)
        konfig.speichern("10.0.0.1", 8100, "", "key1", 1)
        konfig.speichern("10.0.0.2", 8100, "", "key2", 2)

    def test_je_profil_und_verschluesselt(self):
        konfig.pin_speichern("4711", 1)
        konfig.pin_speichern("4712", 2)
        self.assertEqual((konfig.pin(1), konfig.pin(2)), ("4711", "4712"))
        self.assertEqual((konfig.laden(1)["schluessel"], konfig.laden(2)["schluessel"]), ("key1", "key2"))
        if konfig.WINDOWS or konfig.MAC:
            with open(os.path.join(self.d, "einstellungen.json"), encoding="utf-8") as f:
                self.assertNotIn("4711", f.read())

    def test_bleibt_beim_speichern_ausser_bei_anderer_adresse(self):
        for n in (1, 2):
            konfig.pin_speichern("4711", n)
            konfig.speichern(f"10.0.0.{n}", 8200, "Pult", "neu", n)
            self.assertEqual(konfig.pin(n), "4711")
            konfig.speichern("10.0.0.9", 8200, "Pult", "neu", n)
            self.assertEqual(konfig.pin(n), "")

    def test_nur_ziffern(self):
        for falsch in ("123", "1234567890123", "12a4", "١٢٣٤"):
            with self.assertRaises(ValueError):
                konfig.pin_speichern(falsch, 1)
        konfig.pin_speichern("", 1)
        self.assertEqual(konfig.pin(1), "")

    def test_wahl(self):
        self.assertEqual(konfig.ansicht(), {"an": False, "schirm": None, "bedienen": False, "bild": {}})
        konfig.ansicht_setzen(an=True, schirm=1)
        self.assertEqual(konfig.ansicht(), {"an": True, "schirm": 1, "bedienen": False, "bild": {}})

    def test_bild_je_profil(self):
        konfig.ansicht_setzen(bild={"1": "Bühne"})
        konfig.ansicht_setzen(bedienen=True)
        self.assertEqual((konfig.bild(1), konfig.bild(2)), ("Bühne", ""))
        for kaputt in ([], "x", {"1": 5}, None):
            konfig._schreiben("ansicht.json", {"bild": kaputt})
            self.assertEqual(konfig.bild(1), "")


if __name__ == "__main__":
    unittest.main()
