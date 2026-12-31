"""Elgato Stream Deck direkt am USB-Anschluss, ohne Elgato-Software (Linux, Raspberry Pi).

Fuer den Kern verhaelt es sich wie ein MIDI-Pult: gleiche Lampen, gleiche Ereignisse. Dazu bekommt es mit tafel() die Texte der
Tasten, die der Tracker fertig liefert. Gezeichnet wird in einem eigenen Faden, weil ein Bild viel laenger braucht als eine Lampe.
Tastennummer = Zeile x 8 + Spalte, wie im Tracker. Die Protokolle der Modelle kommen aus dem Paket streamdeck (MIT)."""

import functools
import glob
import io
import logging
import os
import threading
import time

HID = "/sys/class/hidraw"
MODELLE = {"StreamDeckMini": "Elgato Stream Deck Mini", "StreamDeckOriginal": "Elgato Stream Deck", "StreamDeckOriginalV2": "Elgato Stream Deck", "StreamDeckXL": "Elgato Stream Deck XL"}
RGB = {"green": (47, 216, 120), "red": (255, 70, 80), "orange": (255, 140, 40), "yellow": (255, 220, 60), "blue": (70, 120, 255), "cyan": (60, 200, 255),
       "purple": (150, 90, 255), "pink": (255, 90, 220), "white": (235, 240, 250)}          # wie im Stream-Deck-Plugin des Trackers
STUFE = {"aus": 0.06, "gedimmt": 0.15, "schwach": 0.3, "mittel": 0.5, "hell": 1.0}
GRUND = (11, 15, 22)
TAKT_S, BLINKEN_S = 0.04, 0.5
# Symbole von Elgato (elgato-icons.ttf, MIT): Umriss = verfuegbar, gefuellt = aktiv. Zeichen in der Schrift: (Umriss, gefuellt)
SYMBOLE = {"start": (0xeee0, 0xeedc), "stop": (0xef85, 0xef83), "scene": (0xef1e, 0xef1c), "hold": (0xeac8, 0xeac5), "held": (0xec99, 0xec97),
           "release": (0xec9c, 0xec9b), "fault": (0xf04d, 0xf04a), "warn": (0xee73, 0xee71), "ending": (0xeff6, 0xeff0), "pip": (0xf071, 0xf06e),
           "autotrack": (0xef2e, 0xef2d), "tracking": (0xeece, 0xeecc), "preset": (0xeacc, 0xeacb), "wake": (0xead1, 0xeac1), "standby": (0xead7, 0xead5),
           "test": (0xeab6, 0xeab5), "extend": (0xeffa, 0xeff9), "seat": (0xea7e, 0xea7c), "atem": (0xf005, 0xf003), "live": (0xeac0, 0xeabf),
           "preview": (0xf024, 0xf021), "cut": (0xeb5e, 0xeb5e), "fade": (0xf005, 0xf003), "ftb": (0xee6e, 0xee6c), "overlay": (0xec7a, 0xec79),
           "mute": (0xee35, 0xee32), "muted": (0xee39, 0xee37), "sound": (0xf036, 0xf030), "silent": (0xf03c, 0xf03a), "play": (0xeee3, 0xeee2),
           "rec": (0xef05, 0xef04), "stream": (0xefb0, 0xef8b), "script": (0xeb30, 0xeb2e), "vmix": (0xf01f, 0xf01d)}
# Bei vMix meldet der Tracker nur "vmix" oder, wenn man die Taste halten muss, "stop". Was sie tut, sagt der Titel (deutsch, englisch).
TITEL = {"Live": "live", "Vorschau": "preview", "Preview": "preview", "Schnitt": "cut", "Cut": "cut", "Blende": "fade", "Fade": "fade", "Schwarz": "ftb", "Black": "ftb",
         "Overlays aus": "overlay", "Overlays off": "overlay", "Stumm": "mute", "Mute": "mute", "Master stumm": "sound", "Master mute": "sound", "Play": "play",
         "Aufnahme": "rec", "Record": "rec", "Stream": "stream", "Skript": "script", "Script": "script", "Standby": "standby", "Stopp": "stop", "Stop": "stop"}


