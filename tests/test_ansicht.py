"""Raum-Ansicht: Anmeldung mit PIN, Wiederverbinden, Speichern. Der Tracker ist nachgestellt."""
import http.client
import http.server
import importlib.util
import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("rtmidi", mock.Mock())
from pult import ansicht, bericht, konfig  # noqa: E402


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
        gesendet = lambda code: int(re.search(r"\}\)\((\d+)\);", code)[1]) / 1000
        self.t.uhr = 7200
        self.f.vorab = mock.Mock()
        self.schritte(0, 1)
        self.assertAlmostEqual(gesendet(self.f.vorab.call_args[0][0]), time.time() + 7200, delta=3)       # schon bevor die Seite laedt
        self.assertAlmostEqual(gesendet(self.f.codes[-1]), time.time() + 7200, delta=3)
        with mock.patch.object(ansicht.time, "time", return_value=time.time() + 90 * 86400):              # der Pi holt sich die Zeit aus dem Internet
            self.t.uhr -= 90 * 86400                          # der nachgestellte Tracker nutzt dieselbe Uhr
            self.schritte(2, 10, 11)
        self.assertAlmostEqual(gesendet(self.f.codes[-1]), time.time() + 7200, delta=3)
        self.t.uhr = 0                                                                                    # Uhr am Tracker-PC gestellt
        self.schritte(20, 21)
        self.assertAlmostEqual(gesendet(self.f.codes[-1]), time.time(), delta=3)

    def test_skala(self):
        self.c["skala"] = 125
        self.schritte(0, 1)
        self.assertIn("skala = 1.25;", self.f.codes[-1])                          # Fenster ohne eigenen Zoom: ueber die Seite
        self.f.skala = mock.Mock()
        self.c["skala"] = 80
        self.schritte(2, 3)
        self.f.skala.assert_called_once_with(0.8)
        self.assertIn("skala = 1;", self.f.codes[-1])

    def test_debug_zeigt_was_die_seite_zeigt(self):
        self.schritte(0, 1)
        self.assertNotIn(ansicht.LAGE, self.f.codes)
        with self.assertLogs(level="DEBUG") as log:
            self.schritte(10)
        self.assertIn(ansicht.LAGE, self.f.codes)
        self.assertTrue(any("Room view shows" in z for z in log.output))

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


class Live(http.server.BaseHTTPRequestHandler):
    """Wie der Tracker: ein endloser Strom aus JPEG-Bildern"""
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.server.gesehen.append((self.path, dict(self.headers)))
        self.send_response(200)
        if self.path.startswith("/api/preview"):
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=dhframe")
            self.end_headers()
            for n in range(3):
                self.wfile.write(b"--dhframe\r\nContent-Length: 5\r\n\r\nBild%d\r\n" % n)
                self.wfile.flush()
                self.server.weiter.wait(5)
            return
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", "5")
        self.end_headers()
        self.wfile.write(b"Seite")

    def do_POST(self):
        roh = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.gesehen.append((self.path, roh))
        self.send_response(204)
        self.end_headers()


