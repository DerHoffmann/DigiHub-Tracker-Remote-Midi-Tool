"""Kleines OLED-Display am Raspberry Pi (I2C, 128x64, SSD1306 oder SH1106): Verbindung und Adresse auf einen Blick.

Laeuft in der Weboberflaeche des Images mit (pult/box.py). Ohne Display passiert nichts, es darf auch spaeter dazukommen.
Anschluss: VCC an Pin 1 (3,3 V), SDA an Pin 3, SCL an Pin 5, GND an Pin 6."""

import logging
import os
import time

GERAET, ADRESSEN = "/dev/i2c-1", (0x3C, 0x3D)
BREITE, SEITEN = 128, 8
DIMMEN_S = 180.0           # so lange muss die Verbindung stehen, dann wird es dunkler
SUCHE_S = 15.0             # so oft wird ohne Display nachgesehen
WANDERN_S = 60.0           # so oft rueckt das Bild einen Punkt weiter, damit nichts einbrennt
TYPEN = ("auto", "ssd1306", "sh1106", "aus")

# 5x7-Schrift ab Leerzeichen, je Zeichen 5 Spalten, unterstes Bit ist oben
SCHRIFT = bytes.fromhex(
    "0000000000" "00005f0000" "0007000700" "147f147f14" "242a7f2a12" "2313086462" "3649552250" "0005030000" "001c224100" "0041221c00" "14083e0814" "08083e0808"
    "0050300000" "0808080808" "0060600000" "2010080402" "3e5149453e" "00427f4000" "4261514946" "2141454b31" "1814127f10" "2745454539" "3c4a494930" "0171090503"
    "3649494936" "064949291e" "0036360000" "0056360000" "0814224100" "1414141414" "0041221408" "0201510906" "324979413e" "7e1111117e" "7f49494936" "3e41414122"
    "7f4141221c" "7f49494941" "7f09090901" "3e4149497a" "7f0808087f" "00417f4100" "2040413f01" "7f08142241" "7f40404040" "7f020c027f" "7f0408107f" "3e4141413e"
    "7f09090906" "3e4151215e" "7f09192946" "4649494931" "01017f0101" "3f4040403f" "1f2040201f" "3f4038403f" "6314081463" "0708700807" "6151494543" "007f414100"
    "0204081020" "0041417f00" "0402010204" "4040404040" "0001020400" "2054545478" "7f48444438" "3844444420" "384444487f" "3854545418" "087e090102" "0c5252523e"
    "7f08040478" "00447d4000" "2040443d00" "7f10284400" "00417f4000" "7c04180478" "7c08040478" "3844444438" "7c14141408" "081414187c" "7c08040408" "4854545420"
    "043f444020" "3c4040207c" "1c2040201c" "3c4030403c" "4428102844" "0c5050503c" "4464544c44" "0008364100" "00007f0000" "0041360800" "0201020402")
UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})

DE = {"verbunden": "VERBUNDEN", "getrennt": "GETRENNT", "abgelehnt": "SCHLUESSEL", "leer": "EINRICHTEN", "start": "STARTET", "netz": "KEIN NETZ", "raum": "Raum", "pult": "Pult", "keins": "keins",
      "getrennt2": "Tracker nicht da", "abgelehnt2": "falsch oder gesperrt", "eigenes": "eigenes Passwort", "wlan": "WLAN"}
EN = {"verbunden": "CONNECTED", "getrennt": "NO TRACKER", "abgelehnt": "KEY ERROR", "leer": "SET UP", "start": "STARTING", "netz": "NO NETWORK", "raum": "Room", "pult": "Desk", "keins": "none",
      "getrennt2": "tracker not reachable", "abgelehnt2": "wrong or blocked", "eigenes": "your own password", "wlan": "WiFi"}


def zeichen(c):
    n = (ord(c) - 32) * 5
    return SCHRIFT[n:n + 5] if 0 <= n < len(SCHRIFT) else SCHRIFT[155:160]          # sonst ?


def malen(zeilen, versatz=0):
    """[(Seite, Text, doppelt)] -> 1024 Bytes. Doppelt grosse Schrift braucht zwei Seiten, 10 Zeichen passen; sonst 21."""
    bild = bytearray(BREITE * SEITEN)
    for seite, text, gross in zeilen:
        x = versatz
        for c in str(text).translate(UMLAUTE)[:10 if gross else 21]:
            for spalte in zeichen(c):
                if gross:
                    doppelt = sum(3 << 2 * b for b in range(8) if spalte >> b & 1)
                    for d in (0, 1):
                        if x + d < BREITE:
                            bild[seite * BREITE + x + d] = doppelt & 255
                            bild[(seite + 1) * BREITE + x + d] = doppelt >> 8
                    x += 2
                else:
                    if x < BREITE:
                        bild[seite * BREITE + x] = spalte
                    x += 1
            x += 2 if gross else 1
    return bytes(bild)


