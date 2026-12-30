"""Pult-Programm gegen einen nachgestellten Tracker (echtes HTTP) und ein nachgestelltes MIDI-Geraet.   python tests/test_pult.py"""
import hashlib
import http.server
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from midi_pulte import PULTE, profil_fuer  # noqa: E402
from pult import diagnose, einrichten, kern, konfig, schirm, update, usb, warten  # noqa: E402
from pult.midi import Midi  # noqa: E402

if konfig.MAC:                                                                      # die Tests sollen nichts im Schluesselbund hinterlassen
    from pult import mac
    ECHT, BUND = (mac.schluessel_speichern, mac.schluessel_lesen), {}
    mac.schluessel_speichern, mac.schluessel_lesen = BUND.__setitem__, lambda konto: BUND.get(konto, "")

FARBEN = {"green", "red", "orange", "yellow", "blue", "cyan", "purple", "pink", "white"}


class Tracker(http.server.ThreadingHTTPServer):
    """Antwortet wie in INTERFACE.md beschrieben. status: HTTP-Status fuer alle Anfragen"""
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Antwort)
        self.status, self.rev, self.befehle, self.gemeldet, self.anfragen, self.bremse = 200, "a", [], {}, 0, 0
        self.keys = {"0": {"fn": "start", "color": "green"}, "1": {"fn": "stop", "color": "red"}}
        self.lampen = "db" + "." * 62
        self.mehr, self.live_antwort, self.pakete = {}, {}, []
        self.fader, self.fader_status, self.regler, self.grund = [], 200, [], ""


class Antwort(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        t, body = self.server, json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        t.anfragen += 1
        status, d = t.status, {"error": "nein"}
        if self.headers.get("X-Pult-Key") != "geheim":
            status = 401
        if status == 200 and self.path == "/pult/status":
            t.gemeldet = body
            d = {"rev": t.rev, "lamps": t.lampen, "name": "P1", "room": "Raum1", "room_ok": True, "running": False, **t.mehr}
        elif status == 200 and self.path == "/pult/belegung":
            d = {"rev": t.rev, "keys": t.keys}
        elif status == 200 and self.path == "/pult/fader":
            t.fader.append((time.monotonic(), body))
            status, d = t.fader_status, {"ok": True}
        elif status == 200 and self.path == "/pult/regler":
            t.regler.append(body)
            status, d = t.fader_status, {"ok": True}
        elif status == 200 and self.path == "/pult/live":
            t.pakete.append((time.monotonic(), body["events"]))
            d = {"ok": True, "live": t.mehr.get("live", False), "learn": t.mehr.get("learn", False), **t.live_antwort}
        elif status == 200:
            t.befehle.append((body["key"], body["rev"], body["held"]))
            time.sleep(t.bremse)
            status, d = (400, {"error": t.grund}) if t.grund else (200, {"ok": True})
        roh = json.dumps(d).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)


class FakeMidi:
    modell, felder, dimmbar = "Akai APC mini mk2", range(80), range(64)

    def __init__(self):
        self.port, self.steckt, self.led, self.neu, self.text = "", True, {}, [], {}

    def da(self):
        return self.steckt

    def oeffnen(self, _wunsch):
        self.port = "APC mini mk2" if self.steckt else ""
        return self.steckt

    def ereignisse(self):
        """neu: (Taste, gedrueckt) oder ein fertiges Ereignis"""
        out, self.neu = self.neu, []
        return [e if isinstance(e, dict) else {"midi": [144, e[0], 127 * e[1]], "key": e[0], "down": e[1]} for e in out]

    def lampe(self, n, farbe, art, *prozent):
        self.led[n] = (farbe, art, *prozent)

    def schirm(self, zeile, text):
        self.text[zeile] = text

    def schliessen(self):
        self.port = ""


def bis(fn, zeit=4.0):
    ende = time.time() + zeit
    while time.time() < ende:
        if fn():
            return True
        time.sleep(0.02)
    return False


