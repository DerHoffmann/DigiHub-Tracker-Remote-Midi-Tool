"""Stream Deck gegen ein nachgestelltes USB-Geraet: Protokoll aus dem Paket streamdeck, Tracker ueber echtes HTTP.   python tests/test_streamdeck.py"""
import io
import os
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageChops  # noqa: E402
from StreamDeck.Devices.StreamDeckMini import StreamDeckMini  # noqa: E402
from StreamDeck.Devices.StreamDeckOriginalV2 import StreamDeckOriginalV2  # noqa: E402
from StreamDeck.ImageHelpers import PILHelper  # noqa: E402

import test_pult  # noqa: E402
from pult import kern, streamdeck  # noqa: E402

bis = test_pult.bis


class FakeUsb:
    """Setzt die USB-Pakete wieder zu Bildern zusammen, wie es das Geraet tut"""

    def __init__(self, mini):
        self.mini, self.steckt, self.offen, self.bilder, self.teile, self.rein, self.hell, self.neustart = mini, True, False, {}, {}, [], None, 0

    def open(self):
        self.offen = True

    def close(self):
        self.offen = False

    def connected(self):
        return self.steckt

    def write(self, d):
        d = bytes(d)
        if not self.steckt:
            raise OSError("weg")
        assert len(d) == 1024 and self.offen
        if d[1] == 0:
            return len(d)
        k, seite, ende, inhalt = (d[5] - 1, d[2], d[4], d[16:]) if self.mini else (d[2], d[6], d[3], d[8:8 + d[4] + d[5] * 256])
        assert seite == len(self.teile.setdefault(k, []))
        self.teile[k].append(inhalt)
        if ende:
            self.bilder[k] = b"".join(self.teile.pop(k))
        return len(d)

    def write_feature(self, d):
        if not self.steckt:
            raise OSError("weg")
        if bytes(d[:2]) in (b"\x0b\x63", b"\x03\x02"):
            self.neustart += 1
        else:
            self.hell = d[5] if self.mini else d[2]

    def read(self, laenge):
        return self.rein.pop(0) if self.rein else None

    def druck(self, k, an, anzahl):
        self.rein.append(bytes(1 if self.mini else 4) + bytes(an and i == k for i in range(anzahl)))

    def sicht(self, k):
        """So sieht man die Taste am Geraet"""
        b = Image.open(io.BytesIO(self.bilder[k])).convert("RGB")
        if self.mini:
            return b.transpose(Image.Transpose.FLIP_TOP_BOTTOM).rotate(-90)
        return b.rotate(180)


def gleich(a, b):
    return ImageChops.difference(a.convert("L"), b.convert("L")).getextrema()[1] < 40          # JPEG verfaelscht vor allem Farben, die Helligkeit kaum


