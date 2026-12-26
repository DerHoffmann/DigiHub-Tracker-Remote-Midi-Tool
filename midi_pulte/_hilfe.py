"""Gemeinsames fuer die Profile. Dateien mit _ am Anfang sind keine Pulte."""

# Farbpalette, die Akai (APC mini mk2, APC40 mkII, APC Key 25 mk2) und Novation (Launchpad X, Launch Control XL 3) gleich nummerieren
PALETTE = {"red": 5, "orange": 9, "yellow": 13, "green": 21, "cyan": 37, "blue": 45, "purple": 49, "pink": 53, "white": 3}


def palette(farbe, dunkel=0):
    """Farbnummer. dunkel: um so viele Stufen dunkler, denn hinter jeder Farbe stehen ihre dunklen Toene."""
    if dunkel and farbe not in PALETTE or dunkel and farbe == "white":
        return 1
    return PALETTE.get(farbe, 3) + dunkel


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
