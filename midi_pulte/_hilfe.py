"""Gemeinsames fuer die Profile. Dateien mit _ am Anfang sind keine Pulte."""

# Farbpalette, die Akai (APC mini mk2, APC40 mkII, APC Key 25 mk2) und Novation (Launchpad X, Launch Control XL 3) gleich nummerieren
PALETTE = {"red": 5, "orange": 9, "yellow": 13, "green": 21, "cyan": 37, "blue": 45, "purple": 49, "pink": 53, "white": 3}


def palette(farbe, dunkel=0):
    """Farbnummer. dunkel: um so viele Stufen dunkler, denn hinter jeder Farbe stehen ihre dunklen Toene."""
    if farbe not in PALETTE or farbe == "white":            # Weiss 3, Grau 2, Dunkelgrau 1
        return 3 - dunkel
    return PALETTE[farbe] + dunkel


APC_STUFEN = (10, 25, 50, 65, 75, 90, 100)                 # Helligkeit in Prozent auf Kanal 1 bis 7 (APC mini mk2, APC Key 25 mk2)


def apc_feld(note, farbe, art, prozent=100):
    """Lampe im Tastenfeld von APC mini mk2 und APC Key 25 mk2. "schwach" ist der dunkle Ton der Palette wie beim Ableton Push:
    Dieselbe Farbe mit 25 % Licht sieht fuer das Auge fast so hell aus wie mit 100 %."""
    if art == "aus":
        return [[0x90, note, 0]]
    soll = {"mittel": 25, "gedimmt": 10}.get(art, 100) * prozent / 100
    kanal = min(range(7), key=lambda k: abs(APC_STUFEN[k] - soll))
    if art == "schwach":                                    # der dunkle Ton ganz unten waere kaum noch zu sehen
        return [[0x90 | max(1, kanal), note, palette(farbe, 2)]]
    return [[0x9E if art == "blinkt" else 0x90 | kanal, note, palette(farbe)]]


# dieselben Farbtoene als Rot, Gruen, Blau
RGB = {"red": (255, 0, 0), "orange": (255, 84, 0), "yellow": (255, 255, 0), "green": (0, 255, 0), "cyan": (0, 169, 255), "blue": (0, 0, 255),
       "purple": (84, 0, 255), "pink": (255, 0, 255), "white": (255, 255, 255)}
KURVE = 2.2                                                 # Das Auge sieht halb so viel Licht nicht als halb so hell (am APC mini mk2 verglichen)
ANTEIL = {"schwach": 0.4, "mittel": 0.55, "gedimmt": 0.33}  # so hell wirkt die Art neben einer aktiven Taste


def rgb(farbe, art, prozent=100):
    """Rot, Gruen, Blau (0 bis 255) in gleichmaessig wirkenden Stufen. Auch bei 10 % und weniger bleibt jede Lampe zu sehen."""
    if art == "aus":
        return 0, 0, 0
    wirkt = (0.25 + 0.75 * (max(10, min(100, prozent)) - 10) / 90) * ANTEIL.get(art, 1)
    licht = max(wirkt ** KURVE, 3 / 255)
    return tuple(x and max(1, round(x * licht)) for x in RGB.get(farbe, RGB["white"]))


def ton(art, prozent):
    """Fuer Geraete, die dunkler nur ueber die Palette koennen: so viele Stufen dunkler"""
    return 2 if art == "schwach" else 0 if prozent >= 50 else 1


def suche(tabelle, nachricht):
    """tabelle: {(Status, Nummer): Taste}, Status 0x9n fuer Noten, 0xBn fuer Control Change. -> (Taste, gedrueckt) oder None"""
    if len(nachricht) < 3:
        return None
    status, nummer, wert = nachricht[:3]
    los = 0x80 <= status <= 0x8F                            # Note Off gehoert zur selben Taste wie Note On
    n = tabelle.get((status + 0x10 if los else status, nummer))
    return None if n is None else (n, wert > 0 and not los)


def zweiter_anschluss(port):
    """Windows nennt den zweiten Anschluss eines Geraets "MIDIIN2 (Name)" und "MIDIOUT2 (Name)"."""
    return port.lower().startswith(("midiin2", "midiout2"))


def novation_rot_gruen(farbe, art):
    """Wert fuer Novation-Lampen, die nur Rot und Gruen mischen koennen (Launch Control, Launch Control XL)"""
    if art == "aus":
        return 12
    schwach = art == "schwach"
    if farbe == "red":
        return 13 if schwach else 15
    if farbe in ("green", "cyan", "blue"):
        return 28 if schwach else 60
    return 29 if schwach else 62 if farbe == "yellow" else 63