class Zeichnen(unittest.TestCase):
    def test_drehen_wie_das_paket(self):
        for art, px in ((StreamDeckMini, 80), (StreamDeckOriginalV2, 72)):
            g = art(FakeUsb(art is StreamDeckMini))
            bild = streamdeck.kachel("Oben links", "x", "blue", "hell", px)
            self.assertEqual(streamdeck._fuers_geraet(("Oben links", "x", "blue", "hell", 0), px, g.KEY_IMAGE_FORMAT, g.KEY_FLIP, g.KEY_ROTATION), bytes(PILHelper.to_native_key_format(g, bild)))

    def test_texte_passen_immer(self):
        lang = ["Start", "Rednerpult rechts außen", "Donaudampfschifffahrtsgesellschaft", "ÄÖÜß éçñ", "W" * 60, "a b c d e f g h i j k l m n o p", " ", "Szene: " * 20]
        for px in (72, 80, 96):
            for t, zeichen in [(t, c) for t in lang for c in (0, streamdeck.SYMBOLE["hold"][1])]:
                for z in ("", "gehalten", "Mikrofon ausgefallen · Kamera 1 nicht erreichbar"):
                    b = streamdeck.kachel(t, z, "blue", "schwach", px, zeichen)
                    rand = [b.getpixel((x, y)) for x in (4, px - 5) for y in range(12, px - 12)] + [b.getpixel((x, y)) for y in (4, px - 5) for x in range(12, px - 12)]
                    self.assertEqual(len(set(rand)), 1, (px, t, z))          # nichts ragt bis an den Rand

    def test_umlaute_sind_in_der_schrift(self):
        f = streamdeck._schrift(20)
        self.assertEqual([c for c in "ÄÖÜäöüßéèçñ…·–€✔" if bytes(f.getmask(c)) == bytes(f.getmask("\u0378"))], [])

    def test_symbole_sind_in_der_schrift(self):
        f = streamdeck._schrift(24, "elgato-icons.ttf")
        fehlt = bytes(f.getmask("\u0378"))
        self.assertEqual([k for k, paar in streamdeck.SYMBOLE.items() for c in paar if f.getmask(chr(c)).getbbox() is None or bytes(f.getmask(chr(c))) == fehlt], [])

    def test_symbol_nach_der_aufgabe(self):
        for fn, titel, soll in (("start", "Start", "start"), ("stop", "Stopp", "stop"), ("stop", "Record", "rec"), ("stop", "Standby", "standby"), ("vmix", "Overlay 3", "overlay"), ("vmix", "Bus A stumm", "sound"),
                                ("vmix", "Preview", "preview"), ("vmix", "Eigener Name", "vmix"), ("stop", "Eigener Name", ""), ("gibt es noch nicht", "x", ""), ("", "Keine Verbindung", "")):
            self.assertEqual(streamdeck.symbol(fn, titel), soll, titel)
        d = object.__new__(streamdeck.Deck)
        def zeigt(fn, titel, art):
            d._tafel, d._lampen = {"texte": {0: (titel, "", "red", fn)}}, {0: ("red", art)}
            return [d._soll(0, hell)[4] for hell in (True, False)]
        s = streamdeck.SYMBOLE
        self.assertEqual(zeigt("hold", "Bühne", "schwach"), [s["hold"][0]] * 2)
        self.assertEqual(zeigt("hold", "Bühne", "hell"), [s["hold"][1]] * 2)                 # aktiv, aber nicht gehalten
        self.assertEqual(zeigt("hold", "Bühne", "blinkt"), [s["held"][1]] * 2)               # Schloss flackert beim Blinken nicht
        self.assertEqual([zeigt("vmix", "Stumm", a)[0] for a in ("schwach", "hell")], [s["mute"][0], s["muted"][1]])

    def test_symbol_nimmt_dem_text_keinen_platz(self):
        z = streamdeck.SYMBOLE["fault"][1]
        lang = "Mikrofon ausgefallen · Kamera 1 nicht erreichbar"
        for px in (72, 80, 96):
            self.assertEqual(streamdeck.kachel("Fehler", lang, "red", "hell", px, z).tobytes(), streamdeck.kachel("Fehler", lang, "red", "hell", px).tobytes())
            for t, u in (("Präsentation", "Szene"), ("Auto Tracking", "PTZ 1 · an"), ("Rednerpult", "gehalten")):
                self.assertNotEqual(streamdeck.kachel(t, u, "red", "hell", px, z).tobytes(), streamdeck.kachel(t, u, "red", "hell", px).tobytes(), (t, px))


