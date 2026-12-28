"""Akai APC mini mk2 (nach dem "APC mini mk2 Communications Protocol" von Akai).

Das 8x8-Feld sendet Note 0 bis 63, Note 0 liegt unten links. Lampen: freie Farbwerte per SysEx (Befehl 24h),
denn die sieben Helligkeiten der Kanaele wirken nicht gleichmaessig.

Felder 64 bis 71 sind die rechte Randspalte (Note 112 bis 119, gruen), 72 bis 79 die untere Randreihe (Note 100 bis 107,
rot). Ihre Lampen koennen nur aus, an und blinken. SHIFT (Note 122) ist kein Feld, die Fader werden nur gemeldet."""

from midi_pulte._hilfe import rgb, suche, zweiter_anschluss

NAME = "Akai APC mini mk2"
HELLIGKEIT = "fine"
SELBST_BLINKEN = True              # das Blinken des Geraets kennt nur die Palette
NOTE = [(7 - r) * 8 + s for r in range(8) for s in range(8)] + [*range(112, 120), *range(100, 108)]
TASTEN = {(0x90, note): n for n, note in enumerate(NOTE)}
DIMMBAR = range(64)                # nur das Feld, nicht die Randtasten
FADER = {(0xB0, 48 + n): n for n in range(9)}


def passt(port):
    """Das Geraet meldet zwei Anschluesse. Die Tasten liegen auf dem ersten ("Control"), der zweite ist fuer Noten."""
    return "apc mini mk2" in port.lower() and not zweiter_anschluss(port) and "notes" not in port.lower()


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art, prozent=100):
    if n >= 64:
        return [[0x90, NOTE[n], {"hell": 1, "blinkt": 2}.get(art, 0)]]
    farben = [w for x in rgb(farbe, art, prozent) for w in (x >> 7, x & 127)]
    return [[0xF0, 0x47, 0x7F, 0x4F, 0x24, 0x00, 0x08, NOTE[n], NOTE[n], *farben, 0xF7]]
