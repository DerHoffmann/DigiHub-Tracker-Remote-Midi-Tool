"""Akai APC Key 25 mk2 (nach dem "APC Key 25 mk2 Communications Protocol" v1.1 von Akai).

Das Feld mit 8x5 Tasten sendet Note 0 bis 39, Note 0 liegt unten links. Lampen wie beim APC mini mk2.
Klaviatur, Regler und Randtasten werden nicht benutzt."""

from midi_pulte._hilfe import apc_feld, suche, zweiter_anschluss

NAME = "Akai APC Key 25 mk2"
HELLIGKEIT = "fine"
SELBST_BLINKEN = True              # das Blinken des Geraets ist immer ganz hell
NOTE = [(4 - r) * 8 + s for r in range(5) for s in range(8)]
TASTEN = {(0x90, note): n for n, note in enumerate(NOTE)}
DIMMBAR = range(40)


def passt(port):
    """Nur der zweite Anschluss: Auf dem ersten liegt die Klaviatur, und die sendet dieselben Noten."""
    p = port.lower()
    return "apc key 25 mk2" in p and (zweiter_anschluss(p) or "contr" in p or p.endswith("midi 2"))


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art, prozent=100):
    if n >= len(NOTE):
        return []
    return apc_feld(NOTE[n], farbe, art, prozent)
