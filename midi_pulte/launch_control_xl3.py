"""Novation Launch Control XL 3 (nach dem "Launch Control XL 3 programmer's reference guide" 1.0 von Novation).

Im DAW-Modus senden die zwei Tastenreihen unter den Fadern Control Change 37 bis 52 auf Kanal 1. Dieselbe Nummer
setzt die Farbe der Lampe. Blinken kennt das Geraet nicht, das uebernimmt das Programm."""

from midi_pulte._hilfe import palette, suche, ton, zweiter_anschluss

NAME = "Novation Launch Control XL 3"
START = [[0x9F, 0x0C, 0x7F]]      # DAW-Modus an
ENDE = [[0x9F, 0x0C, 0x00]]
SELBST_BLINKEN = True
HELLIGKEIT = "steps"
TASTEN = {(0xB0, 37 + n): n for n in range(16)}


def passt(port):
    """Nur der DAW-Anschluss: unter Windows der zweite, sonst "... DAW In/Out"."""
    p = port.lower()
    return ("lcxl3" in p or "launch control xl 3" in p) and (zweiter_anschluss(p) or "daw" in p)


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art, prozent=100):
    if n >= 16:
        return []
    return [[0xB0, 37 + n, 0 if art == "aus" else palette(farbe, ton(art, prozent))]]
