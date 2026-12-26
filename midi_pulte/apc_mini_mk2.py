"""Akai APC mini mk2 (nach dem "APC mini mk2 Communications Protocol" von Akai).

Das 8x8-Feld sendet Note 0 bis 63, Note 0 liegt unten links. Lampen: Note On, der Kanal bestimmt Helligkeit oder
Blinken, die Anschlagstaerke die Farbe aus der festen Palette. Fader und Randtasten werden nicht benutzt."""

from midi_pulte._hilfe import palette, suche, zweiter_anschluss

NAME = "Akai APC mini mk2"
KANAL = {"schwach": 1, "hell": 6, "blinkt": 14}          # 25 %, 100 %, Blinken im Viertel-Takt
NOTE = [(7 - r) * 8 + s for r in range(8) for s in range(8)]
TASTEN = {(0x90, note): n for n, note in enumerate(NOTE)}


def passt(port):
    """Das Geraet meldet zwei Anschluesse. Die Tasten liegen auf dem ersten ("Control"), der zweite ist fuer Noten."""
    return "apc mini mk2" in port.lower() and not zweiter_anschluss(port) and "notes" not in port.lower()


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art):
    aus = [0x90, NOTE[n], 0]
    if art == "aus":
        return [aus]
    an = [0x90 | KANAL[art], NOTE[n], palette(farbe)]
    return [aus, an] if art == "blinkt" else [an]
