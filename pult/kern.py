"""Kern des Pult-Programms, gleich fuer Windows und Raspberry Pi.

Sechs Dinge laufen nebeneinander: die Schleife (Geraet, Lampen, Stopp-Taste), die Abfrage des Trackers (jede Sekunde), die
Befehle, die Fader, die Live-Werte und die Diagnose. So haelt ein langsamer Raumstart weder Lampen noch Abfrage auf."""

import collections
import http.client
import json
import logging
import queue
import re
import sys
import threading
import time

from pult import PULT_VERSION, diagnose, konfig, schirm, warten

ABFRAGE_S = 1.0            # Abstand der Statusabfragen
HALTEN_S = 1.0             # so lange muss Stopp gehalten werden
PAUSE_S = 60.0             # Pause, wenn der Tracker den Schluessel ablehnt
AUSFALL = 2                # so viele Abfragen muessen scheitern, bis die Verbindung als weg gilt
BLINKEN_S = 0.25           # Takt fuer Geraete, die nicht selbst blinken koennen
RUHE_PROZENT = 25          # so hell ist es nach langer Ruhe noch, gemessen an der eingestellten Helligkeit
# Der Mac weckt die Schleife oft erst nach 50 statt 15 ms, mit 12 kaeme das Bild dort zu langsam
LAMPEN_JE_TAKT = 40 if sys.platform == "darwin" else 12        # alle auf einmal verschluckt ein Geraet am Raspberry Pi, dann bleibt ein Teil vom alten Bild stehen
NACHZIEHEN_S = 0.3         # so lange nach einer Aenderung bekommt die Lampe ihren Stand noch einmal
LAMPENTEST_S = 0.4         # so lange zeigt der Lampentest jede Farbe
GRUND_S = 4.0              # so lange steht der Grund dafuer im Display
DREHEN_S = 1.5             # so lange zeigt das Display den selbst gerechneten Wert eines Drehreglers, danach wieder den vom Tracker
HINWEIS_S = 0.8            # so lange zeigt eine Taste, dass ein Befehl nicht ausgefuehrt wurde

DIAGNOSE_S = 10.0          # so oft werden die Angaben zum Rechner neu gelesen
LIVE_S = 0.1               # hoechstens so oft gehen Live-Werte und Fader an den Tracker
LIVE_MAX = 50              # Ereignisse je Anfrage
FEHLER_RUHE_S = 300.0      # danach leuchtet ohne Verbindung nur noch die Mitte ab und zu auf

FELDER = 80                # 0-63 Feld, 64-71 rechte Randspalte, 72-79 untere Randreihe
MELDER = ("fault", "warn", "ending")          # Tasten, die nur etwas anzeigen
ARTEN = {".": "aus", "d": "schwach", "b": "hell", "h": "blinkt"}
START, VERBUNDEN, GETRENNT, ABGELEHNT, LEER = "start", "verbunden", "getrennt", "abgelehnt", "leer"
ZUSTAND_TEXT = {START: ("Verbinde …", "Connecting …"), GETRENNT: ("Keine Verbindung", "No connection"), ABGELEHNT: ("Schlüssel abgelehnt", "Key refused"), LEER: ("Nicht eingerichtet", "Not set up")}          # deutsch, englisch
WARTEFARBEN = {GETRENNT: ("cyan", "blue"), ABGELEHNT: ("pink", "purple")}          # Ring und Schweif der Warte-Animation


class Abgelehnt(Exception):
    """Schluessel falsch oder Pult gesperrt"""


class Fehler(Exception):
    """Keine oder keine brauchbare Antwort. status: HTTP-Status oder 0"""

    def __init__(self, text, status=0):
        super().__init__(text)
        self.status = status


def anfrage(cfg, pfad, daten, warten=2.0):
    """Eine Anfrage an den Tracker, nie wiederholt. -> dict"""
    beginn, ergebnis = time.monotonic(), "ok"
    try:
        return _anfrage(cfg, pfad, daten, warten)
    except (Abgelehnt, Fehler) as exc:
        ergebnis = str(exc) or type(exc).__name__
        raise
    finally:
        ms = (time.monotonic() - beginn) * 1000
        if ergebnis != "ok" or ms > 300 or pfad != "/pult/status":          # der Status kommt jede Sekunde, da zaehlt nur Auffaelliges
            logging.debug("Tracker %s: %s, %.0f ms", pfad, ergebnis, ms)