class Programm(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"DIGIHUB_PULT_ORDNER": tempfile.mkdtemp(prefix="dh_pult_")})
        p.start()
        self.addCleanup(p.stop)
        self.t = Tracker()
        threading.Thread(target=self.t.serve_forever, daemon=True).start()
        self.addCleanup(self.t.server_close)
        self.addCleanup(self.t.shutdown)
        self.m = FakeMidi()
        self.p = kern.Pult(self.m, {"ip": "127.0.0.1", "port": self.t.server_address[1], "midi": "", "schluessel": "geheim"})
        self.p.start()
        self.addCleanup(self.p.stop)
        self.assertTrue(bis(lambda: self.m.led.get(0) == ("green", "schwach") and self.m.led.get(1) == ("red", "hell")))

    @mock.patch.object(kern, "HALTEN_S", 2.5)                     # sicher laenger, als die neue Belegung braucht
    def test_neue_belegung_unter_3_s_und_schaltet_nichts(self):
        self.m.neu.append((1, True))                              # Stopp wird gerade gehalten
        self.t.keys, self.t.lampen, self.t.rev = {"1": {"fn": "start", "color": "cyan"}}, ".d" + "." * 62, "b"
        self.assertTrue(bis(lambda: self.m.led[1] == ("cyan", "schwach") and self.m.led[0][1] == "aus", 3))
        self.assertTrue(bis(lambda: self.t.gemeldet.get("rev") == "b"))
        time.sleep(2.7)
        self.assertEqual(self.t.befehle, [])
        self.assertEqual(konfig.belegung_laden(self.p.cfg), ("b", self.t.keys))

    def test_druck_kurz_vor_der_neuen_belegung_gilt_ihr_nicht(self):
        """Die Schleife hat den Druck noch nicht abgeholt, wenn die neue Belegung kommt: er darf dort nichts ausloesen"""
        with self.p.sperre:                                       # haelt die Schleife an
            self.m.neu.append((1, True))
            self.p._uebernehmen(self.p.lauf, {"rev": "b", "lamps": ".d" + "." * 62}, {"rev": "b", "keys": {"1": {"fn": "start", "color": "cyan"}}})
            self.assertEqual(self.p.rev, "b")
        time.sleep(0.3)
        self.assertEqual(self.t.befehle, [])

    def test_stopp_eine_sekunde_halten(self):
        self.m.neu += [(1, True)]
        time.sleep(0.6)
        self.m.neu += [(1, False)]
        time.sleep(0.8)
        self.assertEqual(self.t.befehle, [])
        self.m.neu += [(1, True)]
        a = time.time()
        self.assertTrue(bis(lambda: self.t.befehle == [(1, "a", True)]))
        self.assertGreaterEqual(time.time() - a, 0.95)

    def test_diagnose_in_jeder_meldung_und_ohne_zu_bremsen(self):
        self.assertTrue(bis(lambda: self.t.gemeldet.get("sys", {}).get("os") in ("windows", "mac", "linux", "raspberry")))
        self.assertIsInstance(self.t.gemeldet["sys"]["uptime"], int)
        self.p.rechner = ("anderes", {"os": "linux", "usb_ma": 100})
        self.p.geraet_fehler = "belegt" * 99
        self.assertTrue(bis(lambda: self.t.gemeldet["sys"].get("error")))
        self.assertEqual(self.t.gemeldet["sys"], {"os": "linux", "error": ("belegt" * 99)[:200]})          # Strom eines anderen Geraets nicht melden

    def test_haengende_oder_kaputte_diagnose_stoert_nicht(self):
        for lesen in (lambda _: time.sleep(4), mock.Mock(side_effect=RuntimeError("kaputt"))):
            with mock.patch.object(diagnose, "lesen", lesen):
                p = kern.Pult(FakeMidi(), {"ip": "127.0.0.1", "port": self.t.server_address[1], "midi": "", "schluessel": "geheim"})
                a = time.monotonic()
                p.start()
                self.assertTrue(bis(lambda: p.zustand == kern.VERBUNDEN, 2))
                self.assertLess(time.monotonic() - a, 2)
                threading.Thread(target=p.stop, daemon=True).start()

    def test_ohne_verbindung_wird_nichts_nachgeholt(self):
        self.t.status = 503
        self.assertTrue(bis(lambda: self.m.led.get(27) == ("cyan", "hell")))
        self.m.neu += [(0, True), (0, False)]
        time.sleep(0.2)
        self.t.status = 200
        self.assertTrue(bis(lambda: self.p.zustand == kern.VERBUNDEN))
        time.sleep(0.5)
        self.assertEqual(self.t.befehle, [])

    def test_abgelehnt_lila_mit_pause(self):
        self.t.status = 401
        self.assertTrue(bis(lambda: self.m.led.get(27) == ("pink", "hell")))
        n, self.t.status = self.t.anfragen, 200
        time.sleep(2.5)
        self.assertEqual(self.t.anfragen, n)
        self.p.einstellen(self.p.cfg)                             # "Verbinden" beendet die Pause
        self.assertTrue(bis(lambda: self.p.zustand == kern.VERBUNDEN))

    # ---------------------------------------------------- Profile
    def zweiter_raum(self):
        """Ein zweiter Tracker, dessen Belegung zufaellig genauso heisst"""
        t = Tracker()
        threading.Thread(target=t.serve_forever, daemon=True).start()
        self.addCleanup(t.server_close)
        self.addCleanup(t.shutdown)
        t.keys, t.lampen = {"1": {"fn": "start", "color": "cyan"}}, ".d" + "." * 62
        return t, {**self.p.cfg, "profil": 2, "port": t.server_address[1]}

    @mock.patch.object(kern, "HALTEN_S", 0.5)
    def test_profilwechsel_schaltet_nirgends_etwas(self):
        t2, cfg = self.zweiter_raum()
        self.t.bremse = 0.6
        self.m.neu += [(0, True), (0, False), (0, True), (0, False), (0, True)]
        self.assertTrue(bis(lambda: len(self.t.befehle) == 1))    # der erste ist unterwegs, zwei warten noch
        self.m.neu.append((1, True))                              # und Stopp wird gehalten
        self.assertTrue(bis(lambda: 1 in self.p.gehalten))
        self.p.einstellen(cfg)
        self.assertTrue(bis(lambda: self.m.led[1] == ("cyan", "schwach") and self.m.led[0][1] == "aus"))
        time.sleep(0.2)
        n = self.t.anfragen
        time.sleep(1.5)
        self.assertEqual((len(self.t.befehle), t2.befehle, self.t.anfragen), (1, [], n))      # der alte Raum hoert gar nichts mehr
        self.m.neu += [(1, False), (1, True)]                     # ein neuer Druck gilt im neuen Raum
        self.assertTrue(bis(lambda: t2.befehle == [(1, "a", False)]))

    def test_profilwechsel_nimmt_faderwerte_nicht_mit(self):
        t2, cfg = self.zweiter_raum()
        self.fader_an(0)
        t2.mehr = {"faders": [0]}
        self.schieben(0, 40)
        self.assertTrue(bis(lambda: self.t.fader))
        with self.p.sperre:
            self.p.fader_werte[0] = 99
            self.p.einstellen(cfg)
        self.assertTrue(bis(lambda: self.p.fader_belegt == {0}))
        time.sleep(0.4)
        self.assertEqual(t2.fader, [])
        self.schieben(0, 50)
        self.assertTrue(bis(lambda: t2.fader))
        self.assertEqual((t2.fader[0][1]["values"], t2.fader[0][1].get("reset")), ({"0": 50}, True))      # muss erst abgeholt werden
        self.assertEqual(len(self.t.fader), 1)

    def test_leeres_profil_trennt(self):
        self.p.einstellen({**self.p.cfg, "profil": 2, "ip": "", "schluessel": ""})
        self.assertTrue(bis(lambda: self.p.stand()["zustand"] == kern.LEER))
        self.assertTrue(bis(lambda: self.m.led[0][1] == self.m.led[1][1] == "aus"))
        self.assertEqual((self.p.stand()["name"], self.p.stand()["raum"]), ("", ""))

    def test_raumwahl_am_techniker_pult_laedt_sofort_neu(self):
        """Eine Raumtaste ist fuer das Programm ein normaler Befehl. Danach hat der Tracker eine neue Belegung."""
        self.t.keys, self.t.rev = {"0": {"fn": "scene", "color": "blue"}, "8": {"fn": "fault", "color": "red"}}, "r1"
        self.t.lampen = "d......." + "h" + "." * 55
        self.assertTrue(self.zeigt(_0=("blue", "schwach"), _8=("red", "blinkt")))
        self.m.neu += [(8, True), (8, False)]                     # eine Zustandstaste zeigt nur an
        beginn = time.monotonic()
        self.m.neu.append((0, True))
        self.assertTrue(bis(lambda: self.t.befehle == [(0, "r1", False)]))
        self.t.keys, self.t.lampen, self.t.rev = {**self.t.keys, "1": {"fn": "stop", "color": "red"}}, "bb......" + "d" + "." * 55, "r2"
        self.assertTrue(self.zeigt(_0=("blue", "hell"), _1=("red", "hell"), _8=("red", "schwach")))
        self.assertLess(time.monotonic() - beginn, 1.8)
        self.assertEqual(len(self.t.befehle), 1)

    def test_langsamer_befehl_bremst_die_abfrage_nicht(self):
        self.t.bremse = 2.5
        self.m.neu.append((0, True))
        self.assertTrue(bis(lambda: self.t.befehle))
        self.t.lampen = "b" + "." * 63
        self.assertTrue(bis(lambda: self.m.led[0] == ("green", "hell"), 2))

    def test_blinken_ohne_hilfe_des_geraets(self):
        self.m.selbst_blinken = True
        self.t.lampen = "hb" + "." * 62
        self.assertTrue(bis(lambda: self.m.led[0] == ("green", "hell")))
        self.assertTrue(bis(lambda: self.m.led[0] == ("green", "aus"), 1))
        self.assertTrue(bis(lambda: self.m.led[0] == ("green", "hell"), 1))
        self.assertEqual(self.m.led[1], ("red", "hell"))

    def test_lampe_wird_nach_dem_druecken_neu_gesetzt(self):
        self.m.led.pop(1)                                         # Geraet hat seine Lampe selbst umgeschaltet
        self.m.neu.append((1, False))
        self.assertTrue(bis(lambda: self.m.led.get(1) == ("red", "hell"), 1))

    def test_lampentest_beim_anschliessen(self):
        gesehen = []
        self.m.testfarben = ["red", "green", "blue", "white"]
        self.m.lampe = lambda n, farbe, art: (self.m.led.__setitem__(n, (farbe, art)), n == 79 and gesehen[-1:] != [(farbe, art)] and gesehen.append((farbe, art)))          # jeder Stand kommt zur Sicherheit zweimal
        self.m.steckt = False
        self.assertTrue(bis(lambda: not self.m.port))
        gesehen.clear()
        self.m.steckt = True
        self.assertTrue(bis(lambda: ("white", "aus") in gesehen))
        self.assertEqual(gesehen, [(f, "hell") for f in self.m.testfarben] + [("white", "aus")])
        self.assertTrue(bis(lambda: self.m.led[0] == ("green", "schwach") and self.m.led[1] == ("red", "hell"), 1))
        self.assertEqual(self.t.befehle, [])
        self.p.midi_freigeben(True)                               # noch einmal, jetzt mit Tastendruck mittendrin
        self.p.midi_freigeben(False)
        self.assertTrue(bis(lambda: self.m.led[0] == ("red", "hell")))
        self.m.neu.append((0, True))
        self.assertTrue(bis(lambda: self.m.led[0] == ("green", "schwach"), 0.3))
        self.assertTrue(bis(lambda: self.t.befehle == [(0, "a", False)]))

    def test_neu_laden_und_geraet_freigeben(self):
        self.m.led.clear()
        self.p.neu_laden()
        self.assertTrue(bis(lambda: self.m.led.get(0) == ("green", "schwach") and self.p.rev == "a", 2))
        self.p.midi_freigeben(True)
        time.sleep(0.8)
        self.assertEqual((self.m.port, self.p.geraet_zuletzt), ("", "APC mini mk2"))
        self.p.midi_freigeben(False)
        self.assertTrue(bis(lambda: self.m.port))
        self.assertEqual(self.t.befehle, [])

    def test_aus_und_einstecken(self):
        self.assertTrue(bis(lambda: self.t.gemeldet.get("apc") is True))
        self.m.steckt = False
        self.assertTrue(bis(lambda: self.t.gemeldet.get("apc") is False))
        self.m.led.clear()
        self.m.steckt = True
        self.assertTrue(bis(lambda: self.m.led.get(0) == ("green", "schwach")))


    # ---------------------------------------------------------- seit Tracker 1.63.2
    def ruhe(self, sekunden):
        """So tun, als haette seit so vielen Sekunden niemand etwas gedrueckt"""
        with self.p.sperre:
            self.p.ruhe_seit = time.monotonic() - sekunden

    def zeigt(self, zeit=2.0, **led):
        return bis(lambda: all(self.m.led.get(int(n[1:])) == was for n, was in led.items()), zeit)

    def test_meldet_modell_und_felder(self):
        self.assertTrue(bis(lambda: self.t.gemeldet.get("fields") == "1" * 80))
        self.assertEqual(self.t.gemeldet["model"], "Akai APC mini mk2")
        self.m.felder = [0, 1, 27]
        self.assertTrue(bis(lambda: self.t.gemeldet["fields"] == "11" + "0" * 25 + "1" + "0" * 52))
        self.m.steckt = False
        self.assertTrue(bis(lambda: "fields" not in self.t.gemeldet))

    def test_randtasten_mit_80_lampen(self):
        self.t.keys = {**self.t.keys, "64": {"fn": "scene", "color": "red"}, "79": {"fn": "fault", "color": "red"}}
        self.t.lampen, self.t.rev = "db" + "." * 62 + "b" + "." * 14 + "h", "b"
        self.assertTrue(self.zeigt(3, _64=("red", "hell"), _79=("red", "blinkt")))
        self.m.neu += [(79, True), (64, True)]                    # eine Meldetaste schaltet nichts
        self.assertTrue(bis(lambda: self.t.befehle))
        time.sleep(0.2)
        self.assertEqual(self.t.befehle, [(64, "b", False)])

    def test_dimmen_und_aufwecken(self):
        self.t.keys = {**self.t.keys, "2": {"fn": "hold", "color": "blue"}, "3": {"fn": "fault", "color": "red"}, "64": {"fn": "scene", "color": "red"}}
        self.t.lampen, self.t.rev = "dbhh" + "." * 60 + "b" + "." * 15, "b"
        self.assertTrue(self.zeigt(3, _2=("blue", "blinkt")))
        self.ruhe(100_000)
        time.sleep(0.2)
        self.assertEqual(self.m.led[1], ("red", "hell"))          # ohne Angaben vom Tracker wird nie gedimmt
        self.t.mehr = {"dim_min": 5, "off_min": 30}
        self.assertTrue(bis(lambda: self.p.off_min == 30))
        self.ruhe(299)
        self.assertEqual(self.p.stufe(), "")
        self.ruhe(301)
        self.assertTrue(self.zeigt(_0=("green", "schwach", 25), _1=("red", "hell", 25), _2=("blue", "blinkt", 25), _3=("red", "blinkt"), _64=("red", "hell")))      # aktiv bleibt heller
        self.m.neu.append((0, True))                              # nur gedimmt: wirkt sofort
        self.assertTrue(self.zeigt(_0=("green", "schwach"), _1=("red", "hell")))
        self.assertTrue(bis(lambda: self.t.befehle == [(0, "b", False)]))
        self.ruhe(1801)
        self.assertTrue(self.zeigt(_0=("white", "aus"), _1=("white", "aus"), _2=("white", "aus"), _3=("red", "blinkt"), _64=("white", "aus")))
        self.m.neu.append((1, True))                              # ganz aus: der erste Druck weckt nur, auch Stopp-Halten zaehlt nicht
        self.assertTrue(self.zeigt(_1=("red", "hell")))
        time.sleep(1.3)
        self.m.neu.append((1, False))
        self.assertEqual(len(self.t.befehle), 1)
        self.m.neu.append((0, True))
        self.assertTrue(bis(lambda: len(self.t.befehle) == 2))

    def test_helligkeit_vom_tracker(self):
        self.t.keys, self.t.rev, self.t.lampen = {**self.t.keys, "3": {"fn": "fault", "color": "red"}}, "b", "db.h" + "." * 60
        self.t.mehr = {"bright": 50, "dim_min": 5}
        self.assertTrue(self.zeigt(_0=("green", "schwach", 50), _1=("red", "hell", 50), _3=("red", "blinkt", 50)))
        self.assertIn("bright", self.t.gemeldet)
        self.ruhe(301)
        self.assertTrue(self.zeigt(_0=("green", "schwach", 12), _1=("red", "hell", 12), _3=("red", "blinkt", 50)))
        self.t.mehr = {"bright": 80, "dim_min": 5}                # verstellt: aufwecken, damit man es sieht
        self.assertTrue(self.zeigt(_1=("red", "hell", 80)))
        for falsch in (0, 101, "50", True, None):
            self.t.mehr = {"bright": 50}
            self.assertTrue(self.zeigt(_1=("red", "hell", 50)))
            self.t.mehr = {"bright": falsch}
            self.assertTrue(self.zeigt(_1=("red", "hell")), falsch)

    def test_aenderung_im_tracker_weckt(self):
        self.t.mehr = {"dim_min": 0, "off_min": 1}
        self.assertTrue(bis(lambda: self.p.off_min == 1))
        for aendern in (lambda: setattr(self.t, "lampen", "bb" + "." * 62), lambda: self.t.mehr.update(running=True)):
            self.ruhe(61)
            self.assertTrue(self.zeigt(_1=("white", "aus")))
            aendern()
            self.assertTrue(self.zeigt(_1=("red", "hell")))
        self.ruhe(61)
        self.assertTrue(self.zeigt(_1=("white", "aus")))
        self.m.neu.append({"midi": [176, 48, 5], "fader": 0, "value": 5})
        self.assertTrue(self.zeigt(_1=("red", "hell")))
        self.t.mehr = {"dim_min": "x", "off_min": True}           # unbrauchbare Angaben: kein Dimmen
        self.assertTrue(bis(lambda: self.p.off_min == 0))

    @mock.patch.object(kern, "LAMPEN_JE_TAKT", 12)
    def test_verlorene_lampenbefehle_heilen(self):
        """Ein Geraet, das nur 20 Befehle auf einmal vertraegt, und eines, das mittendrin welche verliert"""
        lampe, zeiten, weg = self.m.lampe, [], []

        def eng(n, *was):
            jetzt = time.monotonic()
            zeiten[:] = [z for z in zeiten if jetzt - z < 0.01] + [jetzt]
            if len(zeiten) > 20 or 40 <= n < 64 and n not in weg:
                weg.append(n)
                return
            lampe(n, *was)
        self.m.lampe = eng
        with self.p.sperre:
            self.p.test_farben, self.p.test_beginn = ["blue"] * 10, time.monotonic()          # Bild fuer alle Lampen, 4 s lang
        self.assertTrue(bis(lambda: all(self.m.led.get(n) == ("blue", "hell") for n in range(80)), 3))
        self.assertLessEqual(set(range(40, 64)), set(weg))
        self.assertLessEqual(len(weg), 24 + 12)                   # auf langsamen Rechnern rutschen zwei Pakete zusammen, ungebremst waeren es viel mehr

    def test_ohne_verbindung_laeuft_ruhig_ein_ring(self):
        self.t.status, gesehen = 503, []
        self.assertTrue(self.zeigt(4, _27=("cyan", "hell"), _0=("white", "aus")))
        lampe = self.m.lampe
        self.m.lampe = lambda n, farbe, art: (gesehen.append((n, farbe, art)), lampe(n, farbe, art))
        self.assertTrue(self.zeigt(4, _0=("cyan", "mittel"), _27=("white", "aus")))          # der Ring ist aussen angekommen
        self.assertTrue(self.zeigt(4, _27=("cyan", "hell")))                                  # und beginnt von vorn
        self.assertFalse([g for g in gesehen if g[1] == "red" or g[2] == "blinkt" or g[0] >= 64])
        self.ruhe(301)
        self.assertTrue(self.zeigt(6, _27=("cyan", "mittel"), _26=("white", "aus")))
        gesehen.clear()
        time.sleep(5)
        self.assertEqual({g[0] for g in gesehen if g[2] != "aus"}, {27, 28, 35, 36})
        self.t.status = 200
        self.assertTrue(self.zeigt(3, _0=("green", "schwach"), _1=("red", "hell")))

    def test_live_werte(self):
        self.m.neu.append((40, True))
        time.sleep(0.3)
        self.assertEqual(self.t.pakete, [])                       # niemand sieht zu
        self.t.mehr = {"live": True}
        self.assertTrue(bis(lambda: self.p.live))
        self.m.neu += [(40, True), *({"midi": [176, 48, v], "fader": 0, "value": v} for v in range(100)), {"midi": [144, 122, 127]}, (40, False)]
        self.assertTrue(bis(lambda: self.t.pakete))
        self.assertEqual(self.t.pakete[0][1], [{"midi": [144, 40, 127], "key": 40, "down": True}, {"midi": [176, 48, 99], "fader": 0, "value": 99},
                                               {"midi": [144, 122, 127]}, {"midi": [144, 40, 0], "key": 40, "down": False}])
        self.m.neu += [{"midi": [144, 122, n]} for n in range(120)]
        self.assertTrue(bis(lambda: len(self.t.pakete) == 4))
        self.assertEqual([len(p) for _, p in self.t.pakete[1:]], [50, 50, 20])
        self.assertGreaterEqual(self.t.pakete[3][0] - self.t.pakete[1][0], 0.17)          # Windows misst nur auf 16 ms genau
        self.assertEqual(self.t.befehle, [])
        modus, stand = self.p._modus, []                          # die Statusabfrage sagt gleich wieder True, darum mitschreiben
        self.p._modus = lambda d: (modus(d), stand.append(self.p.live))
        self.t.live_antwort = {"live": False}                     # die Antwort gilt sofort
        self.m.neu.append((40, True))
        self.assertTrue(bis(lambda: False in stand, 0.8))

    def test_live_fehler_stoert_nicht(self):
        self.t.mehr = {"live": True}
        self.assertTrue(bis(lambda: self.p.live))
        echt, versuche = self.p.senden, []

        def senden(cfg, pfad, daten, warten):
            if pfad != "/pult/live":
                return echt(cfg, pfad, daten, warten)
            versuche.append(daten)
            time.sleep(0.5)
            raise kern.Fehler("weg") if len(versuche) == 1 else kern.Abgelehnt("nein")
        self.p.senden = senden
        self.m.neu.append((0, True))
        self.assertTrue(bis(lambda: self.t.befehle, 0.4))         # der Befehl wartet nicht auf die Live-Werte
        time.sleep(0.6)
        self.m.neu.append((5, True))
        time.sleep(1.0)
        self.assertEqual((len(versuche), self.p.zustand), (2, kern.VERBUNDEN))

    def schieben(self, n, *werte):
        self.m.neu += [{"midi": [176, 48 + n, w], "fader": n, "value": w} for w in werte]

    def fader_an(self, *n):
        self.t.mehr = {**self.t.mehr, "faders": list(n)}
        self.assertTrue(bis(lambda: self.p.fader_belegt == set(n)))

    def test_fader(self):
        self.schieben(0, 5)
        time.sleep(0.3)
        self.assertIs(self.t.gemeldet["faders"], True)
        self.assertEqual(self.t.fader, [])                        # alter Tracker oder nichts belegt
        self.fader_an(0, 3)
        self.schieben(0, *range(60))
        self.schieben(1, 9)                                       # nicht belegt
        self.schieben(3, 127)
        self.assertTrue(bis(lambda: self.t.fader))
        self.assertEqual(self.t.fader[0][1], {"rev": "a", "values": {"0": 59, "3": 127}, "reset": True})
        beginn = time.monotonic()
        for w in range(40):                                       # langsam ziehen: hoechstens alle 100 ms, der Endwert kommt an
            self.schieben(0, w)
            time.sleep(0.01)
        dauer = time.monotonic() - beginn                         # auf langsamen Rechnern mehr als 0,4 s
        self.assertTrue(bis(lambda: self.t.fader[-1][1] == {"rev": "a", "values": {"0": 39}}))
        zeiten = [z for z, _ in self.t.fader]
        self.assertGreaterEqual(min(b - a for a, b in zip(zeiten, zeiten[1:])), 0.06)
        self.assertLess(len(zeiten), 5 + dauer / kern.LIVE_S)
        self.assertEqual(self.t.befehle, [])

    def test_fader_aus_dem_dunkeln(self):
        self.t.mehr = {"off_min": 1}
        self.fader_an(0)
        self.ruhe(61)
        self.assertTrue(self.zeigt(_1=("white", "aus")))
        self.schieben(0, 50)
        self.assertTrue(bis(lambda: self.t.fader))
        self.assertTrue(self.zeigt(_1=("red", "hell")))

    def test_fader_neu_abholen(self):
        def naechster(wert):
            n = len(self.t.fader)
            self.schieben(0, wert)
            self.assertTrue(bis(lambda: len(self.t.fader) > n))
            time.sleep(0.15)
            return self.t.fader[-1][1].get("reset", False)
        self.fader_an(0)
        self.assertEqual((naechster(1), naechster(2)), (True, False))
        self.t.fader_status = 500                                 # Fehler: nicht wiederholen, danach neu abholen
        self.assertFalse(naechster(3))
        self.t.fader_status = 200
        time.sleep(0.3)
        self.assertEqual(self.t.fader[-1][1]["values"], {"0": 3})
        self.assertEqual((naechster(4), naechster(5)), (True, False))
        self.t.fader_status = 409                                 # Belegung geaendert: sofort neu fragen
        anfragen = self.t.anfragen
        naechster(6)
        self.t.fader_status = 200
        self.assertTrue(bis(lambda: self.t.anfragen > anfragen + 1 and self.p.fader_belegt == {0}, 0.6))
        self.assertEqual((naechster(7), naechster(8)), (True, False))
        self.t.mehr["learn"] = True                               # Lernen: nichts senden
        self.assertTrue(bis(lambda: self.p.learn))
        n = len(self.t.fader)
        self.schieben(0, 9)
        time.sleep(0.3)
        self.assertEqual(len(self.t.fader), n)
        self.t.mehr = {"faders": [0]}
        self.assertTrue(bis(lambda: self.p.fader_belegt == {0}))
        self.assertEqual((naechster(10), naechster(11)), (True, False))
        self.m.steckt = False                                     # neu eingesteckt
        self.assertTrue(bis(lambda: not self.m.port))
        self.m.steckt = True
        self.assertTrue(bis(lambda: self.m.port))
        self.assertEqual((naechster(12), naechster(13)), (True, False))
        self.t.rev = "b"
        self.assertTrue(bis(lambda: self.p.rev == "b" and self.p.fader_belegt == {0}))
        self.assertTrue(naechster(14))
        self.assertEqual(self.t.fader[-1][1]["rev"], "b")

    # ---------------------------------------------------------- Display und Drehregler am Ableton Push
    def push(self, **screen):
        self.m.hat_schirm = True
        self.t.mehr = {**self.t.mehr, "knobs": True, "faders": [0, 1, 8], "screen": {
            "scene": "Vortrag", "zone": "Bühne", "held": False, "left": 700, "fault": [], "warn": [], "keys": {"0": "Start", "1": "Stopp: 1 s halten"},
            "faders": {"0": {"name": "Master", "level": 50, "max": 100}, "1": {"name": "Redner", "level": 78, "max": 80}, "8": {"name": "Bus A", "level": 20, "max": 100}}, **screen}}
        self.assertTrue(bis(lambda: self.p.fader_belegt == {0, 1, 8} and self.p.knobs and "Master" in self.m.text.get(0, "")))

    def drehen(self, n, *schritte):
        self.m.neu += [{"midi": [176, 71 + n, s % 128], "fader": n, "step": s} for s in schritte]

    def test_display_nur_wenn_vorhanden(self):
        self.assertTrue(bis(lambda: self.t.gemeldet.get("display") is False))
        self.assertEqual((self.t.gemeldet["knobs"], self.t.gemeldet["lang"], self.m.text), (True, "de", {}))
        self.m.hat_schirm = True                                  # alter Tracker ohne "screen": Raum und Zustand stehen trotzdem da
        self.assertTrue(bis(lambda: self.m.text.get(2, "").startswith("Raum1 AUS")))
        self.assertTrue(bis(lambda: self.t.gemeldet.get("display") is True))

    def test_display_zeigt_taste_grund_und_verbindung(self):
        self.push()
        self.assertTrue(bis(lambda: self.m.text[2] == "Raum1 AUS        Szene: Vortrag   Zone: Buehne     noch 12 min      "))
        self.t.grund = "Kamera antwortet nicht"
        self.m.neu.append((0, True))
        self.assertTrue(bis(lambda: self.m.text[3].startswith("Nicht ausgefuehrt: Kamera antwortet nicht")))
        with mock.patch.object(kern, "GRUND_S", 0):
            self.m.neu.append((0, True))
            self.assertTrue(bis(lambda: self.m.text[3].strip() == "Start"))
            self.t.mehr["screen"]["keys"]["0"] = "Start: läuft"     # der Text der letzten Taste geht mit
            self.assertTrue(bis(lambda: self.m.text[3].strip() == "Start: laeuft"))
            self.assertTrue(bis(lambda: self.p.grund[0]))              # Antwort ist da
        self.t.status = 503
        self.assertTrue(bis(lambda: "Keine Verbindung" in self.m.text[1] and not self.m.text[0].strip()))
        self.t.status = 200
        self.assertTrue(bis(lambda: "Master" in self.m.text[0]))
        self.m.text.clear()                                       # neu eingesteckt: alles noch einmal zeichnen
        self.m.steckt = False
        self.assertTrue(bis(lambda: not self.m.port))
        self.m.steckt = True
        self.assertTrue(bis(lambda: "Master" in self.m.text.get(0, "")))

    def test_drehregler(self):
        self.push()
        self.drehen(0, 1, 2, 1, -1)
        self.assertTrue(bis(lambda: self.m.text[0].startswith("53 % "), 0.5))                  # sofort, ohne auf den Tracker zu warten
        self.assertTrue(bis(lambda: sum(b["steps"].get("0", 0) for b in self.t.regler) == 3))
        self.assertEqual((self.t.regler[0]["rev"], self.t.fader), ("a", []))
        self.drehen(1, 9)                                         # Obergrenze 80
        self.assertTrue(bis(lambda: "80 % " in self.m.text[0]))
        self.drehen(8, -30)                                       # der Master rechts hat keinen Platz ueber sich
        self.assertTrue(bis(lambda: self.m.text[3].endswith("Bus A [      ] 0 %")))
        self.assertTrue(bis(lambda: "Master" in self.m.text[0] and not self.m.text[3].strip(), 3))
        time.sleep(0.2)
        n = len(self.t.regler)
        self.drehen(5, 1)                                         # nicht belegt
        self.t.mehr["learn"] = True
        self.assertTrue(bis(lambda: self.p.learn and "Lernen" in self.m.text[3]))
        self.drehen(0, 1)
        time.sleep(0.3)
        self.assertEqual(len(self.t.regler), n)

    def test_drehregler_alter_tracker_und_fehler(self):
        self.push()
        self.t.fader_status = 500                                 # verloren, nie wiederholt
        self.drehen(0, 1)
        self.assertTrue(bis(lambda: self.t.regler))
        time.sleep(0.4)
        self.assertEqual(len(self.t.regler), 1)
        self.t.fader_status = 200
        self.t.mehr["knobs"] = False
        self.assertTrue(bis(lambda: not self.p.knobs))
        self.drehen(0, 1)
        time.sleep(0.3)
        self.assertEqual(len(self.t.regler), 1)

    def test_eigener_text_vom_tracker(self):
        self.push(off_min=0)
        self.t.mehr["off_min"] = 1
        self.assertTrue(bis(lambda: self.p.off_min == 1))
        self.ruhe(61)
        self.assertTrue(bis(lambda: not "".join(self.m.text.values()).strip()))
        self.t.mehr["screen"]["lines"] = ["", "", "", "Bitte Mikro 2 leiser"]              # weckt das dunkle Pult
        self.assertTrue(bis(lambda: self.m.text[3].strip() == "Bitte Mikro 2 leiser" and "Master" in self.m.text[0]))
        self.t.mehr["screen"]["lines"] = ["Willkommen", "", "", ""]
        self.assertTrue(bis(lambda: self.m.text[0].strip() == "Willkommen" and not self.m.text[3].strip()))
        self.drehen(0, 1)
        self.assertTrue(bis(lambda: self.m.text[0].startswith("51 %"), 0.5))
        self.assertTrue(bis(lambda: self.m.text[0].strip() == "Willkommen", 3))

    def test_uhrzeit_im_text_weckt_nicht(self):
        self.push(off_min=0)
        self.t.mehr["screen"]["lines"] = ["Es ist 9:59", "", "", "noch 10 min"]
        self.assertTrue(bis(lambda: self.m.text[0].strip() == "Es ist 9:59"))
        self.t.mehr["screen"]["lines"] = ["Es ist 10:00", "", "", "noch 9 min"]            # wird angezeigt ...
        self.assertTrue(bis(lambda: self.m.text[0].strip() == "Es ist 10:00" and self.m.text[3].strip() == "noch 9 min"))
        self.t.mehr["off_min"] = 1
        self.assertTrue(bis(lambda: self.p.off_min == 1))
        self.ruhe(61)
        dunkel = lambda: not "".join(self.m.text.values()).strip()
        self.assertTrue(bis(dunkel))
        neu = ["Es ist 10:01", "", "", "noch 8 min"]
        self.t.mehr["screen"]["lines"] = neu
        self.assertTrue(bis(lambda: self.p.screen.get("lines") == neu))
        time.sleep(0.4)
        self.assertTrue(dunkel())                                                          # ... weckt aber nicht
        self.t.mehr["screen"]["lines"] = ["Pause bis 10:15", "", "", ""]
        self.assertTrue(bis(lambda: self.m.text[0].strip() == "Pause bis 10:15"))

    def test_display_dunkel_und_kaputte_angaben(self):
        self.push()
        self.t.mehr["off_min"] = 1
        self.assertTrue(bis(lambda: self.p.off_min == 1))
        self.ruhe(61)
        self.assertTrue(bis(lambda: not "".join(self.m.text.values()).strip()))
        self.t.mehr["screen"]["fault"] = ["Kamera 2 weg"]
        self.assertTrue(bis(lambda: self.m.text[3].startswith("Stoerung: Kamera 2 weg")))
        self.drehen(0, 1)                                         # weckt und wirkt sofort
        self.assertTrue(bis(lambda: self.m.text[0].startswith("51 %") and self.t.regler))
        for kaputt in ("x", [], {"faders": [1], "keys": 3, "fault": "x", "left": "y"}, {"faders": {"0": 5, "1": {"level": "z"}}, "left": float("1e999")}):
            self.t.mehr["screen"] = kaputt
            time.sleep(1.1)
            self.drehen(0, 1)
            self.m.neu.append((0, True))
        self.assertTrue(bis(lambda: len(self.t.befehle) == 4))
        self.assertTrue(self.m.port)

    def test_lernen_schaltet_nichts(self):
        self.m.neu.append((1, True))                              # Stopp wird gerade gehalten
        self.assertTrue(bis(lambda: self.p.gehalten))
        with self.p.sperre:
            self.p._auftrag(0, False)
            self.t.mehr = {"learn": True}
            self.p._modus({"learn": True})
            self.assertEqual(self.p.gehalten, {})
            bisher = self.t.anfragen
        self.assertTrue(bis(lambda: self.t.anfragen >= bisher + 2))        # eine noch laufende alte Antwort abwarten
        self.assertTrue(bis(lambda: self.p.learn))
        self.m.neu += [(0, True), (1, True)]
        self.assertTrue(bis(lambda: self.t.pakete))
        time.sleep(1.3)
        self.assertEqual(self.t.befehle, [])
        self.t.mehr = {}
        self.assertTrue(bis(lambda: not self.p.learn))
        self.m.neu += [(0, True)]
        self.assertTrue(bis(lambda: self.t.befehle == [(0, "a", False)]))