class Ablauf(unittest.TestCase):
    mini = True

    def setUp(self):
        p = mock.patch.dict(os.environ, {"DIGIHUB_PULT_ORDNER": test_pult.tempfile.mkdtemp(prefix="dh_deck_")})
        p.start()
        self.addCleanup(p.stop)
        self.u = FakeUsb(self.mini)
        self.anzahl, self.px = (6, 80) if self.mini else (15, 72)
        s = mock.patch.object(streamdeck, "suchen", lambda: [(StreamDeckMini if self.mini else StreamDeckOriginalV2)(self.u)] if self.u.steckt else [])
        s.start()
        self.addCleanup(s.stop)
        self.t = test_pult.Tracker()
        threading.Thread(target=self.t.serve_forever, daemon=True).start()
        self.addCleanup(self.t.server_close)
        self.addCleanup(self.t.shutdown)
        self.t.keys = {"0": {"fn": "start", "color": "green"}, "1": {"fn": "stop", "color": "red"}, "2": {"fn": "fault", "color": "red"}, "8": {"fn": "hold", "color": "orange"}}
        self.t.lampen = "db......d" + "." * 71
        self.t.mehr = {"screen": {"keys": {"0": "Start", "1": "Stopp: gestoppt", "2": "Fehler: ok", "8": "Bühne: Zone 1"}}}
        self.g = streamdeck.Geraete(streamdeck.OhneMidi())
        self.p = kern.Pult(self.g, {"ip": "127.0.0.1", "port": self.t.server_address[1], "midi": "", "schluessel": "geheim"})
        self.p.start()
        self.addCleanup(self.p.stop)
        self.assertTrue(bis(lambda: self.p.test_farben and time.monotonic() - self.p.test_beginn > 4 * kern.LAMPENTEST_S + 0.2))          # Lampentest nach dem Einstecken
        self.assertTrue(self.zeigt(1, "Stopp", "gestoppt", "red", "hell"))

    def taste(self, n):
        return n // 8 * (3 if self.mini else 5) + n % 8

    def zeigt(self, n, *was, zeit=6):
        titel, _, _, art = was
        name = streamdeck.symbol(self.t.keys.get(str(n), {}).get("fn", ""), titel)
        if name == "hold" and self.t.lampen[n] == "h":
            name = "held"
        zeichen = streamdeck.SYMBOLE[name][art == "hell" or self.t.lampen[n] == "h"] if name else 0
        ziel, k = streamdeck.kachel(*was, self.px, zeichen), self.taste(n)
        return bis(lambda: k in self.u.bilder and gleich(self.u.sicht(k), ziel), zeit)

    def druck(self, n, an):
        self.u.druck(self.taste(n), an, self.anzahl)

    def test_bilder_und_meldung_an_den_tracker(self):
        self.assertTrue(self.zeigt(0, "Start", "", "green", "schwach"))
        self.assertTrue(self.zeigt(2, "Fehler", "ok", "red", "aus"))
        self.assertTrue(self.zeigt(8, "Bühne", "Zone 1", "orange", "schwach"))
        self.assertTrue(self.zeigt(9, "", "", "white", "aus"))
        g = self.t.gemeldet
        self.assertEqual((g["apc"], g["model"], g["display"]), (True, "Elgato Stream Deck" + " Mini" * self.mini, True))
        self.assertEqual([i for i, x in enumerate(g["fields"]) if x == "1"], [0, 1, 2, 8, 9, 10] if self.mini else [*range(5), *range(8, 13), *range(16, 21)])

    def test_druecken_und_stopp_halten(self):
        self.druck(8, True)
        self.druck(8, False)
        self.assertTrue(bis(lambda: self.t.befehle == [(8, "a", False)]))
        self.druck(1, True)
        time.sleep(0.5)
        self.druck(1, False)
        time.sleep(0.8)
        self.assertEqual(len(self.t.befehle), 1)
        self.druck(1, True)
        self.assertTrue(bis(lambda: self.t.befehle[1:] == [(1, "a", True)]))

    def test_blinken_und_neuer_text(self):
        self.t.lampen = "dbh.....h" + "." * 71
        self.t.mehr["screen"]["keys"].update({"2": "Fehler: Mikrofon", "8": "Bühne: gehalten"})
        for art in ("hell", "schwach", "hell"):
            self.assertTrue(self.zeigt(2, "Fehler", "Mikrofon", "red", art))
        self.assertTrue(self.zeigt(8, "Bühne", "gehalten", "orange", "hell"))

    def test_abgelehnter_druck_nennt_den_grund(self):
        self.t.grund = "Zone fehlt"
        self.druck(0, True)
        self.assertTrue(bis(lambda: self.p.tafel()["texte"][0][0] == "Zone fehlt"))

    def test_ohne_verbindung_animation_und_text(self):
        self.t.status, mitte = 503, 1 if self.mini else 10
        self.assertTrue(bis(lambda: self.p.zustand == kern.GETRENNT))
        self.assertEqual(self.p.tafel()["texte"], {mitte: ("Keine Verbindung", "", "white", "")})
        time.sleep(0.3)                                           # der alte Stand muss erst weg sein
        arten, ende = set(), time.time() + 5
        while time.time() < ende:
            arten |= {(n, *was) for n, was in self.g._deck._lampen.items() if was[1] != "aus"}
            time.sleep(0.02)
        self.assertEqual({a[0] for a in arten}, set(self.g.felder))                       # der Ring laeuft ueber alle Tasten
        self.assertEqual({a[1] for a in arten}, {"cyan", "blue"})
        self.druck(0, True)
        time.sleep(0.3)
        self.druck(0, False)
        self.t.status = 200
        self.assertTrue(self.zeigt(1, "Stopp", "gestoppt", "red", "hell"))
        self.assertEqual(self.t.befehle, [])                                              # nichts nachgeholt

    def test_helligkeit_und_ruhe(self):
        self.t.mehr.update(bright=60, dim_min=5, off_min=60)
        self.assertTrue(bis(lambda: self.u.hell == 60))
        self.p.ruhe_seit = time.monotonic() - 301
        self.assertTrue(bis(lambda: self.u.hell == 15))
        self.p.ruhe_seit = time.monotonic() - 3601
        self.assertTrue(bis(lambda: self.u.hell == 0))
        self.druck(8, True)                                                               # weckt nur auf
        self.assertTrue(bis(lambda: self.u.hell == 60))
        time.sleep(0.3)
        self.assertEqual(self.t.befehle, [])

    def test_ausstecken_und_wieder_einstecken(self):
        self.u.steckt = False
        self.assertTrue(bis(lambda: self.t.gemeldet.get("apc") is False))
        self.u.bilder.clear()
        self.u.teile.clear()
        self.u.steckt = True
        self.assertTrue(self.zeigt(1, "Stopp", "gestoppt", "red", "hell"))

    def test_nur_geaendertes_wird_gesendet(self):
        time.sleep(1)
        with mock.patch.object(self.u, "write", side_effect=AssertionError) as w:
            time.sleep(1)
            self.assertFalse(w.called)