class Usb:
    """Ein HID-Geraet ueber /dev/hidraw. Methoden, wie sie das Paket streamdeck erwartet"""

    def __init__(self, knoten, vid, pid):
        self.knoten, self._vid, self._pid, self._fd = knoten, vid, pid, None

    def open(self):
        if self._fd is None:
            self._fd = os.open(f"/dev/{self.knoten}", os.O_RDWR | os.O_NONBLOCK)

    def close(self):
        fd, self._fd = self._fd, None
        if fd is not None:
            os.close(fd)

    def is_open(self):
        return self._fd is not None

    def connected(self):
        return _kennung(self.knoten) == (self._vid, self._pid)

    def path(self):
        return f"/dev/{self.knoten}"

    def vendor_id(self):
        return self._vid

    def product_id(self):
        return self._pid

    def _offen(self):
        if self._fd is None:
            raise OSError("Stream Deck is closed")
        return self._fd

    def write(self, daten):
        return os.write(self._offen(), bytes(daten))

    def read(self, laenge):
        try:
            return os.read(self._offen(), laenge).ljust(laenge, b"\0") or None
        except BlockingIOError:                     # nichts Neues
            return None

    def _feature(self, nr, daten):
        import fcntl
        fcntl.ioctl(self._offen(), 3 << 30 | len(daten) << 16 | ord("H") << 8 | nr, daten)          # HIDIOCSFEATURE, HIDIOCGFEATURE
        return bytes(daten)

    def write_feature(self, daten):
        return len(self._feature(6, bytearray(daten)))

    def read_feature(self, nr, laenge):
        return self._feature(7, bytearray([nr]) + bytearray(laenge - 1))


def _kennung(knoten):
    """(Hersteller, Produkt) oder None"""
    try:
        with open(f"{HID}/{knoten}/device/uevent", encoding="ascii", errors="replace") as f:
            art, vid, pid = next(z for z in f if z.startswith("HID_ID=")).split("=")[1].split(":")
        return int(vid, 16), int(pid, 16)
    except (OSError, ValueError, StopIteration):
        return None


class _Suche:
    """Findet die Geraete fuer den DeviceManager aus dem Paket"""

    def __init__(self):
        self.da = [(k, w) for k in sorted(os.path.basename(p) for p in glob.glob(f"{HID}/hidraw*")) if (w := _kennung(k))]

    def enumerate(self, vid, pid):
        return [Usb(k, *w) for k, w in self.da if w == (vid, pid)]


def suchen():
    """Angeschlossene Stream Decks, noch nicht geoeffnet"""
    s = _Suche()
    if not any(v == 0x0FD9 for _, (v, _) in s.da):
        return []
    try:
        import PIL.ImageDraw  # noqa: F401
        from StreamDeck.DeviceManager import DeviceManager
    except ImportError as exc:
        logging.warning("Stream Deck: %s", exc)
        return []
    m = DeviceManager("dummy")
    m.transport = s
    return [d for d in m.enumerate() if type(d).__name__ in MODELLE]


# ---------------------------------------------------------------- Zeichnen

def symbol(fn, titel):
    """Name des Symbols einer Taste oder "" """
    if fn in ("vmix", "stop"):
        art = "overlay" if titel.startswith("Overlay ") else "sound" if titel.startswith("Bus ") else TITEL.get(titel, "")
        return art or ("vmix" if fn == "vmix" else "")
    return fn if fn in SYMBOLE else ""


@functools.lru_cache
def _schrift(groesse, datei="DejaVuSans-Bold.ttf"):
    import sys
    from PIL import ImageFont
    ordner = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return ImageFont.truetype(os.path.join(ordner, datei), groesse)


def _umbrechen(text, schrift, breite, hoechstens, zwingen):
    """Zeilen, die in die Breite passen, oder None. zwingen: zu lange Woerter trennen und am Ende kuerzen"""
    out = []
    for wort in text.split():
        if out and schrift.getlength(f"{out[-1]} {wort}") <= breite:
            out[-1] += " " + wort
            continue
        while schrift.getlength(wort) > breite:
            if not zwingen:
                return None
            n = next(i for i in range(len(wort) - 1, 0, -1) if i == 1 or schrift.getlength(wort[:i] + "-") <= breite)
            out.append(wort[:n] + "-")
            wort = wort[n:]
        out.append(wort)
    if len(out) > hoechstens:
        if not zwingen:
            return None
        rest = out[hoechstens - 1]
        while rest and schrift.getlength(rest + "…") > breite:
            rest = rest[:-1]
        out = [*out[:hoechstens - 1], rest + "…"]
    return out