class Einstellungen(unittest.TestCase):
    def test_speichern_und_import(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"DIGIHUB_PULT_ORDNER": d}):
            konfig.speichern("10.0.0.5", "8100", "", "geheim-123")
            with open(os.path.join(d, "einstellungen.json"), encoding="utf-8") as f:
                self.assertEqual("geheim-123" in f.read(), not konfig.WINDOWS and not konfig.MAC)
            self.assertEqual(konfig.laden(), {"profil": 1, "ip": "10.0.0.5", "port": 8100, "midi": "", "schluessel": "geheim-123"})
            for text, gut in (('{"ip": "10.0.0.5", "port": 8100, "schluessel": "x"}', True), ('{"ip": "10.0.0.5", "port": 8100}', False), ("[]", False), ("{", False)):
                pfad = os.path.join(d, "pult.json")
                with open(pfad, "w", encoding="utf-8") as f:
                    f.write(text)
                if gut:
                    self.assertEqual(konfig.import_datei(pfad)["schluessel"], "x")
                else:
                    self.assertRaises(ValueError, konfig.import_datei, pfad)
        for ip, port in (("", 1), ("http://x", 80), ("1.2.3.4", 0), ("1.2.3.4", "x")):
            self.assertRaises(ValueError, konfig.pruefen, ip, port)


