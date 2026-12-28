"""Textdisplay am MIDI-Pult (Ableton Push 1): 4 Zeilen mit 68 Zeichen, sichtbar geteilt in 4 Bloecke zu 17.

Zeile 1 und 2: Name und Lautstaerke, je Drehregler 8 Zeichen direkt darunter. Zeile 3: Raum, Szene, Zone, Restzeit. Zeile 4: Meldungen.
Was der Tracker dafuer schickt, steht in INTERFACE.md ("screen"). Alles ist optional: Fehlt etwas, bleibt sein Platz leer."""

import unicodedata

from pult.anzeige import UMLAUTE

BREITE, BLOCK = 68, 17
SPALTEN = 8                # so viele Regler haben einen Platz im Display, der neunte (Master) erscheint beim Drehen in Zeile 4
LAUF_JE_S = 5              # so viele Zeichen je Sekunde wandert eine Meldung, die nicht in die Zeile passt

DE = {"an": "LAEUFT", "aus": "AUS", "szene": "Szene", "zone": "Zone", "halt": "Halt", "rest": "noch {} min", "fault": "Stoerung", "warn": "Warnung", "weg": "Raum fehlt im Tracker",
      "nicht": "Nicht ausgefuehrt", "getrennt": "Keine Verbindung zum Tracker", "abgelehnt": "Schluessel falsch oder Pult gesperrt", "leer": "Bitte Adresse und Schluessel eintragen", "start": "Verbinde ...", "learn": "Lernen: Es wird nichts geschaltet"}
EN = {"an": "ON", "aus": "OFF", "szene": "Scene", "zone": "Zone", "halt": "Held", "rest": "{} min left", "fault": "Fault", "warn": "Warning", "weg": "Room missing in tracker",
      "nicht": "Not carried out", "getrennt": "No connection to the tracker", "abgelehnt": "Wrong key or desk blocked", "leer": "Please enter address and key", "start": "Connecting ...", "learn": "Learning: nothing is switched"}


def sauber(text):
    """Das Display kennt nur ASCII: ä wird ae, é wird e, der Rest ein Fragezeichen."""
    text = unicodedata.normalize("NFKD", str(text).translate(UMLAUTE).replace("·", "/").replace("–", "-"))
    return " ".join("".join(c if 32 <= ord(c) < 127 else " " if c.isspace() else "?" for c in text if not unicodedata.combining(c)).split())


def feld(text, breite):
    return sauber(text)[:breite].ljust(breite)


def balken(wert):
    return "[" + ("=" * round(max(0, min(100, wert)) * 6 / 100)).ljust(6) + "]"


def zahl(x):
    return x if type(x) in (int, float) else None


def lauf(text, zeit):
    """Zu langer Text wandert durch"""
    text = sauber(text)
    if len(text) <= BREITE:
        return text.ljust(BREITE)
    text += "   ***   "
    i = int(zeit * LAUF_JE_S) % len(text)
    return (text * 2)[i:i + BREITE]


def eigene(d):
    """Text, den jemand im Tracker eingetragen hat, je Zeile. "" = automatisch"""
    raw = d.get("lines") if isinstance(d.get("lines"), list) else []
    return [sauber(x) if isinstance(x, str) else "" for x in (raw + [""] * 4)[:4]]


def mittig(text, zeit):
    return lauf(text, zeit) if len(text) > BREITE else text.center(BREITE)


def regler(faders, gedreht):
    """-> Zeile 1 und 2. gedreht: {Regler: Wert}, gerade in Bewegung: Dann steht die Zahl statt des Namens da."""
    oben, unten = [], []
    for n in range(SPALTEN):
        f = faders.get(str(n))
        f = f if isinstance(f, dict) else None
        wert = gedreht.get(n, zahl(f.get("level"))) if f else None
        oben.append(feld("" if not f else f"{wert} %" if n in gedreht else f.get("name") or "", 8))
        unten.append(" " * 8 if not f else "  ---   " if wert is None else balken(wert))
    block = lambda teile: "".join(f"{a} {b}" for a, b in zip(teile[::2], teile[1::2]))
    return block(oben), block(unten)


def zeilen(zustand, name="", raum="", raum_ok=True, laeuft=False, daten=None, gedreht=None, taste="", grund="", dunkel=False, learn=False, deutsch=True, zeit=0.0):
    """-> 4 Texte mit je 68 Zeichen. grund: warum der letzte Druck nicht ging; dunkel: lange Ruhe, nur noch Stoerungen zeigen"""
    t, leer = DE if deutsch else EN, " " * BREITE
    if zustand != "verbunden":
        return [leer, t.get(zustand, t["start"]).center(BREITE), leer, leer]
    d, gedreht = daten if isinstance(daten, dict) else {}, gedreht or {}
    texte = {k: [str(x) for x in d[k]] for k in ("fault", "warn") if isinstance(d.get(k), list) and d[k]}
    meldung = "" if raum_ok else t["weg"]
    if not meldung and texte:
        art = next(iter(texte))
        meldung = f"{t[art]}: {' / '.join(texte[art])}"
    if dunkel:
        return [leer, leer, leer, lauf(meldung, zeit)]
    faders = d.get("faders") if isinstance(d.get("faders"), dict) else {}
    master = faders.get(str(SPALTEN))
    an, rest = t["an"] if laeuft else t["aus"], zahl(d.get("left"))
    status = [f"{feld(raum, BLOCK - len(an) - 1).rstrip()} {an}", f"{t['szene']}: {d['scene']}" if d.get("scene") else "",
              f"{t['halt' if d.get('held') else 'zone']}: {d['zone']}" if d.get("zone") else "", t["rest"].format(max(1, -(-int(rest) // 60))) if rest is not None else ""]
    text, dreht = eigene(d), any(n < SPALTEN for n in gedreht)
    oben = [mittig(x, zeit) if x and not dreht else auto for auto, x in zip(regler(faders, gedreht), text)]      # beim Drehen zaehlt der Wert
    mitte = mittig(text[2], zeit) if text[2] else "".join(feld(s, BLOCK) for s in status)
    if learn:
        unten = t["learn"]
    elif grund:
        unten = f"{t['nicht']}: {grund}"
    elif SPALTEN in gedreht and isinstance(master, dict):
        unten = f"{feld(master.get('name') or '', 20).rstrip()} {balken(gedreht[SPALTEN])} {gedreht[SPALTEN]} %".rjust(BREITE)
        return [*oben, mitte, unten]
    elif text[3] and not meldung:
        return [*oben, mitte, mittig(text[3], zeit)]
    else:
        unten = meldung or taste
    return [*oben, mitte, lauf(unten, zeit)]