def inhalt(netz, pult, deutsch=True, startpasswort=""):
    """Was gerade wichtig ist. startpasswort: nur wenn es am Hotspot gilt, das eigene Passwort steht nie auf dem Display"""
    t, port = DE if deutsch else EN, netz.get("port", 80)
    if netz.get("hotspot"):
        z = [(0, "HOTSPOT", True), (3, netz["hotspot"], False), (4, "PW: " + (startpasswort or t["eigenes"]), False), (6, "http://10.42.0.1" + (f":{port}" if port != 80 else ""), False)]
        return z + ([(7, "LAN " + netz["lan"], False)] if netz.get("lan") else [])
    zustand = pult.get("zustand") if pult.get("zustand") in ("verbunden", "getrennt", "abgelehnt", "leer") else "start"
    da = netz.get("lan") or netz.get("wlan")
    z = [(0, t[zustand if da else "netz"], True)]
    if da and zustand == "verbunden":
        z.append((3, f"{t['raum']}: {pult.get('raum') or '-'}", False))
    elif da and zustand + "2" in t:
        z.append((3, t[zustand + "2"], False))
    z.append((4, f"{t['pult']}: {pult.get('geraet') or t['keins']}", False))
    if netz.get("lan"):
        z.append((6, "LAN  " + netz["lan"] if port == 80 else f"{netz['lan']}:{port}", False))          # mit Port passt "LAN" nicht mehr davor
    if netz.get("wlan"):
        z.append((7, f"{t['wlan']} {netz['wlan']}" if port == 80 else f"{netz['wlan']}:{port}", False))
    return z


class Oled:
    """Schreibt direkt auf den I2C-Bus, nur geaenderte Zeilen. OSError, wenn das Display fehlt oder abgezogen wurde."""

    def __init__(self, typ="auto"):
        import fcntl
        self.fd = os.open(GERAET, os.O_RDWR)
        try:
            for a in ADRESSEN:
                try:
                    fcntl.ioctl(self.fd, 0x0703, a)                      # I2C_SLAVE
                    status = os.read(self.fd, 1)[0]
                    break
                except OSError:
                    if a == ADRESSEN[-1]:
                        raise
            self.typ = typ if typ in ("ssd1306", "sh1106") else "sh1106" if status & 15 == 8 else "ssd1306"
            self.rand = 2 if self.typ == "sh1106" else 0                 # der SH1106 hat 132 Spalten, sichtbar sind die mittleren
            self.gezeigt = [None] * SEITEN
            # aus, Takt, 64 Zeilen, kein Versatz, Startzeile 0, Seitenweise schreiben, gespiegelt (Stecker oben), Anschluesse
            self.befehl(0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40, 0xA1, 0xC8, 0xDA, 0x12, 0xA4, 0xA6)
            if self.typ == "ssd1306":
                self.befehl(0x20, 0x02, 0x8D, 0x14)                      # Seitenmodus, Spannungswandler an
            else:
                self.befehl(0xAD, 0x8B)
            self.dimmen(False)
            self.zeigen(bytes(BREITE * SEITEN))
            self.befehl(0xAF)
        except BaseException:
            os.close(self.fd)
            raise

    def befehl(self, *b):
        os.write(self.fd, bytes((0x00, *b)))

    def dimmen(self, an):
        self.befehl(0x81, 0x01 if an else 0xCF, 0xD9, 0x11 if an else 0xF1, 0xDB, 0x00 if an else 0x40)

    def zeigen(self, bild):
        for s in range(SEITEN):
            teil = bild[s * BREITE:(s + 1) * BREITE]
            if teil != self.gezeigt[s]:
                self.gezeigt[s] = None
                self.befehl(0xB0 | s, self.rand & 15, 0x10 | self.rand >> 4)
                os.write(self.fd, b"\x40" + teil)
                self.gezeigt[s] = teil

    def zu(self):
        try:
            self.befehl(0xAE)
        except OSError:
            pass
        os.close(self.fd)


class Anzeige:
    """daten() -> (netz, pult, deutsch, startpasswort); typ() -> eine der TYPEN"""

    def __init__(self, daten, typ, oeffnen=Oled):
        self.daten, self.typ, self.oeffnen = daten, typ, oeffnen
        self.oled, self.mit, self.naechste = None, "", 0.0
        self.letzte, self.gut_seit, self.dunkel = None, None, False
        self.gemeldet = False

    def schritt(self):
        jetzt, typ = time.monotonic(), self.typ()
        if self.oled and typ != self.mit:
            self.oled.zu()
            self.oled, self.naechste = None, 0.0
        if typ == "aus":
            self.mit = typ
            return
        if not self.oled:
            if jetzt < self.naechste and typ == self.mit:
                return
            self.naechste, self.mit = jetzt + SUCHE_S, typ
            self.oled = self.oeffnen(typ)
            self.dunkel, self.gemeldet = False, False
            logging.info("Display: %s", getattr(self.oled, "typ", ""))
        netz, pult, deutsch, pw = self.daten()
        zeilen = inhalt(netz, pult, deutsch, pw)
        if zeilen != self.letzte:                                        # jede Aenderung macht wieder hell
            self.letzte = zeilen
            self.gut_seit = jetzt if pult.get("zustand") == "verbunden" and not netz.get("hotspot") and (netz.get("lan") or netz.get("wlan")) else None
        dunkel = self.gut_seit is not None and jetzt - self.gut_seit >= DIMMEN_S
        if dunkel != self.dunkel:
            self.oled.dimmen(dunkel)
            self.dunkel = dunkel
        self.oled.zeigen(malen(zeilen, int(jetzt // WANDERN_S) % 3))

    def laufen(self):
        while True:
            try:
                self.schritt()
            except OSError as exc:                                       # nicht da oder abgezogen: spaeter wieder versuchen
                if not self.gemeldet:
                    logging.info("No display (%s)", exc)
                self.gemeldet = True
                if self.oled:
                    self.oled.zu()
                    self.oled = None
            except Exception:
                logging.exception("Display")
            time.sleep(2)
