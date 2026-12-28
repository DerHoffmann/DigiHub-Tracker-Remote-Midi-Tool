"""Novation Launchpad X (nach dem "Launchpad X Programmer's Reference Manual" von Novation).

Im Programmer-Modus sendet das 8x8-Feld die Noten 11 (unten links) bis 88 (oben rechts). Lampen: Kanal 1 = Farbe aus
der Palette, Kanal 2 = Blinken zwischen dieser und einer zweiten Farbe."""

from midi_pulte._hilfe import palette, suche, ton, zweiter_anschluss

NAME = "Novation Launchpad X"
NOTE = [(8 - r) * 10 + s + 1 for r in range(8) for s in range(8)]
HELLIGKEIT = "steps"
TASTEN = {(0x90, note): n for n, note in enumerate(NOTE)}
START = [[0xF0, 0x00, 0x20, 0x29, 0x02, 0x0C, 0x0E, 1, 0xF7]]         # Programmer-Modus
ENDE = [[0xF0, 0x00, 0x20, 0x29, 0x02, 0x0C, 0x0E, 0, 0xF7]]


def passt(port):
    """Der MIDI-Anschluss: unter Windows der zweite, sonst "LPX MIDI". Der andere ("DAW") ist fuer Musikprogramme."""
    p = port.lower()
    if "lpx" not in p and "launchpad x" not in p:
        return False
    return zweiter_anschluss(p) or "lpx midi in" in p or "lpx midi out" in p or p.endswith("midi 2")


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art, prozent=100):
    aus = [0x90, NOTE[n], 0]
    if art == "aus":
        return [aus]
    if art == "blinkt":
        return [aus, [0x91, NOTE[n], palette(farbe, ton(art, prozent))]]
    return [[0x90, NOTE[n], palette(farbe, ton(art, prozent))]]