class Profile(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="dh_pult_")
        p = mock.patch.dict(os.environ, {"DIGIHUB_PULT_ORDNER": self.d})
        p.start()
        self.addCleanup(p.stop)

    def roh(self):
        with open(os.path.join(self.d, "einstellungen.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_alte_einstellungen_werden_profil_1(self):
        konfig.speichern("10.0.0.5", 8101, "APC", "alt-1")
        self.assertEqual(set(self.roh()), {"ip", "port", "midi", "schluessel"})     # so sieht die Datei auch vor 1.14 aus
        eins = konfig.laden()
        self.assertEqual((eins["profil"], eins["schluessel"], konfig.titel()), (1, "alt-1", ["10.0.0.5", ""]))
        konfig.profil_waehlen(2)
        self.assertEqual(konfig.laden(), {"profil": 2, "ip": "", "port": 8100, "midi": "APC", "schluessel": ""})
        konfig.speichern("10.0.0.6", 8102, "Push", "neu-2")
        self.assertEqual(konfig.laden(), {"profil": 2, "ip": "10.0.0.6", "port": 8102, "midi": "Push", "schluessel": "neu-2"})
        self.assertEqual(konfig.laden(1), {**eins, "midi": "Push"})                 # das Pult gilt fuer beide
        if konfig.WINDOWS or konfig.MAC:
            self.assertNotIn("neu-2", str(self.roh()))
        konfig.profil_waehlen(1)
        self.assertEqual((konfig.laden()["schluessel"], konfig.laden(2)["schluessel"]), ("alt-1", "neu-2"))
        self.assertRaises(ValueError, konfig.profil_waehlen, 3)

    def test_name_steht_unter_dem_profil(self):
        konfig.speichern("10.0.0.5", 8100, "", "a")
        konfig.speichern("10.0.0.5", 8100, "", "b", 2)
        konfig.name_merken(konfig.laden(1), "Raum-Pult")
        self.assertEqual(konfig.titel(), ["Raum-Pult", "10.0.0.5"])
        konfig.name_merken(konfig.laden(2), "Techniker-Pult")
        self.assertEqual(konfig.titel(), ["Raum-Pult", "Techniker-Pult"])
        konfig.speichern("10.0.0.6", 8100, "", "a", 1)            # andere Adresse: der alte Name gilt nicht mehr
        self.assertEqual(konfig.titel(), ["10.0.0.6", "Techniker-Pult"])

    def test_belegung_gehoert_zum_profil(self):
        eins, zwei = {"profil": 1, "ip": "a", "port": 1}, {"profil": 2, "ip": "a", "port": 1}
        konfig.belegung_speichern(eins, "r", {"0": {}})
        self.assertEqual((konfig.belegung_laden(eins), konfig.belegung_laden(zwei)), (("r", {"0": {}}), ("", {})))
        konfig.speichern("a", 1, "", "x")
        self.assertEqual(konfig.belegung_laden(eins), ("", {}))


@unittest.skipUnless(konfig.WINDOWS or konfig.MAC, "nur mit Fenster")
class Import(unittest.TestCase):
    """Der Knopf "Zugangsdaten importieren", nur die Dateiauswahl ist nachgestellt"""
    GUT = '{"ip": "10.0.0.7", "port": 8101, "schluessel": "neu-1", "name": "Saal"}'

    def setUp(self):
        from pult import fenster
        d = tempfile.mkdtemp(prefix="dh_pult_")
        p = mock.patch.dict(os.environ, {"DIGIHUB_PULT_ORDNER": d})
        p.start()
        self.addCleanup(p.stop)
        konfig.speichern("10.0.0.5", 8100, "", "alt")
        self.pfad, self.pult = os.path.join(d, "pult (1).json"), mock.Mock(cfg=konfig.laden())
        self.pult.einstellen.side_effect = lambda c: setattr(self.pult, "cfg", c)
        self.b = fenster.Bruecke(self.pult)
        self.b._fenster = mock.Mock()
        self.b._fenster.create_file_dialog.return_value = (self.pfad,)

    def datei(self, text):
        with open(self.pfad, "w", encoding="utf-8") as f:
            f.write(text)

    def test_uebernehmen_und_loeschen(self):
        self.datei(self.GUT)
        r = self.b.importieren("APC mini mk2")
        from webview.util import parse_file_type
        for filter_ in self.b._fenster.create_file_dialog.call_args.kwargs["file_types"]:
            parse_file_type(filter_)                                                # ein ungueltiger Filter wirft hier wie im echten Fenster
        self.assertEqual(r, {"ok": True, "profil": 1, "titel": ["10.0.0.7", ""], "ip": "10.0.0.7", "port": 8101, "hat_schluessel": True})          # der Schluessel geht nicht an die Seite
        neu = {"profil": 1, "ip": "10.0.0.7", "port": 8101, "midi": "APC mini mk2", "schluessel": "neu-1"}
        self.assertEqual((konfig.laden(), self.pult.cfg), (neu, neu))
        self.assertTrue(os.path.exists(self.pfad))                                  # ohne Zustimmung bleibt die Datei
        self.assertEqual(self.b.import_loeschen(), {"ok": True})
        self.assertFalse(os.path.exists(self.pfad))
        self.assertEqual(self.b.import_loeschen(), {"fehler": "loeschen"})

    def test_profil_umschalten(self):
        konfig.speichern("10.0.0.9", 8109, "", "zwei-2", 2)
        self.datei(self.GUT)
        self.b.importieren("")
        r = self.b.profil(2)
        self.assertEqual(r, {"ok": True, "profil": 2, "titel": ["10.0.0.7", "10.0.0.9"], "ip": "10.0.0.9", "port": 8109, "hat_schluessel": True})
        self.assertEqual((self.pult.cfg, konfig.laden()["profil"]), (konfig.laden(2), 2))
        self.assertEqual(self.b.import_loeschen(), {"fehler": "loeschen"})          # die Frage gehoerte zum anderen Profil
        self.b.verbinden("10.0.0.8", "8108", "", "")                                # ohne neuen Schluessel: der von Profil 2, nicht der von Profil 1
        self.assertEqual((konfig.laden(2)["ip"], konfig.laden(2)["schluessel"], konfig.laden(1)["ip"], konfig.laden(1)["schluessel"]), ("10.0.0.8", "zwei-2", "10.0.0.7", "neu-1"))
        self.assertEqual(self.b.profil(3)["fehler"], "speichern")
        self.assertEqual(self.b.start()["profil"], 2)

    def test_sprache(self):
        from pult import fenster
        self.pult.deutsch, self.b._menue_neu = True, mock.Mock()
        self.b._updater = mock.Mock()
        self.pult.stand.return_value, self.pult.sperre = {}, threading.Lock()
        with mock.patch.object(fenster, "system_deutsch", return_value=True) as system:
            self.assertEqual(self.b.sprache("en"), {"ok": True, "de": False, "sprache": "en"})
            self.assertFalse(self.pult.deutsch)                                     # gilt auch fuer Display und Tracker
            self.b._menue_neu.assert_called_once()
            konfig.speichern("10.0.0.5", 8100, "", "alt")
            self.assertEqual(self.b.start()["sprache"], "en")                       # bleibt gespeichert
            self.assertEqual(self.b.sprache("")["de"], True)
            system.return_value = False                                             # System umgestellt: das Programm geht mit
            self.assertFalse(self.b.stand()["de"])
            self.assertEqual(self.b.sprache("de")["de"], True)                      # die eigene Wahl geht vor
            self.assertEqual(self.b.sprache("fr")["fehler"], "speichern")

    def test_texte_vollstaendig(self):
        import re
        for datei in ("fenster.html", "box.html"):
            with open(os.path.join(os.path.dirname(konfig.__file__), datei), encoding="utf-8") as f:
                seite = f.read()
            de, en = (set(re.findall(r'(?:^|[ {,])(\w+): "', re.sub(r'"[^"]*"', '"', re.search(rf"const {s} = \{{(.*?)\}};", seite, re.S)[1]))) for s in ("DE", "EN"))
            self.assertEqual(de ^ en, set(), datei)

    def test_beenden(self):
        weg = threading.Event()
        self.b._beenden = weg.set
        self.assertEqual(self.b.beenden(), {"ok": True})                           # antwortet, bevor das Fenster zugeht
        self.assertTrue(weg.wait(2))

    def test_falsche_datei_und_abbruch(self):
        alt = konfig.laden()
        for text in ("{", "[]", '{"ip": "10.0.0.7", "port": 8101}', '{"ip": "http://x", "port": 1, "schluessel": "a"}'):
            self.datei(text)
            self.assertEqual(self.b.importieren(""), {"fehler": "datei"})
            self.assertEqual(self.b.import_loeschen(), {"fehler": "loeschen"})
        self.b._fenster.create_file_dialog.return_value = None
        self.assertEqual(self.b.importieren(""), {"abbruch": True})
        self.assertEqual(konfig.laden(), alt)
        self.pult.einstellen.assert_not_called()
        self.assertTrue(os.path.exists(self.pfad))

    def test_geaenderte_datei_wird_nicht_geloescht(self):
        self.datei(self.GUT)
        self.assertTrue(self.b.importieren("")["ok"])
        self.datei(self.GUT.replace("neu-1", "anderer"))
        self.assertEqual(self.b.import_loeschen(), {"fehler": "loeschen"})
        self.assertTrue(os.path.exists(self.pfad))


@unittest.skipUnless(konfig.MAC, "nur Mac")
class Mac(unittest.TestCase):
    def test_schluesselbund(self):
        import Security
        speichern, lesen = ECHT
        konto = tempfile.mkdtemp(prefix="dh_pult_")
        self.addCleanup(lambda: Security.SecItemDelete(mac._eintrag(konto)))
        self.assertEqual(lesen(konto), "")
        for key in ("geheim-ä", "neu"):
            speichern(konto, key)
            self.assertEqual(lesen(konto), key)

    def test_autostart(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(mac, "AGENT", os.path.join(d, "LaunchAgents", "x.plist")):
            for an in (False, True, True, False):
                mac.autostart_setzen(an)
                self.assertEqual(mac.autostart_an(), an)
            mac.autostart_setzen(True)
            with mock.patch.object(sys, "executable", "/Applications/Anderswo"):
                self.assertFalse(mac.autostart_an())                                # zeigt auf ein altes Programm
        for ort, gut in (("/Applications/X.app/Contents/MacOS/X", True), ("/Volumes/X/X.app/x", False), ("/private/var/folders/a/AppTranslocation/b/d/X", False)):
            with mock.patch.object(sys, "executable", ort):
                self.assertEqual(mac.fester_ort(), gut)


class Usb(unittest.TestCase):
    def test_nur_bekannte_pulte(self):
        apc = {"name": "APC mini mk2", "id": r"USB\VID_09E8&PID_004F&MI_00\6&7&1&0000", "eltern": r"USB\VID_09E8&PID_004F\5&1&0&2"}
        uc4 = {"name": "Faderfox UC4", "id": r"USB\VID_1234&PID_0001\A1", "eltern": r"USB\ROOT_HUB30\4&1"}
        self.assertEqual(usb.kennung([{"name": "Headset", "id": r"USB\VID_1111&PID_2222\X", "eltern": ""}, apc]), apc["eltern"])
        self.assertEqual(usb.kennung([apc, uc4], "Faderfox UC4"), uc4["id"])
        self.assertEqual(usb.kennung([{"name": "LPX MIDI", "id": "", "eltern": r"USB\VID_1235&PID_0103\7"}]), r"USB\VID_1235&PID_0103\7")
        self.assertIsNone(usb.kennung([]))
        self.assertIsNone(usb.kennung([{**apc, "eltern": r'USB\VID_09E8&PID_004F\5" /x'}]))

    @unittest.skipIf(konfig.WINDOWS, "nur Linux")
    def test_linux_nur_einmal(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"DIGIHUB_PULT_ORDNER": d}):
            self.assertTrue(konfig.einzeln())
            erster = konfig.einzeln.griff
            self.assertFalse(konfig.einzeln())
            erster.close()
            self.assertTrue(konfig.einzeln())


class Einrichten(unittest.TestCase):
    """Die Fragen im Terminal; die echten Dialoge (whiptail) sind hier nachgestellt"""

    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        p = mock.patch.dict(os.environ, {"DIGIHUB_PULT_ORDNER": ordner.name})
        p.start()
        self.addCleanup(p.stop)
        self.hinweise, self.vorgaben = [], []

    def dialog(self, *antworten):
        rest, test = list(antworten), self

        class D:
            def eingabe(self, titel, text, wert=""):
                test.vorgaben.append(wert)
                return self.auswahl()

            def auswahl(self, *a):
                w = rest.pop(0)
                if w is None:
                    raise einrichten.Abbruch
                return w
            geheim = frage = auswahl

            def hinweis(self, titel, text):
                test.hinweise.append(text)

            def warten(self, text):
                pass
        return D()

    def test_schritte(self):
        self.assertEqual(einrichten.DE.keys(), einrichten.EN.keys())
        d = self.dialog("http://x", "10.0.0.5", "abc", "8101", "", "geheim", "APC mini mk2")
        einrichten.einrichten(d, einrichten.DE, lambda: [("APC mini mk2", True), ("Anderes", False)], lambda *a: {"name": "Pult A", "room": "Saal"})
        self.assertEqual(konfig.laden(), {"profil": 1, "ip": "10.0.0.5", "port": 8101, "midi": "APC mini mk2", "schluessel": "geheim"})
        self.assertEqual(self.hinweise[:3], [einrichten.DE["f_ip"], einrichten.DE["f_port"], einrichten.DE["f_key"]])
        self.assertIn("Saal", self.hinweise[3])
        self.assertNotIn("geheim", str(self.hinweise))

    @mock.patch.object(einrichten, "_systemctl", return_value=True)
    def test_profil_im_menue(self, dienst):
        konfig.speichern("10.0.0.5", 8100, "", "eins")
        d = self.dialog("5", "1", "5", "2", None, None)           # erst nichts geaendert, dann Profil 2, dessen Einrichtung abgebrochen wird
        with mock.patch.object(einrichten, "Dialog", return_value=d), mock.patch.object(einrichten.locale, "setlocale"):
            self.assertEqual(einrichten.starten(list, menue=True), 0)
        self.assertEqual((konfig.laden()["profil"], konfig.laden(1)["schluessel"]), (2, "eins"))
        self.assertEqual([a.args for a in dienst.call_args_list if a.args[0] == "restart"], [("restart", "digihub-pult")])

    def test_sprache_im_menue(self):
        with mock.patch.dict(os.environ, {"LC_ALL": "de_DE.UTF-8"}):
            self.assertIs(einrichten.texte(), einrichten.DE)
            d = self.dialog("6", "en", None)
            with mock.patch.object(einrichten, "Dialog", return_value=d), mock.patch.object(einrichten.locale, "setlocale"), mock.patch.object(einrichten, "_systemctl"):
                einrichten.starten(list, menue=True)
            self.assertIs(einrichten.texte(), einrichten.EN)
            konfig.sprache_setzen(wahl="", browser="en")          # Pi-Image: das Handy zaehlt mehr als das System
            self.assertFalse(konfig.deutsch_ohne_fenster())
            konfig.sprache_setzen(browser="")
            self.assertTrue(konfig.deutsch_ohne_fenster())

    def test_falscher_schluessel_und_abbruch(self):
        def senden(cfg, *a):
            if cfg["schluessel"] != "richtig":
                raise kern.Abgelehnt("nein")
            return {}
        with self.assertRaises(einrichten.Abbruch):
            einrichten.einrichten(self.dialog("10.0.0.5", None), einrichten.EN, list, senden)
        self.assertEqual(konfig.laden()["ip"], "")                # abgebrochen: nichts gespeichert
        einrichten.einrichten(self.dialog("10.0.0.5", "8100", "falsch", "auto", True, "10.0.0.5", "8100", "richtig", "auto"), einrichten.EN, list, senden)
        self.assertEqual(konfig.laden()["schluessel"], "richtig")
        self.assertIn("10.0.0.5", self.vorgaben[3:])              # beim zweiten Mal steht die Eingabe schon da
        einrichten.einrichten(self.dialog("10.0.0.6", "8100", "", "auto", False), einrichten.EN, list, mock.Mock(side_effect=OSError("weg")))
        self.assertEqual((konfig.laden()["ip"], konfig.laden()["schluessel"]), ("10.0.0.6", "richtig"))     # trotzdem speichern, Schluessel bleibt


class Update(unittest.TestCase):
    INHALT = b"MZ neue Version"

    def setUp(self):
        p = mock.patch.object(update, "MAC", False)
        p.start()
        self.addCleanup(p.stop)

    def test_mac(self):
        dmg = "DigiHub-Tracker-Remote-Midi-Tool_99.0_mac_arm64.dmg"
        with mock.patch.object(update, "MAC", True), mock.patch.object(sys, "frozen", True, create=True):
            self.assertFalse(update.Updater().kann)
            with self.netz(self.release("v99.0", name=dmg)):
                self.assertEqual(update.suchen(), {"version": "99.0"})
            for release in (self.release("v99.0"), self.release("v1.0.0", name=dmg)):          # ohne Mac-Version, nichts Neueres
                with self.netz(release):
                    self.assertIsNone(update.suchen())

    def release(self, tag="v99.0.0", **anders):
        a = {"name": update.EXE, "size": len(self.INHALT), "digest": "sha256:" + hashlib.sha256(self.INHALT).hexdigest(),
             "browser_download_url": update.QUELLE + tag + "/" + update.EXE, **anders}
        return {"tag_name": tag, "assets": [{"name": "anderes.tar.gz"}, a]}

    def netz(self, release, inhalt=INHALT):
        return mock.patch.object(update, "_oeffnen", lambda url: io.BytesIO(json.dumps(release).encode() if url == update.API else inhalt))

    def test_suchen(self):
        reihe = ["v1.9.0", "v1.9.1", "v1.10", "v1.10.1", "v1.11", "v2.0"]           # kleine Updates dreistellig, grosse zweistellig
        self.assertEqual(sorted(reversed(reihe), key=update.nummer), reihe)
        self.assertEqual([update.nummer(x) for x in ("v2", "1.2.3.4", "1.", None)], [None] * 4)
        with self.netz(self.release("v99.0")):
            self.assertEqual(update.suchen()["version"], "99.0")
        with self.netz(self.release()):
            self.assertEqual(update.suchen()["version"], "99.0.0")
        for tag in ("v" + update.PULT_VERSION, "v1.0.0"):
            with self.netz(self.release(tag)):
                self.assertIsNone(update.suchen())
        for schlecht in (self.release("neu"), self.release(digest=None), self.release(size=0), self.release(browser_download_url="https://example.com/x.exe"),
                         self.release(name="x.exe"), []):
            with self.netz(schlecht), self.assertRaises(ValueError):
                update.suchen()

    def einspielen(self, inhalt=INHALT, start=None):
        with tempfile.TemporaryDirectory() as d:
            exe, ende = os.path.join(d, "Tool.exe"), []
            with open(exe, "wb") as f:
                f.write(b"alt")
            with self.netz(self.release(), inhalt), mock.patch.object(sys, "executable", exe), mock.patch.object(update.subprocess, "Popen", side_effect=start) as popen, \
                    mock.patch.dict(os.environ, {"_PYI_ARCHIVE_FILE": "x"}):
                u = update.Updater(beenden=lambda: ende.append(1))
                u.kann = True
                u.suche()
                u.einspielen()
            with open(exe, "rb") as f:
                return u, f.read(), sorted(os.listdir(d)), ende, popen

    def test_einspielen(self):
        u, exe, dateien, ende, popen = self.einspielen()
        self.assertEqual((u.zustand, exe, dateien, ende), ("startet", self.INHALT, ["Tool.exe", "Tool.exe.alt"], [1]))
        self.assertEqual(popen.call_args.args[0][1:], ["--after-update"])
        self.assertNotIn("_PYI_ARCHIVE_FILE", popen.call_args.kwargs["env"])

    def test_bei_fehlern_bleibt_die_alte_version(self):
        for inhalt, start, fehler in ((b"MZ neue Versiox", None, "laden"), (self.INHALT[:-1], None, "laden"), (self.INHALT + b"x", None, "laden"), (self.INHALT, OSError("nein"), "ordner")):
            u, exe, dateien, ende, _ = self.einspielen(inhalt, start)
            self.assertEqual((u.zustand, u.fehler, exe, dateien, ende), ("fehler", fehler, b"alt", ["Tool.exe"], []))

    def test_ohne_internet(self):
        with mock.patch.object(update, "_oeffnen", side_effect=OSError("offline")):
            u = update.Updater()
            u.suche(still=True)
            self.assertEqual((u.zustand, u.fehler), ("", ""))
            u.suche()
            self.assertEqual((u.zustand, u.fehler), ("fehler", "suche"))


class MidiPulte(unittest.TestCase):
    # Anschluss, Zahl der Tasten, erste und letzte Taste als MIDI-Nachricht
    def test_diagnose_am_raspberry_pi(self):
        usb = "/sys/devices/usb1/1-1"
        dateien = {"/proc/device-tree/model": "Raspberry Pi 3 Model B Rev 1.2", "/etc/os-release": 'NAME="Debian"\nPRETTY_NAME="Debian GNU/Linux 13 (trixie)"\n', "/proc/uptime": "3600.52 100.1",
                   "/sys/class/thermal/thermal_zone0/temp": "51234", usb + "/product": "APC mini mk2", usb + "/bMaxPower": "100mA"}
        platte = (12000, False)

        def suchen(muster):
            return ["/sys/class/sound/card1/device"] if "sound" in muster else []
        erwartet = {"os": "raspberry", "name": "Raspberry Pi 3B (Debian 13)", "board": "Raspberry Pi 3 Model B Rev 1.2", "uptime": 3600, "temp": 51.2, "disk_mb": 12000, "warn": []}
        with mock.patch.object(diagnose, "_text", lambda p: dateien.get(p.replace("\\", "/"), "")), mock.patch.object(diagnose.glob, "glob", suchen), \
                mock.patch.object(diagnose.os.path, "realpath", lambda _: usb + "/1-1:1.0"), mock.patch.object(diagnose, "_platte", lambda: platte), mock.patch.object(diagnose, "_befehl") as befehl:
            befehl.return_value = "throttled=0x50000\n"
            self.assertEqual(diagnose._linux("APC mini mk2:APC mini mk2 Control"), {**erwartet, "volt_low": False, "volt_was": True, "slow": False, "usb_ma": 100})
            for modell, name in (("3 Model B Plus Rev 1.3", "3B+"), ("4 Model B Rev 1.5", "4B"), ("5 Model B Rev 1.0", "5B"), ("Zero 2 W Rev 1.0", "Zero 2 W")):
                dateien["/proc/device-tree/model"] = "Raspberry Pi " + modell
                self.assertEqual(diagnose._linux("")["name"], f"Raspberry Pi {name} (Debian 13)")
            dateien["/proc/device-tree/model"] = "Raspberry Pi 3 Model B Rev 1.2"
            befehl.return_value = "throttled=0x50005\n"
            self.assertEqual(diagnose._linux(""), {**erwartet, "volt_low": True, "volt_was": True, "slow": True, "warn": ["volt", "slow"]})
            befehl.return_value = "Can't open device file: /dev/vcio"                           # nicht ermittelbar: weglassen
            self.assertEqual(diagnose._linux("Anderes"), erwartet)
            weg = "Iface Destination Gateway Flags RefCnt Use Metric Mask\n"
            dateien.update({"/sys/class/thermal/thermal_zone0/temp": "80100", "/proc/meminfo": "MemTotal: 900000 kB\nMemAvailable:   50000 kB\n",
                            "/proc/net/wireless": "Inter-| sta-|\n face | tus |\n wlan0: 0000   30.  -80.  -256        0      0",
                            "/proc/net/route": weg + "wlan0 00000000 0118A8C0 0003 0 0 600 00000000"})
            platte = (150, False)
            d = diagnose._linux("")
            self.assertEqual((d["warn"], d["ram_mb"], d["wifi_dbm"], d["disk_mb"]), (["hot", "disk", "memory", "wifi"], 50, -80, 150))
            platte = (12000, True)
            dateien["/proc/net/route"] += "\neth0 00000000 0118A8C0 0003 0 0 100 00000000"                     # Kabel steckt: WLAN egal
            self.assertEqual(diagnose._linux("")["warn"], ["hot", "readonly", "memory"])
            dateien.clear()
            platte = None
            self.assertEqual(diagnose._linux("x"), {"os": "linux"})

    GERAETE = {
        "apc_mini_mk2": ("APC mini mk2", 80, (0, [0x90, 56, 127]), (63, [0x90, 7, 127]), (64, [0x90, 112, 127]), (71, [0x90, 119, 127]),
                         (72, [0x90, 100, 127]), (79, [0x90, 107, 127])),
        "apc_key25_mk2": ("MIDIIN2 (APC Key 25 mk2)", 40, (0, [0x90, 32, 127]), (39, [0x90, 7, 127])),
        "apc40_mk2": ("APC40 mkII", 40, (0, [0x90, 32, 127]), (39, [0x90, 7, 127])),
        "apc40": ("Akai APC40", 40, (0, [0x90, 53, 127]), (39, [0x97, 57, 127])),
        "launchpad_x": ("MIDIIN2 (LPX MIDI)", 64, (0, [0x90, 81, 90]), (63, [0x90, 18, 90])),
        "ableton_push": ("MIDIIN2 (Ableton Push)", 64, (0, [0x90, 92, 90]), (63, [0x90, 43, 90])),
        "launch_control": ("Launch Control", 8, (0, [0x98, 9, 127]), (7, [0x98, 28, 127])),
        "launch_control_xl": ("Launch Control XL", 16, (0, [0x98, 41, 127]), (15, [0x98, 92, 127])),
        "launch_control_xl3": ("MIDIIN2 (LCXL3 1 MIDI)", 16, (0, [0xB0, 37, 127]), (15, [0xB0, 52, 127])),
        "nanokontrol2": ("nanoKONTROL2", 29, (0, [0xB0, 32, 127]), (28, [0xB0, 45, 127])),
        "x_touch_mini": ("X-TOUCH MINI", 16, (0, [0x9A, 8, 127]), (15, [0x9A, 23, 127])),
        "x_touch_compact": ("X-TOUCH COMPACT", 38, (0, [0x90, 16, 127]), (37, [0x90, 54, 127])),
        "traktor_x1": ("Traktor Kontrol X1 - 1 Input", 20, (0, [0xB0, 20, 127]), (35, [0xB0, 43, 127])),
        "midi_fighter_twister": ("Midi Fighter Twister", 16, (0, [0xB1, 0, 127]), (27, [0xB1, 15, 127])),
        "faderfox_uc4": ("Faderfox UC4", 8, (0, [0x90, 64, 127]), (7, [0x90, 71, 127])),
        "faderfox_ec4": ("Faderfox EC4", 16, (0, [0x90, 0, 127]), (27, [0x90, 15, 127])),
    }

    def test_push_nur_erste_generation_und_user_anschluss(self):
        from midi_pulte import ableton_push as p
        for port, ja in (("MIDIIN2 (Ableton Push)", 1), ("Ableton Push User Port", 1), ("Ableton Push:Ableton Push MIDI 2", 1), ("Ableton Push", 0), ("Ableton Push:Ableton Push MIDI 1", 0),
                         ("MIDIIN2 (Ableton Push 2)", 0), ("Ableton Push 2 User Port", 0), ("Ableton Push 3:Ableton Push 3 MIDI 2", 0)):
            self.assertEqual(p.passt(port), bool(ja), port)
        self.assertEqual([p.taste(m) for m in ([0x90, 92, 15], [0x80, 92, 0], [0x90, 92, 25])], [None, (0, False), (0, True)])       # nur gestreift

    def test_push_display_und_regler(self):
        from midi_pulte import ableton_push as p
        for text in ("", "Bühne\x00", "x" * 99):
            self.gueltig(p.schirm(3, text))
            self.assertEqual((len(p.schirm(3, text)), p.schirm(3, text)[4:8]), (77, [0x1B, 0, 0x45, 0]))
        m, roh = Midi.__new__(Midi), [[0xB0, 71, 3], [0xB0, 78, 126], [0xB0, 79, 127], [0xB0, 71, 0], [0x90, 0, 127]]
        m.profil, m._auf_in = p, mock.Mock()
        m._auf_in.get_message.side_effect = [(r, 0.0) for r in roh] + [None]
        self.assertEqual(m.ereignisse(), [{"midi": [0xB0, 71, 3], "fader": 0, "step": 3}, {"midi": [0xB0, 78, 126], "fader": 7, "step": -2}, {"midi": [0xB0, 79, 127], "fader": 8, "step": -1},
                                          {"midi": [0xB0, 71, 0]}, {"midi": [0x90, 0, 127]}])
        self.assertTrue(m.hat_schirm)
        for m.profil in PULTE:
            self.assertEqual(m.hat_schirm, m.profil is p)

    def test_schirm_aufteilung(self):
        faders = {str(n): {"name": f"Mikrofon {n}", "level": n * 14, "max": 100} for n in range(8)}
        z = schirm.zeilen("verbunden", raum="Großer Saal im Erdgeschoss", laeuft=True, daten={"faders": {**faders, "3": {"name": "Weg", "level": None}}, "scene": "Café", "zone": "Tisch", "held": True, "left": 1}, gedreht={2: 30})
        self.assertEqual({len(x) for x in z}, {68})
        self.assertEqual(z[0], "Mikrofon Mikrofon30 %     Weg     Mikrofon MikrofonMikrofon Mikrofon")
        self.assertEqual(z[1], "[      ] [=     ][==    ]   ---   [===   ] [====  ][===== ] [======]")
        self.assertEqual(z[2], "Grosser Sa LAEUFT" "Szene: Cafe      " "Halt: Tisch      " "noch 1 min       ")
        lang = {"fault": ["A" * 50, "B" * 50], "warn": ["w"]}
        a, b = (schirm.zeilen("verbunden", daten=lang, zeit=t)[3] for t in (0, 2))
        self.assertEqual((len(a), a[:12], b[0], b[1:3]), (68, "Stoerung: AA", "A", "AA"))
        self.assertIn("Fault: ", schirm.zeilen("verbunden", daten=lang, deutsch=False)[3])
        self.assertIn("Raum fehlt", schirm.zeilen("verbunden", raum_ok=False)[3])
        zeigt = lambda lines, **mehr: schirm.zeilen("verbunden", daten={"lines": lines, "scene": "S", "faders": faders, **mehr}, taste="Start")
        self.assertEqual(zeigt(["", "", "", ""]), zeigt(None))                                   # leer = automatisch
        self.assertEqual([x.strip() for x in zeigt(["Grüße", "b", "c", "d"])], ["Gruesse", "b", "c", "d"])
        self.assertTrue(zeigt(["", "", "", "d"], fault=["weg"])[3].startswith("Stoerung: weg"))   # Stoerung geht vor
        for kaputt in ("x", [1, None], ["y" * 200] * 9, [["z"]]):
            self.assertEqual([len(x) for x in zeigt(kaputt)], [68] * 4)
        for zustand in ("start", "getrennt", "abgelehnt", "leer"):
            for deutsch in (True, False):
                z = schirm.zeilen(zustand, deutsch=deutsch)
                self.assertTrue(z[1].strip() and {len(x) for x in z} == {68})
        self.assertEqual(set(schirm.DE), set(schirm.EN))

    def test_jedes_pult(self):
        self.assertEqual({p.__name__.split(".")[-1] for p in PULTE}, set(self.GERAETE))
        for p in PULTE:
            port, zahl, *proben = self.GERAETE[p.__name__.split(".")[-1]]
            with self.subTest(p.NAME):
                self.assertEqual([q.NAME for q in PULTE if q.passt(port)], [p.NAME])           # genau ein Profil je Geraet
                nummern = sorted(p.TASTEN.values())
                self.assertEqual((len(nummern), len(set(nummern))), (zahl, zahl))
                self.assertTrue(0 <= nummern[0] and nummern[-1] < 80)
                for n, m in proben:
                    self.assertEqual(p.taste(m), (n, True))
                    self.assertEqual(p.taste([m[0], m[1], 0]), (n, False))
                    if m[0] < 0xA0:
                        self.assertEqual(p.taste([m[0] - 0x10, m[1], 64]), (n, False))
                for fremd in ([0xF8], [0xE0, 1, 1], [0xB5, 99, 1]):
                    self.assertIsNone(p.taste(fremd))
                for n in range(80):
                    if n >= 64 and p.NAME != "Akai APC mini mk2":
                        break                                             # Randtasten gibt es nur dort
                    for farbe in FARBEN | {"unbekannt"}:
                        bild = {art: p.lampe(n, farbe, art) for art in ("aus", "schwach", "hell", "blinkt")}
                        if n not in nummern:
                            self.assertEqual(list(bild.values()), [[]] * 4)
                            continue
                        self.assertNotEqual(bild["hell"], bild["aus"])
                        self.assertNotEqual(bild["hell"], bild["schwach"])
                        if n in getattr(p, "DIMMBAR", ()):
                            bild["gedimmt"] = p.lampe(n, farbe, "gedimmt")
                            self.assertNotIn(bild["gedimmt"], (bild["aus"], bild["schwach"], bild["hell"]))
                        if not getattr(p, "SELBST_BLINKEN", False):
                            self.assertNotIn(bild["blinkt"], (bild["aus"], bild["schwach"], bild["hell"]))
                        for m in sum(bild.values(), []):
                            self.gueltig(m)
                for m in (*getattr(p, "START", ()), *getattr(p, "ENDE", ())):
                    self.gueltig(m)

    def test_helligkeit_je_geraet(self):
        from midi_pulte import apc_key25_mk2 as apc, apc_mini_mk2 as mini, ableton_push as push
        from midi_pulte._hilfe import rgb
        self.assertEqual([apc.lampe(0, "red", "hell", p)[0][0] & 15 for p in (100, 90, 75, 65, 50, 25, 10, 2)], [6, 5, 4, 3, 2, 1, 0, 0])
        self.assertEqual((apc.lampe(0, "green", "hell"), apc.lampe(0, "green", "schwach")), ([[0x96, 32, 21]], [[0x96, 32, 23]]))
        self.assertEqual(mini.lampe(0, "red", "hell"), [[0xF0, 0x47, 0x7F, 0x4F, 0x24, 0, 8, 56, 56, 1, 127, 0, 0, 0, 0, 0xF7]])
        self.assertEqual(push.lampe(0, "red", "hell"), [[0xF0, 0x47, 0x7F, 0x15, 4, 0, 8, 56, 0, 15, 15, 0, 0, 0, 0, 0xF7]])
        gruen = lambda art, p: push.lampe(0, "green", art, p)[0][11] * 16 + push.lampe(0, "green", art, p)[0][12]
        for art in ("hell", "schwach"):                                                      # am Push ist 10 % so hell wie sonst 35 %, 100 % bleibt
            self.assertEqual([gruen(art, p) for p in (1, 10, 100)], [rgb("green", art, p)[1] for p in (35, 35, 100)])
            werte = [gruen(art, p) for p in range(100, 9, -10)]
            self.assertEqual(werte, sorted(set(werte), reverse=True))
        for art in ("hell", "schwach"):                                                      # jeder Schritt am Regler wird dunkler, nie ganz aus
            werte = [rgb("green", art, p)[1] for p in range(100, 9, -10)]
            self.assertEqual((werte, werte[-1] > 0), (sorted(werte, reverse=True), True))
            self.assertGreaterEqual(len(set(werte)), 8)
        self.assertTrue(all(rgb("blue", "hell", p)[2] >= 4 * rgb("blue", "schwach", p)[2] for p in (2, 10, 50, 100)))
        for p in PULTE:
            if hasattr(p, "HELLIGKEIT"):
                for farbe in FARBEN:
                    for prozent in (1, 10, 25, 50, 100):                                      # immer drei verschiedene Bilder
                        bilder = [p.lampe(0, farbe, a, prozent) for a in ("aus", "schwach", "hell")]
                        self.assertEqual(len({repr(b) for b in bilder}), 3, (p.NAME, farbe, prozent))
                        for m in sum(bilder, []):
                            self.gueltig(m)
                self.assertNotEqual(p.lampe(0, "red", "hell", 25), p.lampe(0, "red", "hell", 100))

    def gueltig(self, m):
        self.assertGreaterEqual(m[0], 0x80)
        innen = m[1:-1] if m[0] == 0xF0 else m[1:]
        self.assertTrue(all(0 <= b <= 127 for b in innen), m)
        self.assertTrue(m[-1] == 0xF7 if m[0] == 0xF0 else len(m) == (2 if m[0] & 0xF0 == 0xC0 else 3), m)

    def test_warte_animation_auf_jedem_pult(self):
        m = Midi.__new__(Midi)
        for m.profil in PULTE:
            with self.subTest(m.profil.NAME):
                felder, bilder = m.felder, []
                for i in range(200):                                              # 10 Sekunden
                    b = warten.bild(felder, i / 20, "cyan", "blue", m.dimmbar, m.kann_schwach)
                    for n, was in b.items():
                        self.assertNotEqual(m.profil.lampe(n, *was), m.profil.lampe(n, "white", "aus"))          # leuchtet wirklich
                    bilder.append(b)
                feld = {n for n in felder if n < 64}
                self.assertEqual({n for b in bilder for n in b}, feld)            # jede Taste kommt einmal dran
                self.assertIn({}, bilder)                                         # und zwischendurch ist Pause
                self.assertLess(max(sum(a == "hell" for _, a in b.values()) for b in bilder), 20)
                wechsel = sum(a.get(n) != b.get(n) for a, b in zip(bilder, bilder[1:]) for n in feld)
                self.assertLess(wechsel / 10, 80)                                 # wenige MIDI-Nachrichten je Sekunde
        self.assertEqual(warten.bild([], 1, "cyan", "blue"), {})

    def test_farben_fuer_den_lampentest(self):
        m, farben = Midi.__new__(Midi), {}
        for m.profil in PULTE:
            farben[m.profil.__name__.split(".")[-1]] = m.testfarben
        self.assertEqual(farben["apc_mini_mk2"], ["red", "green", "blue", "white"])
        self.assertEqual(farben["launchpad_x"], ["red", "green", "blue", "white"])
        self.assertEqual(farben["apc40"], ["red", "green", "white"])                 # kein Blau, Weiss wird Gelb
        self.assertEqual(farben["nanokontrol2"], ["red"])                            # einfarbig: einmal alles an

    def test_falsche_anschluesse(self):
        for name in ("MIDIIN2 (APC mini mk2)", "APC mini mk2:APC mini mk2 APC mini mk2 Notes", "APC mini", "APC Key 25 mk2", "LPX MIDI",
                     "LCXL3 1 MIDI", "Traktor Kontrol X1 MK2", "Faderfox PC4", "Microsoft GS Wavetable Synth"):
            self.assertIsNone(profil_fuer(name), name)
        for name in ("APC mini mk2:APC mini mk2 APC mini mk2 Contr", "Launchpad X:Launchpad X LPX MIDI In", "LCXL3 1:LCXL3 1 LCXL3 1 DAW In"):
            self.assertIsNotNone(profil_fuer(name), name)

    def test_ereignisse(self):
        m, roh = Midi.__new__(Midi), [[0x90, 56, 127], [0x80, 56, 0], [0xB0, 48, 90], [0xB0, 56, 1], [0x90, 122, 127], [0xF8], [0xF0, 1, 2, 0xF7]]
        m.profil, m._auf_in = next(p for p in PULTE if p.NAME == "Akai APC mini mk2"), mock.Mock()
        m._auf_in.get_message.side_effect = [(r, 0.0) for r in roh] + [None]
        self.assertEqual(m.ereignisse(), [{"midi": [0x90, 56, 127], "key": 0, "down": True}, {"midi": [0x80, 56, 0], "key": 0, "down": False},
                                          {"midi": [0xB0, 48, 90], "fader": 0, "value": 90}, {"midi": [0xB0, 56, 1], "fader": 8, "value": 1}, {"midi": [0x90, 122, 127]}])
        self.assertEqual((m.modell, m.felder, list(m.dimmbar)), ("Akai APC mini mk2", list(range(80)), list(range(64))))

    def test_ein_und_ausgang_finden(self):
        """Anschluesse mit verschiedenen Namen, Start- und Endmeldung"""
        gesendet, offen = [], []

        class Port:
            namen = ()

            def get_ports(self):
                return list(self.namen)

            def open_port(self, i):
                offen.append(self.namen[i])

            def send_message(self, m):
                gesendet.append(m)

            def close_port(self):
                pass

            delete = close_port

        class Ein(Port):
            namen = ("LPX MIDI 0", "MIDIIN2 (LPX MIDI) 1", "Traktor Kontrol X1 - 1 Input 2")

        class Aus(Port):
            namen = ("Microsoft GS Wavetable Synth 0", "LPX MIDI 1", "MIDIOUT2 (LPX MIDI) 2", "Traktor Kontrol X1 - 1 Output 3")

        with mock.patch.dict(sys.modules, rtmidi=mock.Mock(MidiIn=Ein, MidiOut=Aus)):
            m = Midi()
            self.assertTrue(m.oeffnen(""))
            self.assertEqual(offen, ["MIDIOUT2 (LPX MIDI) 2", "MIDIIN2 (LPX MIDI) 1"])
            self.assertEqual((gesendet[-1][-2], m.selbst_blinken), (1, False))
            self.assertTrue(m.oeffnen("Traktor Kontrol X1 - 1 Input"))
            self.assertEqual((gesendet[-1][-2], m.selbst_blinken), (0, True))                    # Launchpad wieder normal
            self.assertEqual(offen[-2:], ["Traktor Kontrol X1 - 1 Output 3", "Traktor Kontrol X1 - 1 Input 2"])
            self.assertFalse(m.oeffnen("gibt es nicht"))


if __name__ == "__main__":
    unittest.main()