def _anfrage(cfg, pfad, daten, warten):
    c = http.client.HTTPConnection(cfg["ip"], cfg["port"], timeout=2.0)
    try:
        c.connect()
        c.sock.settimeout(warten)
        c.request("POST", pfad, json.dumps(daten), {"Content-Type": "application/json", "X-Pult-Key": cfg["schluessel"], "Connection": "close"})
        r = c.getresponse()
        roh = r.read(200_000)
    except (OSError, http.client.HTTPException, UnicodeError) as exc:
        raise Fehler(str(exc) or type(exc).__name__) from None
    finally:
        c.close()
    try:
        d = json.loads(roh)
    except ValueError:
        d = None
    if not isinstance(d, dict):
        raise Fehler("Unter dieser Adresse antwortet kein DigiHub Tracker", r.status)
    if r.status == 401:
        raise Abgelehnt(str(d.get("error") or ""))
    if r.status != 200:
        raise Fehler(str(d.get("error") or f"HTTP {r.status}"), r.status)
    return d


def minuten(wert):
    """Minuten aus der Antwort des Trackers, 0 = nie, auch wenn die Angabe fehlt oder unbrauchbar ist"""
    return float(wert) if isinstance(wert, (int, float)) and not isinstance(wert, bool) and 0 < wert < 1e6 else 0.0