class Vermitteln(unittest.TestCase):
    """linux/box/bild.py: Der Browser auf dem Pi (WebKit) nimmt Live-Bilder nur als gewoehnlichen Datenstrom"""
    def setUp(self):
        weg = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "linux", "box", "bild.py")
        sys.path.insert(0, os.path.dirname(weg))                                  # bild.py holt sich von dort werte.py
        self.addCleanup(sys.path.remove, os.path.dirname(weg))
        spec = importlib.util.spec_from_file_location("bild", weg)
        self.bild = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.bild)
        self.zeilen = []
        self.bild.melden = self.zeilen.append
        self.t = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Live)
        self.t.gesehen, self.t.weiter = [], threading.Event()
        self.v = self.bild.Vermittler()
        for s in (self.t, self.v):
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.addCleanup(s.server_close)
            self.addCleanup(s.shutdown)
        self.v.ziel = "127.0.0.1:%d" % self.t.server_address[1]

    def frage(self, url, daten=None):
        c = http.client.HTTPConnection("127.0.0.1", self.v.server_address[1], timeout=5)
        self.addCleanup(c.close)
        c.request("GET" if daten is None else "POST", url, daten, {"X-DH-Token": "geheim"})
        return c.getresponse()

    def test_live_bild(self):
        r = self.frage(f"http://{self.v.ziel}/api/preview?room=Saal&token=geheim")
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "application/octet-stream"))
        self.assertIn(b"Bild0", r.read1(1000))                                    # kommt sofort an, nicht erst am Ende
        self.t.weiter.set()
        self.assertIn(b"Bild2", r.read())
        self.assertEqual((self.t.gesehen[0][0], self.t.gesehen[0][1]["X-DH-Token"], self.t.gesehen[0][1]["Host"]), ("/api/preview?room=Saal&token=geheim&height=720", "geheim", self.v.ziel))
        self.assertNotIn("geheim", " ".join(self.zeilen))

    def test_immer_1080p50(self):
        w = self.bild.ausgang.auswahl
        vierk = {1: (3840, 2160, 60000), 2: (1920, 1080, 60000), 3: (1920, 1080, 50000), 4: (1920, 1080, 59940), 5: (1280, 720, 50000)}
        self.assertEqual(w(vierk), 3)
        self.assertEqual(w({n: m for n, m in vierk.items() if n != 3}), 2)        # kein 50 Hz: 60
        self.assertEqual(w({1: (1920, 1080, 30000), 2: (1920, 1080, 24000)}), 1)
        self.assertIsNone(w({1: (1280, 1024, 60000)}))                            # kein 1080p: so lassen, statt schwarz zu werden
        self.assertIsNone(w({}))

    def test_grafikchip(self):
        """GTK nennt die Art nicht, dann ergaenzen; nennt es sie eines Tages selbst, bleibt sie"""
        self.assertEqual(self.bild.mit_es2([0x3033, 4, 0x3024, 1]), [0x3040, 4, 0x3033, 4, 0x3024, 1])
        self.assertEqual(self.bild.mit_es2([0x3040, 8, 0x3024, 1]), [0x3040, 8, 0x3024, 1])
        self.assertEqual(self.bild.mit_es2([0x3033, 0x3040]), [0x3040, 4, 0x3033, 0x3040])          # der Wert zaehlt nicht als Name

    def test_bild_wartet_nicht_auf_das_naechste(self):
        """Die Trennzeile geht voraus, der Strom bleibt aber Byte fuer Byte gleich"""
        bild = b"--dh\r\nContent-Type: image/jpeg\r\nContent-Length: 50000\r\n\r\n" + b"x" * 50000 + b"\r\n"
        weiter = threading.Event()

        def senden(s, *_):
            s.send_response(200)
            s.send_header("Content-Type", "multipart/x-mixed-replace; boundary=dh")
            s.end_headers()
            s.wfile.write(bild)
            weiter.wait(5)
            for i in range(0, len(bild), 7001):
                s.wfile.write(bild[i:i + 7001])
        with mock.patch.object(Live, "do_GET", senden):
            r = self.frage(f"http://{self.v.ziel}/api/preview")
            self.assertEqual(r.read(len(bild) + 6), bild + b"--dh\r\n")
            weiter.set()
            self.assertEqual(b"--dh\r\n" + r.read(), bild + b"--dh\r\n")

    def test_nur_das_neueste_bild(self):
        """Kommen mehrere Bilder auf einmal an, ist nur das letzte noch aktuell. Gezaehlt werden alle"""
        strom = self.bild.werte.Strom()
        bilder = [b"--dh\r\nContent-Type: image/jpeg\r\nContent-Length: 5\r\n\r\nBild%d\r\n" % i for i in range(3)]
        strom.stueck(b"".join(bilder) + b"--dh\r\nContent-Le", 1.0)
        self.assertIn(b"Bild2", strom.neuestes)
        self.assertNotIn(b"Bild1", strom.neuestes)
        self.assertEqual(len(strom.bilder), 3)

    def test_groesse_wechselt_ohne_dass_der_browser_es_merkt(self):
        """Der Strom zum Browser laeuft weiter, nur kommt er von einer neuen Verbindung"""
        gefragt = []

        def senden(s, *_):
            hoehe = re.search(r"height=(\d+)", s.path)[1]
            gefragt.append(hoehe)
            s.send_response(200)
            s.send_header("Content-Type", "multipart/x-mixed-replace; boundary=dh")
            s.send_header("X-DH-Height", hoehe)
            s.end_headers()
            bild = b"--dh\r\nContent-Type: image/jpeg\r\nContent-Length: 3000\r\n\r\n" + hoehe.encode() * (3000 // len(hoehe)) + b"\r\n"
            time.sleep(0.1)                                                       # das erste Bild kommt erst nach dem Kopf
            try:
                for _ in range(200):
                    s.wfile.write(bild)
                    time.sleep(0.02)
            except OSError:
                pass
        with mock.patch.object(Live, "do_GET", senden):
            r, da = self.frage(f"http://{self.v.ziel}/api/preview?room=Saal"), b""
            while da.count(b"--dh") < 60:
                da += r.read1(65536)
                if da.count(b"--dh") > 10:
                    self.v.guete.waehlen(480)
        self.assertEqual(gefragt, ["720", "480"])
        bilder = re.findall(rb"(?:^|\r\n)--dh\r\nContent-Type: image/jpeg\r\nContent-Length: 3000\r\n\r\n(.{3000})(?=\r\n--dh)", da, re.S)
        self.assertGreater(len(bilder), 55)                                       # kein Bild zerrissen
        self.assertEqual({b for b in bilder}, {b"720" * 1000, b"480" * 1000})
        self.assertEqual(self.v.guete.ist, 480)

    def verlauf(self, netz, dauer, g=None, ist=True, gezeigt=8.0):
        """netz(t) -> Mbit/s. Bilder von 60/140/280 kB, 8 je Sekunde. -> Hoehe je Sekunde"""
        g, aus = g or self.bild.werte.Guete(), []
        g.begonnen(g.hoehe if ist else None, 1000.0)
        for t in range(dauer):
            vorher, anteil = g.hoehe, {480: 60, 720: 140, 1080: 280}[g.hoehe] * 8 * 8 / 1000 / netz(t)
            g.pruefen({"fps": min(8.0, 8 / anteil), "unterwegs": min(1.0, anteil), "luecke": 0.13 * max(1, anteil)}, gezeigt, 1001.0 + t)
            if g.hoehe != vorher:
                g.begonnen(g.hoehe if ist else None, 1001.0 + t)
            aus.append(g.hoehe)
        return aus

    def test_automatische_qualitaet(self):
        gut = self.verlauf(lambda t: 90, 40)
        self.assertEqual((gut[0], gut[-1]), (720, 1080))                          # stabiles Netz: bis 1080p
        lahm = self.verlauf(lambda t: 8, 200)
        self.assertEqual((lahm[10], set(lahm[10:])), (480, {480}))                # schnell herunter und dort bleiben, statt zu pendeln
        wechsel = self.verlauf(lambda t: 8 if 50 <= t < 90 else 90, 200)
        self.assertEqual((wechsel[49], wechsel[70], wechsel[-1]), (1080, 480, 1080))
        knapp = self.verlauf(lambda t: 25, 1000)                                  # fuer 1080p reicht es nicht ganz
        self.assertLess(sum(a != b for a, b in zip(knapp, knapp[1:])), 12)
        self.assertEqual(set(self.verlauf(lambda t: 3, 60, ist=False)), {720})    # aelterer Tracker: nichts aendern
        self.assertEqual(self.verlauf(lambda t: 90, 60, gezeigt=3.0)[-1], 480)    # Geraet kommt nicht nach
        g = self.bild.werte.Guete()
        g.waehlen(1080)
        self.assertEqual(set(self.verlauf(lambda t: 3, 60, g)), {1080})           # fest gewaehlt bleibt fest

    def test_bilder_werden_gezaehlt(self):
        s = self.bild.werte.Strom()
        bild = b"--dhframe\r\nContent-Type: image/jpeg\r\nContent-Length: 1000\r\n\r\n" + b"x" * 1000 + b"\r\n"
        s.beginn = 100.0
        self.assertEqual(s.stand(100.0), {})
        strom, jetzt = bild * 40, 100.0                                           # 8 Bilder/s, zerteilt an beliebigen Stellen
        for i in range(0, len(strom), 333):
            s.stueck(strom[i:i + 333], jetzt + i // len(bild) * 0.125)
        w = s.stand(105.0)
        self.assertEqual((len(s.bilder), round(w["fps"]), w["kb"]), (40, 8, 1.0))
        self.assertLess(w["luecke"], 0.2)

    def test_netz_oder_geraet(self):
        """Woran es liegt: lange unterwegs = Netz; schnell da, aber nicht gezeigt = Geraet; sonst schickt der Tracker nicht mehr"""
        gut = {"fps": 8.0, "gezeigt": 8.0, "unterwegs": 0.1, "luecke": 0.13, "alter": 0.1, "cpu": 40, "kern": 60, "mbit": 9.0, "kb": 140, "ping": 3, "ping_max": 5, "wlan": True, "karte": "wlan0"}
        u = self.bild.werte.urteil
        for anders, wort in (({}, "Tracker schickt 8"), ({"fps": 2.4, "gezeigt": 2.4, "unterwegs": 0.97}, "Bremse: WLAN"), ({"gezeigt": 4.0}, "Bremse: dieses"), ({"gezeigt": 4.0, "gedrosselt": True}, "Netzteil"),
                             ({"cpu": 97, "unterwegs": 0.9}, "Bremse: dieses"), ({"luecke": 0.9, "ping_max": 400}, "Aussetzer"), ({"luecke": 0.9}, "ungleich"), ({"alter": 6}, "Seit 6 s")):
            self.assertIn(wort, u({**gut, **anders}))
            self.assertTrue(u({**gut, **anders}, False))
        self.assertIn("kein Live-Bild", u({"cpu": 5}))
        for deutsch in (True, False):
            self.assertIn("nicht messbar" if deutsch else "not available", self.bild.werte.zeilen(gut, deutsch))

    def test_seite_und_befehle_bleiben_gleich(self):
        r = self.frage(f"http://{self.v.ziel}/")
        self.assertEqual((r.getheader("Content-Type"), r.read()), ("text/html", b"Seite"))
        self.assertEqual(self.frage(f"http://{self.v.ziel}/api/onair", b"x" * 200_000).status, 204)
        self.assertEqual(self.t.gesehen[-1], ("/api/onair", b"x" * 200_000))

    def test_nur_zum_tracker(self):
        self.assertEqual(self.frage("http://127.0.0.1:1/").status, 403)
        self.assertEqual(self.frage("/").status, 403)
        self.t.shutdown()
        self.t.server_close()
        self.assertEqual(self.frage(f"http://{self.v.ziel}/").status, 502)


class Bericht(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"DIGIHUB_PULT_ORDNER": tempfile.mkdtemp(prefix="pult_bericht_")})
        p.start()
        self.addCleanup(p.stop)

    @unittest.skipIf(konfig.MAC, "nicht in den echten Schluesselbund")
    def test_nie_mit_geheimem(self):
        konfig.speichern("10.0.0.1", 8100, "Pult", "schluessel-eins", 1)
        konfig.speichern("10.0.0.2", 8100, "Pult", "schluessel-zwei", 2)
        konfig.pin_speichern("471147", 2)
        with open(os.path.join(konfig.ordner(), "pult.log"), "w", encoding="utf-8") as f:
            f.write("Zeile schluessel-eins 471147 http://x/?desk=abc123&room=Saal X-DH-Token: tok999 wlan-geheim\n")
        text = bericht.erstellen([*bericht.protokolle(), ("Extra", "schluessel-zwei")], ["wlan-geheim", None, ""], {"raum": "Saal"})
        for g in ("schluessel-eins", "schluessel-zwei", "471147", "abc123", "tok999", "wlan-geheim"):
            self.assertNotIn(g, text)
        for da in ("10.0.0.1:8100", "room=Saal", "===== pult.log", '"raum": "Saal"', '"has_key": true'):
            self.assertIn(da, text)

    def test_debug_gilt_sofort(self):
        wurzel = logging.getLogger()
        self.addCleanup(wurzel.setLevel, wurzel.level)
        konfig.debug_anwenden()
        self.assertEqual((konfig.debug(), wurzel.level), (False, logging.INFO))
        konfig.debug_setzen(True)
        konfig.debug_anwenden()
        self.assertEqual((konfig.debug(), wurzel.level), (True, logging.DEBUG))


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
        self.assertEqual(konfig.ansicht(), {"an": False, "schirm": None, "bedienen": False, "skala": 100, "guete": 0, "bild": {}})
        konfig.ansicht_setzen(an=True, schirm=1)
        self.assertEqual(konfig.ansicht(), {"an": True, "schirm": 1, "bedienen": False, "skala": 100, "guete": 0, "bild": {}})

    def test_bild_je_profil(self):
        konfig.ansicht_setzen(bild={"1": "Bühne"})
        konfig.ansicht_setzen(bedienen=True)
        self.assertEqual((konfig.bild(1), konfig.bild(2)), ("Bühne", ""))
        for kaputt in ([], "x", {"1": 5}, None):
            konfig._schreiben("ansicht.json", {"bild": kaputt})
            self.assertEqual(konfig.bild(1), "")


if __name__ == "__main__":
    unittest.main()
