"""Kern des Pult-Programms, gleich fuer Windows und Raspberry Pi.

Drei Dinge laufen nebeneinander: die Schleife (Geraet, Lampen, Stopp-Taste), die Abfrage des Trackers (jede Sekunde) und
die Befehle. So haelt ein langsamer Raumstart weder Lampen noch Abfrage auf."""

import http.client
import json
import logging
import queue
import threading
import time

from pult import PULT_VERSION, konfig

ABFRAGE_S = 1.0            # Abstand der Statusabfragen
HALTEN_S = 1.0             # so lange muss Stopp gehalten werden
PAUSE_S = 60.0             # Pause, wenn der Tracker den Schluessel ablehnt
AUSFALL = 2                # so viele Abfragen muessen scheitern, bis die Verbindung als weg gilt
BLINKEN_S = 0.25           # Takt fuer Geraete, die nicht selbst blinken koennen
LAMPENTEST_S = 0.4         # so lange zeigt der Lampentest jede Farbe
HINWEIS_S = 0.8            # so lange zeigt eine Taste, dass ein Befehl nicht ausgefuehrt wurde

ARTEN = {".": "aus", "d": "schwach", "b": "hell", "h": "blinkt"}
START, VERBUNDEN, GETRENNT, ABGELEHNT, LEER = "start", "verbunden", "getrennt", "abgelehnt", "leer"


class Abgelehnt(Exception):
    """Schluessel falsch oder Pult gesperrt"""


class Fehler(Exception):
    """Keine oder keine brauchbare Antwort. status: HTTP-Status oder 0"""

    def __init__(self, text, status=0):
        super().__init__(text)
        self.status = status


def anfrage(cfg, pfad, daten, warten=2.0):
    """Eine Anfrage an den Tracker, nie wiederholt. -> dict"""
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