class Pult:
    def __init__(self, midi, cfg=None, senden=anfrage, deutsch=True):
        self.midi, self.senden, self.deutsch = midi, senden, deutsch
        self.cfg = cfg or konfig.laden()
        self.sperre = threading.RLock()
        self.ende, self.wecken = threading.Event(), threading.Event()
        self.auftraege = queue.Queue()
        self.zustand, self.meldung = START, ""
        self.name = self.raum = ""
        self.raum_ok, self.laeuft = True, False
        self.geraet_fehler, self.geraet_zuletzt = "", ""
        self.test_farben, self.test_beginn = [], 0.0
        self.midi_pause = False               # Geraet nicht anfassen, es wird gerade zurueckgesetzt
        self.rev, self.keys = konfig.belegung_laden(self.cfg)
        self.lampen = "." * FELDER
        self.dim_min = self.off_min = 0.0
        self.hell = 100                       # Helligkeit in Prozent, stellt der Tracker ein
        self.ruhe_seit = time.monotonic()     # letzter Druck oder letzte Aenderung
        self.warte_seit = time.monotonic()    # Beginn der Warte-Animation
        self.letzte = None                    # Lampen, Raum an und Belegung der letzten Antwort
        self.live = self.learn = False        # der Tracker will Live-Werte; Lernen laeuft: nichts schalten
        self.live_werte, self.live_da = collections.deque(maxlen=500), threading.Event()
        self.fader_belegt = set()             # diese Fader regeln im Tracker etwas
        self.fader_werte, self.fader_da = {}, threading.Event()       # Fader -> neuester Wert, noch nicht gesendet
        self.fader_neu = True                 # der Tracker soll die Fader neu abholen, weil Bewegungen fehlen koennen
        self.knobs, self.schritte = False, {}                         # Tracker kennt Drehregler; Regler -> Schritte, noch nicht gesendet
        self.gedreht = {}                     # Regler -> (wann, Wert fuers Display)
        self.screen = {}                      # Inhalt fuers Display vom Tracker
        self.zuletzt, self.grund = None, ("", 0.0)                    # zuletzt gedrueckte Taste; warum sie nicht ging und bis wann das dasteht
        self.schirm_kaputt = False
        self.gehalten = {}                    # Stopp-Taste -> seit wann gedrueckt
        self.hinweis = {}                     # Taste -> bis wann sie "nicht ausgefuehrt" zeigt
        self.gezeichnet = {}                  # was das Geraet gerade zeigt
        self.nachziehen = {}                  # Lampe -> wann sie noch einmal gesendet wird, falls ein Befehl verloren ging
        self.lauf = 0                         # steigt bei neuen Einstellungen: alte Antworten gelten dann nicht mehr
        self.rechner = ("", {})               # Angaben zum Rechner und der MIDI-Anschluss, zu dem sie gehoeren
        self.faeden = []

    # ------------------------------------------------------------ Bedienung von aussen
    def start(self):
        for f in (self._schleife, self._abfragen, self._befehle, self._live_senden, self._fader_senden, self._diagnose):
            t = threading.Thread(target=f, daemon=True, name=f.__name__)
            t.start()
            self.faeden.append(t)

    def stop(self):
        self.ende.set()
        self.wecken.set()
        self.live_da.set()
        self.fader_da.set()
        self.auftraege.put(None)
        for t in self.faeden:
            t.join(3)

    def einstellen(self, cfg):
        """Neues Profil, neue Adresse, Schluessel oder MIDI-Geraet. Beendet auch die Pause nach einem abgelehnten Schluessel."""
        with self.sperre:
            anderes = cfg["midi"] != self.cfg["midi"]
            anderer_raum = any(cfg.get(k) != self.cfg.get(k) for k in ("profil", "ip", "port", "schluessel"))
            self.cfg = dict(cfg)
            self.lauf += 1
            self._getrennt(START, "")
            self.name = self.raum = ""
            if anderer_raum:                                  # vom alten Raum bleibt nichts uebrig, auch wenn dessen Belegung zufaellig gleich heisst
                logging.info("Profile %s", cfg.get("profil", 1))
                self.rev, self.keys, self.lampen, self.letzte = "", {}, "." * FELDER, None
                self.zuletzt, self.grund, self.screen, self.knobs = None, ("", 0.0), {}, False
                self.raum_ok, self.laeuft, self.hell, self.dim_min, self.off_min = True, False, 100, 0.0, 0.0
                self.hinweis.clear()
            if anderes:
                self.midi.schliessen()
                self.gezeichnet = {}
        self.wecken.set()

    def neu_laden(self):
        """Belegung noch einmal holen und alle Lampen neu setzen. Geaendertes kommt auch ohne das nach einer Sekunde."""
        with self.sperre:
            self.rev, self.gezeichnet = "", {}
            self.gehalten.clear()
            self._aktiv()
        self.wecken.set()

    def midi_freigeben(self, frei):
        """Geraet loslassen, zum Beispiel fuer einen USB-Reset, oder wieder benutzen"""
        with self.sperre:
            self.midi_pause = frei
            if frei:
                self.midi.schliessen()
                self.gezeichnet = {}
                self.gehalten.clear()

    def stand(self):
        with self.sperre:
            return {"zustand": self.zustand, "meldung": self.meldung, "name": self.name, "raum": self.raum, "raum_ok": self.raum_ok,
                    "laeuft": self.laeuft, "geraet": self.midi.port, "geraet_fehler": self.geraet_fehler}

    # ------------------------------------------------------------ Ruhe und Dimmen
    def _aktiv(self):
        self.ruhe_seit = time.monotonic()

    def stufe(self):
        """"" = normal, "gedimmt" oder "aus": so weit sind die Lampen nach langer Ruhe heruntergefahren"""
        ruhe = (time.monotonic() - self.ruhe_seit) / 60
        if self.zustand != VERBUNDEN:
            return ""
        return "aus" if 0 < self.off_min <= ruhe else "gedimmt" if 0 < self.dim_min <= ruhe else ""

    # ------------------------------------------------------------ Tasten
    def ereignis(self, e):
        """Alles, was vom MIDI-Geraet kommt: Tasten, Fader und Unbekanntes"""
        with self.sperre:
            dunkel = self.stufe() == "aus"
            logging.debug("MIDI: %s", e)
            self._aktiv()
            self.test_farben = []                             # wer schon drueckt, soll den echten Stand sehen
            if self.zustand == VERBUNDEN and (self.live or self.learn):
                self.live_werte.append(e)
                self.live_da.set()
            if "step" in e:                                   # Drehregler, wirkt auch aus dem Dunkeln sofort
                if self.zustand == VERBUNDEN and self.knobs and not self.learn and e["fader"] in self.fader_belegt:
                    self._drehen(e["fader"], e["step"])
            elif "fader" in e:                                # wirkt auch aus dem Dunkeln sofort
                if self.zustand != VERBUNDEN or self.learn:
                    self.fader_neu = True
                elif e["fader"] in self.fader_belegt:
                    self.fader_werte[e["fader"]] = e["value"]
                    self.fader_da.set()
            if "key" in e:
                if not (dunkel and e["down"]):                # ganz dunkel: der erste Druck weckt nur auf
                    self.taste(e["key"], e["down"])
                self.gezeichnet.pop(e["key"], None)           # manche Geraete schalten beim Druecken ihre Lampe selbst um

    def _drehen(self, n, schritte):
        self.schritte[n] = self.schritte.get(n, 0) + schritte
        self.fader_da.set()
        f = self.screen.get("faders")
        f = f.get(str(n)) if isinstance(f, dict) else None
        if not isinstance(f, dict) or type(f.get("level")) is not int:
            return
        jetzt, oben = time.monotonic(), f["max"] if type(f.get("max")) is int else 100
        wann, alt = self.gedreht.get(n, (-99.0, 0))
        alt = alt if jetzt - wann < DREHEN_S else f["level"]          # gleiche Rechnung wie im Tracker, damit die Anzeige sofort mitgeht
        self.gedreht[n] = jetzt, max(0, alt + schritte) if schritte < 0 else max(alt, min(oben, alt + schritte))

    def taste(self, nr, gedrueckt):
        """Kommt vom MIDI-Geraet. Ohne Verbindung passiert nichts, und es wird auch nichts nachgeholt."""
        with self.sperre:
            if not gedrueckt:
                self.gehalten.pop(nr, None)
                return
            if self.zustand != VERBUNDEN or self.learn or self.lampen[nr] == ".":
                return
            fn = self.keys.get(str(nr), {}).get("fn")
            self.zuletzt, self.grund = str(nr), ("", 0.0)
            if fn == "stop":
                self.gehalten[nr] = time.monotonic()
            elif fn and fn not in MELDER:
                self._auftrag(nr, False)

    def _auftrag(self, nr, gehalten):
        self.auftraege.put((self.lauf, self.rev, nr, gehalten))

    def _befehle(self):
        while True:
            a = self.auftraege.get()
            if a is None or self.ende.is_set():
                return
            lauf, rev, nr, gehalten = a
            with self.sperre:
                if lauf != self.lauf or rev != self.rev or self.zustand != VERBUNDEN or self.learn:
                    continue                                  # inzwischen getrennt, neu belegt oder Lernen: verfaellt
                cfg = self.cfg
            try:
                r = self.senden(cfg, "/pult/befehl", {"key": nr, "rev": rev, "held": gehalten}, 20.0)
                fehler = "ignored" if r.get("ignored") else ""
            except Abgelehnt as exc:
                self._abgelehnt(lauf, str(exc))
                continue
            except Fehler as exc:
                fehler = str(exc)
            if fehler:
                logging.warning("Button %d not carried out: %s", nr, fehler)
                with self.sperre:
                    if lauf != self.lauf:                     # inzwischen anderes Profil: die Taste gehoert jetzt zu etwas anderem
                        continue
                    self.hinweis[nr] = time.monotonic() + HINWEIS_S
                    if fehler != "ignored":                   # ein Doppeldruck braucht keine Erklaerung
                        self.grund = fehler, time.monotonic() + GRUND_S
            self.wecken.set()                                 # Lampen gleich nachziehen

    # ------------------------------------------------------------ Fader
    def _fader_weg(self):
        """Fader nicht mehr senden, bis der Tracker sie wieder nennt. Danach muss er sie neu abholen."""
        self.fader_belegt, self.fader_neu = set(), True
        self.fader_werte.clear()
        self.schritte.clear()
        self.gedreht.clear()

    def _fader_senden(self):
        while not self.ende.is_set():
            self.fader_da.wait()
            self.fader_da.clear()
            while not self.ende.is_set():
                with self.sperre:
                    if not self.fader_werte and not self.schritte:
                        break
                    cfg, lauf = self.cfg, self.lauf
                    if self.schritte:                         # ein Geraet hat Fader oder Drehregler, nie beides
                        pfad, daten = "/pult/regler", {"rev": self.rev, "steps": {str(n): w for n, w in sorted(self.schritte.items())}}
                        self.schritte.clear()
                    else:
                        pfad, daten = "/pult/fader", {"rev": self.rev, "values": {str(n): w for n, w in sorted(self.fader_werte.items())}}
                        if self.fader_neu:
                            daten["reset"] = True
                        self.fader_neu = False
                        self.fader_werte.clear()
                beginn = time.monotonic()
                try:
                    self.senden(cfg, pfad, daten, 2.0)
                except Abgelehnt as exc:
                    self._abgelehnt(lauf, str(exc))
                except Exception as exc:                      # nie wiederholen, der Wert ist verloren
                    logging.info("Faders: %s", exc)
                    with self.sperre:
                        self.fader_neu = True
                        if getattr(exc, "status", 0) in (404, 409) and lauf == self.lauf:          # Belegung geaendert, Lernen oder vMix aus
                            self._fader_weg()
                            self.wecken.set()
                self.ende.wait(max(0.0, LIVE_S - (time.monotonic() - beginn)))

    # ------------------------------------------------------------ Live-Werte und Lernen
    def _modus(self, d):
        """live und learn aus einer Antwort des Trackers uebernehmen"""
        self.live, learn = d.get("live") is True, d.get("learn") is True
        if learn and not self.learn:
            self._verwerfen()
        self.learn = learn
        if not (self.live or learn):
            self.live_werte.clear()

    def _live_paket(self):
        """Die naechsten Ereignisse. Von jedem Fader reicht der letzte Wert."""
        paket, fader = [], set()
        for e in reversed(self.live_werte):
            if e.get("fader") not in fader:
                paket.append(e)
            if "fader" in e:
                fader.add(e["fader"])
        paket.reverse()
        self.live_werte.clear()
        self.live_werte.extend(paket[LIVE_MAX:])
        return paket[:LIVE_MAX]

    def _live_senden(self):
        while not self.ende.is_set():
            self.live_da.wait()
            self.live_da.clear()
            while not self.ende.is_set():
                with self.sperre:
                    cfg, lauf, paket = self.cfg, self.lauf, self._live_paket()
                if not paket:
                    break
                beginn = time.monotonic()
                try:
                    d = self.senden(cfg, "/pult/live", {"events": paket}, 2.0)
                    with self.sperre:
                        if lauf == self.lauf and self.zustand == VERBUNDEN:
                            self._modus(d)
                except (Abgelehnt, Fehler):                   # nur Anzeige: verwerfen, die Statusabfrage merkt es selbst
                    pass
                except Exception:
                    logging.exception("Live")
                self.ende.wait(max(0.0, LIVE_S - (time.monotonic() - beginn)))

    # ------------------------------------------------------------ Diagnose
    def _diagnose(self):
        while not self.ende.is_set():
            port = self.midi.port
            try:
                self.rechner = port, diagnose.lesen(port)
            except Exception as exc:                          # nur Anzeige im Tracker, darf nie stoeren
                logging.info("Diagnosis: %s", exc)
            self.ende.wait(DIAGNOSE_S)

    def _sys(self):
        port, werte = self.rechner
        out = {k: v for k, v in werte.items() if k != "usb_ma" or port == self.midi.port}
        if self.geraet_fehler:
            out["error"] = self.geraet_fehler[:200]
        return out

    # ------------------------------------------------------------ Tracker abfragen
    def _getrennt(self, zustand, meldung):
        if zustand != self.zustand:
            logging.info("State: %s %s", zustand, meldung)
            self._aktiv()
            self.warte_seit = self.ruhe_seit
        self.zustand, self.meldung = zustand, meldung
        self._modus({})
        self._verwerfen()

    def _verwerfen(self):
        """Gehaltene und wartende Tastendruecke und Fader verwerfen"""
        self._fader_weg()
        self.gehalten.clear()
        while True:
            try:
                a = self.auftraege.get_nowait()
            except queue.Empty:
                break
            if a is None:
                self.auftraege.put(None)
                break

    def _abgelehnt(self, lauf, meldung):
        with self.sperre:
            if lauf == self.lauf:
                self._getrennt(ABGELEHNT, meldung)

    def _abfragen(self):
        fehlt = 0
        while not self.ende.is_set():
            self.wecken.clear()
            with self.sperre:
                cfg, lauf, rev = self.cfg, self.lauf, self.rev
                melden = {"apc": bool(self.midi.port), "device": self.midi.port, "rev": rev, "version": PULT_VERSION, "model": self.midi.modell, "faders": True, "bright": getattr(self.midi, "helligkeit", ""), "sys": self._sys(),
                          "knobs": True, "display": bool(self.midi.port) and (getattr(self.midi, "hat_schirm", False) or getattr(self.midi, "hat_tafel", False)), "lang": "de" if self.deutsch else "en"}
                if self.midi.port:
                    da = set(self.midi.felder)
                    melden["fields"] = "".join("1" if n in da else "0" for n in range(FELDER))
            beginn, pause = time.monotonic(), ABFRAGE_S
            if not cfg["ip"] or not cfg["schluessel"]:
                with self.sperre:
                    if lauf == self.lauf:
                        self._getrennt(LEER, "")
            else:
                try:
                    d = self.senden(cfg, "/pult/status", melden, 2.0)
                    neu = self.senden(cfg, "/pult/belegung", {}, 2.0) if d.get("rev") != rev else None
                    self._uebernehmen(lauf, d, neu)
                    fehlt = 0
                    if neu:
                        pause = 0.05                          # gleich melden, dass die neue Belegung da ist
                except Abgelehnt as exc:
                    self._abgelehnt(lauf, str(exc))
                except Fehler as exc:
                    fehlt += 1
                    with self.sperre:
                        if lauf == self.lauf and (fehlt >= AUSFALL or self.zustand != VERBUNDEN):
                            self._getrennt(GETRENNT, str(exc))
                except Exception:
                    logging.exception("Request")
            with self.sperre:
                abgelehnt = self.zustand == ABGELEHNT and lauf == self.lauf
            if abgelehnt:
                ziel = time.monotonic() + PAUSE_S             # nur neue Einstellungen beenden die Pause frueher
                while not self.ende.is_set() and self.lauf == lauf and time.monotonic() < ziel:
                    self.wecken.wait(min(1.0, max(0.01, ziel - time.monotonic())))
                    self.wecken.clear()
            else:
                self.wecken.wait(max(0.05, pause - (time.monotonic() - beginn)))

    def _uebernehmen(self, lauf, d, neu):
        lampen = d.get("lamps")
        if not isinstance(lampen, str) or len(lampen) not in (64, FELDER) or neu is not None and not isinstance(neu.get("keys"), dict):
            raise Fehler("Unerwartete Antwort vom Tracker")
        with self.sperre:
            if lauf != self.lauf:
                return
            if neu is not None:
                try:
                    for e in self.midi.ereignisse():          # noch nicht abgeholte Tasten gehoeren zur alten Belegung
                        self.ereignis(e)
                except Exception as exc:                      # gerade ausgesteckt, das behandelt die Schleife
                    logging.info("MIDI: %s", exc)
                self.rev, self.keys = str(neu.get("rev") or ""), neu["keys"]
                self._fader_weg()
                self.zuletzt = None
                self.gehalten.clear()                         # eine schon gedrueckte Taste loest nichts Neues aus
                logging.info("New layout %s loaded", self.rev)
                try:
                    konfig.belegung_speichern(self.cfg, self.rev, self.keys)
                except OSError as exc:
                    logging.warning("Layout not saved: %s", exc)
            hell = d.get("bright")
            self.hell = hell if type(hell) is int and 10 <= hell <= 100 else 100
            bild = d["screen"] if isinstance(d.get("screen"), dict) else {}
            # Neuer Text im Display weckt auch, aber nicht, wenn nur Zahlen anders sind: Uhrzeit und Restzeit laufen von selbst weiter
            stand = (lampen, bool(d.get("running")), d.get("rev"), self.hell, re.sub(r"\d+", "0", repr(bild.get("lines"))))
            if self.zustand != VERBUNDEN or stand != self.letzte:
                self._aktiv()
            self.letzte = stand
            self.dim_min, self.off_min = minuten(d.get("dim_min")), minuten(d.get("off_min"))
            if self.zustand != VERBUNDEN or str(d.get("name") or "") != self.name:
                logging.info("Connected: %s, room %s", d.get("name"), d.get("room"))
                try:
                    konfig.name_merken(self.cfg, str(d.get("name") or "")[:80])
                except OSError as exc:
                    logging.warning("Name not saved: %s", exc)
            self.zustand, self.meldung = VERBUNDEN, ""
            self.name, self.raum = str(d.get("name") or ""), str(d.get("room") or "")
            self.raum_ok, self.laeuft = d.get("room_ok") is not False, bool(d.get("running"))
            # Gehoeren Lampen und Belegung nicht zusammen, bleibt es bis zur naechsten Abfrage dunkel
            self.lampen = lampen.ljust(FELDER, ".") if d.get("rev") == self.rev else "." * FELDER
            self._modus(d)
            self.screen, self.knobs = d["screen"] if isinstance(d.get("screen"), dict) and d.get("rev") == self.rev else {}, d.get("knobs") is True
            fader = d.get("faders") if d.get("rev") == self.rev and not self.learn else None
            fader = {n for n in fader if isinstance(n, int) and 0 <= n <= 8} if isinstance(fader, list) else set()
            if fader - self.fader_belegt:
                self.fader_neu = True
            self.fader_belegt = fader
            for n in [n for n in self.fader_werte if n not in fader]:
                del self.fader_werte[n]
            for x in (self.schritte, self.gedreht):
                for n in [n for n in x if n not in fader]:
                    del x[n]

    # ------------------------------------------------------------ Geraet und Lampen
    def bild(self):
        """Was das Geraet zeigen soll: {Taste: (Farbe, Art)}, mit Prozent dahinter, wenn es nicht ganz hell sein soll"""
        return {n: was if len(was) > 2 or was[1] == "aus" or self.hell == 100 else (*was, self.hell) for n, was in self._bild().items()}

    def _bild(self):
        felder = self.midi.felder
        schritt = int((time.monotonic() - self.test_beginn) / LAMPENTEST_S)
        if schritt < len(self.test_farben):                   # gerade angeschlossen: alle Lampen kurz pruefen
            return {n: (self.test_farben[schritt], "hell") for n in felder}
        out, jetzt = {n: ("white", "aus") for n in felder}, time.monotonic()
        if self.zustand in WARTEFARBEN:                       # nach langer Zeit nur noch die Mitte, das schont die Lampen
            return {**out, **warten.bild(felder, jetzt - self.warte_seit, *WARTEFARBEN[self.zustand], self.midi.dimmbar,
                                         getattr(self.midi, "kann_schwach", None), jetzt - self.ruhe_seit >= FEHLER_RUHE_S)}
        if self.zustand != VERBUNDEN:
            return out
        stufe, dimmbar = self.stufe(), self.midi.dimmbar
        for n in felder:
            e, art, leise = self.keys.get(str(n)), ARTEN.get(self.lampen[n], "aus"), False
            if stufe and e and not (e.get("fn") in MELDER and art == "blinkt"):          # Meldungen blinken immer hell
                art, leise = "aus" if stufe == "aus" else art, n in dimmbar      # aktiv und verfuegbar bleiben unterscheidbar
            if e and art != "aus":
                out[n] = (str(e.get("color") or "white"), art)
                if n in self.gehalten:                        # Stopp wird gehalten
                    out[n] = (out[n][0], "blinkt")
                if self.hinweis.get(n, 0) > jetzt:
                    out[n] = ("red", "blinkt")
                if leise:
                    out[n] = (*out[n], max(1, self.hell * RUHE_PROZENT // 100))
        return out

    def tafel(self):
        """Fuer Geraete mit einem Bild auf jeder Taste: Helligkeit und Texte. Ohne Verbindung steht in der Mitte, was los ist."""
        felder, jetzt = self.midi.felder, time.monotonic()
        if self.zustand != VERBUNDEN:
            mitte = felder[(len(felder) - 1) // 2] if len(felder) % 2 else 1          # gerade Zahl: oben in der Mitte
            return {"prozent": self.hell, "texte": {mitte: (ZUSTAND_TEXT[self.zustand][not self.deutsch], "", "white", "")}}
        texte, out = self.screen.get("keys"), {}
        for n in felder:
            e = self.keys.get(str(n))
            if e:
                t = texte.get(str(n)) if isinstance(texte, dict) else None
                titel, _, zeile = (t if isinstance(t, str) and t else str(e.get("fn") or "")).partition(": ")
                out[n] = titel, zeile, str(e.get("color") or "white"), str(e.get("fn") or "")
        if self.grund[0] and jetzt < self.grund[1] and self.zuletzt and int(self.zuletzt) in out:
            out[int(self.zuletzt)] = self.grund[0], "", "red", ""
        stufe = self.stufe()
        if stufe and any(was[1] == "blinkt" for was in self._bild().values()):          # eine Meldung muss man immer sehen
            stufe = ""
        return {"prozent": 0 if stufe == "aus" else max(1, self.hell * RUHE_PROZENT // 100) if stufe else self.hell, "texte": out}

    def schirm(self):
        """Die 4 Zeilen des Displays. Unbrauchbare Angaben vom Tracker duerfen das Pult nicht stoeren: dann bleibt es leer."""
        jetzt, texte = time.monotonic(), self.screen.get("keys")
        try:
            out = schirm.zeilen(self.zustand, self.name, self.raum, self.raum_ok, self.laeuft, self.screen, {n: w for n, (wann, w) in self.gedreht.items() if jetzt - wann < DREHEN_S},
                                str(texte.get(self.zuletzt) or "") if isinstance(texte, dict) else "", self.grund[0] if jetzt < self.grund[1] else "", self.stufe() == "aus", self.learn, self.deutsch, jetzt)
            self.schirm_kaputt = False
            return out
        except Exception:
            if not self.schirm_kaputt:
                logging.exception("Display")
            self.schirm_kaputt = True
            return [""] * 4

    def _schleife(self):
        naechste = 0.0
        while not self.ende.wait(0.015):
            try:
                with self.sperre:
                    jetzt = time.monotonic()
                    if jetzt >= naechste:
                        naechste = jetzt + 0.5
                        self._geraet_pruefen()
                    for e in self.midi.ereignisse():
                        self.ereignis(e)
                    for nr, seit in list(self.gehalten.items()):
                        if jetzt - seit >= HALTEN_S:
                            del self.gehalten[nr]
                            self._auftrag(nr, True)
                    if self.midi.port:
                        frei = LAMPEN_JE_TAKT
                        aus = int(jetzt / BLINKEN_S) % 2
                        selbst = getattr(self.midi, "selbst_blinken", False)
                        for n, was in self.bild().items():
                            if selbst and was[1] == "blinkt":
                                was = (was[0], "aus") if aus else (was[0], "hell", *was[2:])
                            if self.gezeichnet.get(n) != was:
                                if not frei:                  # der Rest kommt im naechsten Takt
                                    break
                                frei -= 1
                                self.midi.lampe(n, *was)
                                self.gezeichnet[n] = was
                                self.nachziehen[n] = jetzt + NACHZIEHEN_S
                        for n in [n for n, wann in self.nachziehen.items() if jetzt >= wann][:frei]:
                            del self.nachziehen[n]
                            if n in self.gezeichnet:
                                self.midi.lampe(n, *self.gezeichnet[n])
                        if getattr(self.midi, "hat_tafel", False):
                            self.midi.tafel(self.tafel())
                        for z, text in enumerate(self.schirm() if getattr(self.midi, "hat_schirm", False) else ()):
                            if self.gezeichnet.get(("schirm", z)) != text:
                                self.midi.schirm(z, text)
                                self.gezeichnet["schirm", z] = text
            except Exception as exc:                          # z. B. mitten im Zeichnen ausgesteckt
                logging.warning("MIDI: %s", exc)
                with self.sperre:
                    self.midi.schliessen()
                    self.gezeichnet = {}
        with self.sperre:
            try:
                for i, n in enumerate(self.midi.felder):
                    if i and i % LAMPEN_JE_TAKT == 0:
                        time.sleep(0.015)
                    self.midi.lampe(n, "white", "aus")
                self.midi.schliessen()
            except Exception:
                pass

    def _geraet_pruefen(self):
        if self.midi.port and not self.midi.da():
            logging.warning("%s unplugged", self.midi.port)
            self.midi.schliessen()
            self.gehalten.clear()
        if self.midi.port or self.midi_pause:
            return
        self.gezeichnet = {}
        try:
            if self.midi.oeffnen(self.cfg["midi"]):
                logging.info("Device: %s", self.midi.port)
                self.geraet_zuletzt = self.midi.port
                self._aktiv()
                self.fader_neu = True
                self.fader_werte.clear()
                self.test_farben, self.test_beginn = list(getattr(self.midi, "testfarben", ())), time.monotonic()
            self.geraet_fehler = ""
        except OSError as exc:
            self.geraet_fehler = str(exc)