@functools.lru_cache(maxsize=512)
def kachel(titel, zeile, farbe, art, px, zeichen=0):
    """Bild einer Taste. Ohne Text und Licht bleibt sie leer. zeichen: Symbol ueber dem Text, wenn der Text dann noch ganz passt"""
    from PIL import Image, ImageDraw
    bild = Image.new("RGB", (px, px), GRUND)
    if art == "aus" and not titel:
        return bild
    rgb, z = RGB.get(farbe, RGB["white"]), ImageDraw.Draw(bild)
    misch = lambda f: tuple(round(v * f + 14 * (1 - f)) for v in rgb)
    z.rounded_rectangle((2, 2, px - 3, px - 3), px // 9, misch(STUFE[art]), misch(0.35 if art == "aus" else 1), 2)
    hell = art == "hell" and (rgb[0] * 3 + rgb[1] * 6 + rgb[2]) / 10 > 120
    tinte, breite, klein = GRUND if hell else (160, 170, 182) if art == "aus" else (255, 255, 255), px - 14, _schrift(round(px * 0.135))
    h2, sh = round(klein.size * 1.2), 0
    hoch = lambda g, anzahl: sh + anzahl * round(g * 1.16) + len(unten) * h2 + 3 * bool(unten)
    # erst kleiner, dann schmaler: so bleiben Woerter wie "Rednerpult" ganz
    stufen = lambda gross: [(1, g) for g in range(round(px * gross), round(px * 0.16), -1)] + [(1.35, g) for g in range(round(px * 0.19), round(px * 0.135), -1)] + [(1.6, round(px * 0.15))]
    oben = None
    for gr, zeilen in ((0.36, 1), (0.27, 1), (0.27, 2)) if zeichen else ():
        sh, unten = round(px * gr), _umbrechen(zeile, klein, breite, zeilen, False) if zeile else []
        for eng, g in stufen(0.19) if unten is not None else ():
            gross = _schrift(g)
            oben = _umbrechen(titel, gross, breite * eng, 2, False)
            if oben is not None and hoch(g, len(oben)) <= px * 0.88:
                break
            oben = None
        if oben is not None:
            break
    if oben is None:                                # ohne Symbol: der Text ist wichtiger
        sh, unten, platz = 0, _umbrechen(zeile, klein, breite, 3 if len(titel) < 12 else 2, True) if zeile else [], 2 if zeile else 4
        for eng, g in stufen(0.23):
            gross = _schrift(g)
            oben = _umbrechen(titel, gross, breite * eng, platz, False)
            if oben is not None and hoch(g, len(oben)) <= px - 12:
                break
        else:
            oben = _umbrechen(titel, gross, breite * eng, platz, True)
            while unten and hoch(gross.size, len(oben)) > px - 12:
                unten.pop()
    h1 = round(gross.size * 1.16)
    y = (px - hoch(gross.size, len(oben))) / 2
    if sh:
        bild_schrift, c = _schrift(sh, "elgato-icons.ttf"), chr(zeichen)
        x0, y0, x1, y1 = bild_schrift.getbbox(c)
        z.text((round((px - x0 - x1) / 2), round(y + (sh - 2 - y0 - y1) / 2)), c, tinte, bild_schrift)
        y += sh
    for t in oben:
        if eng == 1:
            z.text((px / 2, y + h1 / 2), t, tinte, gross, "mm")
        else:
            maske = Image.new("L", (round(px * eng), h1 + 6))                  # etwas hoeher: Unterlaengen
            ImageDraw.Draw(maske).text((maske.width / 2, h1 / 2 + 3), t, 255, gross, "mm")
            bild.paste(tinte, (0, round(y) - 3), maske.resize((px, h1 + 6), Image.Resampling.LANCZOS))
        y += h1
    for t in unten:
        z.text((px / 2, y + 3 + h2 / 2), t, tinte, klein, "mm")
        y += h2
    return bild


@functools.lru_cache(maxsize=256)
def _fuers_geraet(was, px, format_, spiegeln, drehen):
    from PIL import Image
    b = kachel(*was[:4], px, *was[4:])
    if drehen:
        b = b.rotate(drehen)
    for an, wie in zip(spiegeln, (Image.Transpose.FLIP_LEFT_RIGHT, Image.Transpose.FLIP_TOP_BOTTOM)):
        b = b.transpose(wie) if an else b
    puffer = io.BytesIO()
    b.save(puffer, format_, quality=100)
    return puffer.getvalue()


# ---------------------------------------------------------------- Pult

class Deck:
    """Ein geoeffnetes Stream Deck, gleiche Methoden wie Midi"""
    hat_tafel, helligkeit, testfarben = True, "fine", ("red", "green", "blue", "white")

    def __init__(self, geraet):
        self._g = geraet
        self.port = self.modell = MODELLE[type(geraet).__name__]
        self._spalten = geraet.KEY_COLS
        self.felder = sorted(self._nr(k) for k in range(geraet.KEY_COUNT))
        self.dimmbar = self.felder
        self._lampen, self._tafel, self._gedrueckt = {}, {"prozent": 100, "texte": {}}, [False] * geraet.KEY_COUNT
        self._ende, self._kaputt = threading.Event(), None
        geraet.device.open()
        try:
            geraet._reset_key_stream()              # Reste eines abgebrochenen Bildes verwerfen
        except OSError:
            geraet.device.close()
            raise
        self._faden = threading.Thread(target=self._zeichnen, daemon=True, name="streamdeck")
        self._faden.start()

    def _nr(self, k):
        return k // self._spalten * 8 + k % self._spalten

    def da(self):
        return self._kaputt is None and self._g.device.connected()

    def ereignisse(self):
        out = []
        while (s := self._g._read_control_states()) is not None:
            for k, neu in enumerate(next(iter(s.values()))[:len(self._gedrueckt)]):
                if neu != self._gedrueckt[k]:
                    self._gedrueckt[k] = neu
                    n = self._nr(k)
                    out.append({"midi": [144, n, 127 if neu else 0], "key": n, "down": neu})
        return out

    def lampe(self, n, farbe, art, prozent=100):
        self._lampen[n] = farbe, art                # die Helligkeit gilt hier fuer das ganze Geraet, siehe tafel()

    def tafel(self, t):
        """{"prozent": Helligkeit, "texte": {Taste: (Titel, Zeile darunter, Farbe, Funktion)}}"""
        self._tafel = t

    def _soll(self, n, hell):
        titel, zeile, eigen, fn = self._tafel["texte"].get(n, ("", "", "white", ""))
        farbe, art = self._lampen.get(n, ("white", "aus"))
        was, an = symbol(fn, titel), art in ("hell", "blinkt")
        if an:                                      # Zone gehalten, Ton stumm: anderes Symbol
            was = {"hold": "held" if art == "blinkt" else was, "mute": "muted", "sound": "silent"}.get(was, was)
        zeichen = SYMBOLE[was][an] if was else 0
        if art == "blinkt":
            art = "hell" if hell else "schwach"
        return titel, zeile, eigen if art == "aus" else farbe, art, zeichen

    def _zeichnen(self):
        g, gezeigt, prozent = self._g, {}, None
        wie = g.KEY_PIXEL_WIDTH, g.KEY_IMAGE_FORMAT, g.KEY_FLIP, g.KEY_ROTATION
        try:
            while not self._ende.wait(TAKT_S):
                if self._tafel["prozent"] != prozent:
                    prozent = self._tafel["prozent"]
                    g.set_brightness(prozent)
                for k in range(g.KEY_COUNT):
                    was = self._soll(self._nr(k), int(time.monotonic() / BLINKEN_S) % 2 == 0)
                    if gezeigt.get(k) != was and not self._ende.is_set():
                        g.set_key_image(k, _fuers_geraet(was, *wie))
                        gezeigt[k] = was
        except Exception as exc:                    # ausgesteckt: der Kern merkt es an da() und sucht neu
            logging.warning("Stream Deck: %s", exc)
            self._kaputt = exc

    def schliessen(self):
        self._ende.set()
        self._faden.join(2)
        try:
            if self._g.device.connected():
                self._g.reset()                     # zeigt wieder das Elgato-Logo
        except Exception:                           # Geraet ist schon weg
            pass
        self._g.device.close()


class OhneMidi:
    """Fuer Rechner ohne MIDI-Schnittstelle, an denen ein Stream Deck steckt"""
    port = modell = helligkeit = ""
    felder = dimmbar = testfarben = ()

    def geraete(self):
        return []

    def oeffnen(self, _wunsch):
        return False

    def ereignisse(self):
        return []

    def da(self):
        return False

    def lampe(self, *_):
        pass

    schliessen = lampe


class Geraete:
    """MIDI-Pulte und Stream Decks zusammen. Was gerade offen ist, bestimmt die uebrigen Eigenschaften."""

    def __init__(self, midi):
        self._midi, self._deck = midi, None

    def __getattr__(self, name):                    # alles, was hier nicht steht: vom offenen Geraet
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._deck or self._midi, name)

    def geraete(self):
        return self._midi.geraete() + [(n, True) for n in dict.fromkeys(MODELLE[type(d).__name__] for d in suchen())]

    def oeffnen(self, wunsch):
        """Ohne Wunsch geht ein MIDI-Pult vor"""
        self.schliessen()
        if self._midi.oeffnen(wunsch):
            return True
        g = next((d for d in suchen() if not wunsch or MODELLE[type(d).__name__] == wunsch), None)
        if g:
            self._deck = Deck(g)
        return bool(g)

    def schliessen(self):
        deck, self._deck = self._deck, None
        if deck:
            deck.schliessen()
        self._midi.schliessen()