class Pult:
    def __init__(self, midi, cfg=None, senden=anfrage):
        self.midi, self.senden = midi, senden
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
        self.rev, self.keys = konfig.belegung_laden()
        self.lampen = "." * 64
        self.gehalten = {}                    # Stopp-Taste -> seit wann gedrueckt
        self.hinweis = {}                     # Taste -> bis wann sie "nicht ausgefuehrt" zeigt
        self.gezeichnet = {}                  # was das Geraet gerade zeigt
        self.lauf = 0                         # steigt bei neuen Einstellungen: alte Antworten gelten dann nicht mehr
        self.faeden = []

    # ------------------------------------------------------------ Bedienung von aussen
    def start(self):
        for f in (self._schleife, self._abfragen, self._befehle):
            t = threading.Thread(target=f, daemon=True, name=f.__name__)
            t.start()
            self.faeden.append(t)

    def stop(self):
        self.ende.set()
        self.wecken.set()
        self.auftraege.put(None)
        for t in self.faeden:
            t.join(3)

    def einstellen(self, cfg):
        """Neue Adresse, Schluessel oder MIDI-Geraet. Beendet auch die Pause nach einem abgelehnten Schluessel."""
        with self.sperre:
            anderes = cfg["midi"] != self.cfg["midi"]
            self.cfg = dict(cfg)
            self.lauf += 1
            self._getrennt(START, "")
            self.name = self.raum = ""
            if anderes:
                self.midi.schliessen()
                self.gezeichnet = {}
        self.wecken.set()

    def neu_laden(self):
        """Belegung noch einmal holen und alle Lampen neu setzen. Geaendertes kommt auch ohne das nach einer Sekunde."""
        with self.sperre:
            self.rev, self.gezeichnet = "", {}
            self.gehalten.clear()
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

    # ------------------------------------------------------------ Tasten
    def taste(self, nr, gedrueckt):
        """Kommt vom MIDI-Geraet. Ohne Verbindung passiert nichts, und es wird auch nichts nachgeholt."""
        with self.sperre:
            if not gedrueckt:
                self.gehalten.pop(nr, None)
                return
            if self.zustand != VERBUNDEN or self.lampen[nr] == ".":
                return
            fn = self.keys.get(str(nr), {}).get("fn")
            if fn == "stop":
                self.gehalten[nr] = time.monotonic()
            elif fn:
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
                if lauf != self.lauf or rev != self.rev or self.zustand != VERBUNDEN:
                    continue                                  # inzwischen getrennt oder neu belegt: verfaellt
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
                    self.hinweis[nr] = time.monotonic() + HINWEIS_S
            self.wecken.set()                                 # Lampen gleich nachziehen

    # ------------------------------------------------------------ Tracker abfragen
    def _getrennt(self, zustand, meldung):
        if zustand != self.zustand:
            logging.info("State: %s %s", zustand, meldung)
        self.zustand, self.meldung = zustand, meldung
        self.gehalten.clear()
        while True:                                           # wartende Tastendruecke verwerfen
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
                melden = {"apc": bool(self.midi.port), "device": self.midi.port, "rev": rev, "version": PULT_VERSION}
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
        if not isinstance(lampen, str) or len(lampen) != 64 or neu is not None and not isinstance(neu.get("keys"), dict):
            raise Fehler("Unerwartete Antwort vom Tracker")
        with self.sperre:
            if lauf != self.lauf:
                return
            if neu is not None:
                self.rev, self.keys = str(neu.get("rev") or ""), neu["keys"]
                self.gehalten.clear()                         # eine schon gedrueckte Taste loest nichts Neues aus
                logging.info("New layout %s loaded", self.rev)
                try:
                    konfig.belegung_speichern(self.rev, self.keys)
                except OSError as exc:
                    logging.warning("Layout not saved: %s", exc)
            if self.zustand != VERBUNDEN:
                logging.info("Connected: %s, room %s", d.get("name"), d.get("room"))
            self.zustand, self.meldung = VERBUNDEN, ""
            self.name, self.raum = str(d.get("name") or ""), str(d.get("room") or "")
            self.raum_ok, self.laeuft = d.get("room_ok") is not False, bool(d.get("running"))
            # Gehoeren Lampen und Belegung nicht zusammen, bleibt es bis zur naechsten Abfrage dunkel
            self.lampen = lampen if d.get("rev") == self.rev else "." * 64

    # ------------------------------------------------------------ Geraet und Lampen
    def bild(self):
        """Was das Geraet zeigen soll: {Taste: (Farbe, Art)}"""
        schritt = int((time.monotonic() - self.test_beginn) / LAMPENTEST_S)
        if schritt < len(self.test_farben):                   # gerade angeschlossen: alle Lampen kurz pruefen
            return {n: (self.test_farben[schritt], "hell") for n in range(64)}
        if self.zustand == GETRENNT:
            return {n: ("red", "blinkt") for n in range(64)}
        if self.zustand == ABGELEHNT:
            return {n: ("purple", "blinkt") for n in range(64)}
        out, jetzt = {n: ("white", "aus") for n in range(64)}, time.monotonic()
        if self.zustand != VERBUNDEN:
            return out
        for n in range(64):
            e, art = self.keys.get(str(n)), ARTEN.get(self.lampen[n], "aus")
            if e and art != "aus":
                out[n] = (str(e.get("color") or "white"), art)
                if n in self.gehalten:                        # Stopp wird gehalten
                    out[n] = (out[n][0], "blinkt")
                if self.hinweis.get(n, 0) > jetzt:
                    out[n] = ("red", "blinkt")
        return out

    def _schleife(self):
        naechste = 0.0
        while not self.ende.wait(0.015):
            try:
                with self.sperre:
                    jetzt = time.monotonic()
                    if jetzt >= naechste:
                        naechste = jetzt + 0.5
                        self._geraet_pruefen()
                    for nr, gedrueckt in self.midi.tasten():
                        self.test_farben = []                 # wer schon drueckt, soll den echten Stand sehen
                        self.taste(nr, gedrueckt)
                        self.gezeichnet.pop(nr, None)         # manche Geraete schalten beim Druecken ihre Lampe selbst um
                    for nr, seit in list(self.gehalten.items()):
                        if jetzt - seit >= HALTEN_S:
                            del self.gehalten[nr]
                            self._auftrag(nr, True)
                    if self.midi.port:
                        aus = int(jetzt / BLINKEN_S) % 2
                        selbst = getattr(self.midi, "selbst_blinken", False)
                        for n, was in self.bild().items():
                            if selbst and was[1] == "blinkt":
                                was = (was[0], "aus" if aus else "hell")
                            if self.gezeichnet.get(n) != was:
                                self.midi.lampe(n, *was)
                                self.gezeichnet[n] = was
            except Exception as exc:                          # z. B. mitten im Zeichnen ausgesteckt
                logging.warning("MIDI: %s", exc)
                with self.sperre:
                    self.midi.schliessen()
                    self.gezeichnet = {}
        with self.sperre:
            try:
                for n in range(64):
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
                self.test_farben, self.test_beginn = list(getattr(self.midi, "testfarben", ())), time.monotonic()
            self.geraet_fehler = ""
        except OSError as exc:
            self.geraet_fehler = str(exc)
