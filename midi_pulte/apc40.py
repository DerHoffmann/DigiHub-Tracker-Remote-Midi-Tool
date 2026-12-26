"""Akai APC40, erste Ausgabe (nach dem "Communications Protocol for Akai APC40 Controller", Rev 1).

Clip-Tasten 8x5: Note 53 (oben) bis 57 (unten), der Kanal ist die Spalte. Die Lampen koennen Gruen, Rot, Gelb und
Blinken, aber nicht dunkler leuchten: Verfuegbare Tasten bleiben dunkel, aktive leuchten."""

from midi_pulte._hilfe import suche

NAME = "Akai APC40"
TASTEN = {(0x90 | s, 0x35 + r): r * 8 + s for r in range(5) for s in range(8)}
FARBE = {"green": 1, "cyan": 1, "blue": 1, "red": 3}         # alles andere wird Gelb; +1 = blinkt


def _modus(m):
    return [0xF0, 0x47, 0x7F, 0x73, 0x60, 0x00, 0x04, m, 1, 0, 0, 0xF7]


START = [_modus(0x42)]            # alle Lampen steuert der Rechner
ENDE = [_modus(0x40)]


def passt(port):
    return "apc40" in port.lower() and "mk" not in port.lower()


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art):
    if n >= 40:
        return []
    wert = {"hell": 0, "blinkt": 1}.get(art)
    return [[0x90 | n % 8, 0x35 + n // 8, 0 if wert is None else FARBE.get(farbe, 5) + wert]]