class Ablauf15(Ablauf):
    mini = False


class MidiGehtVor(unittest.TestCase):
    def test_ohne_midi_schnittstelle(self):
        import digihub_pult
        with mock.patch("pult.midi.Midi", side_effect=RuntimeError("kein ALSA")):
            with mock.patch.object(streamdeck, "suchen", lambda: [StreamDeckMini(FakeUsb(True))]):
                self.assertEqual(digihub_pult.midi_oeffnen().geraete(), [("Elgato Stream Deck Mini", True)])
            with mock.patch.object(streamdeck, "suchen", list), self.assertRaises(SystemExit):          # dann startet der Dienst neu, bis MIDI da ist
                digihub_pult.midi_oeffnen()

    def test_midi_zuerst_und_wunsch_gilt(self):
        midi, u = mock.Mock(port="APC mini mk2"), FakeUsb(True)
        midi.oeffnen.side_effect = lambda w: w in ("", "APC mini mk2")
        with mock.patch.object(streamdeck, "suchen", lambda: [StreamDeckMini(u)]):
            g = streamdeck.Geraete(midi)
            self.assertTrue(g.oeffnen(""))
            self.assertEqual((g.port, u.offen), ("APC mini mk2", False))
            self.assertTrue(g.oeffnen("Elgato Stream Deck Mini"))
            self.assertEqual((g.port, u.offen), ("Elgato Stream Deck Mini", True))
            g.schliessen()
            self.assertEqual((u.neustart, u.offen), (1, False))
            self.assertFalse(g.oeffnen("Elgato Stream Deck XL"))


if __name__ == "__main__":
    unittest.main()
