"""Akai APC40 mkII (nach dem "APC40 Mk2 Communications Protocol" v1.2 von Akai).

Das Feld mit 8x5 Tasten sendet Note 0 bis 39, Note 0 liegt unten links. Lampen: Note On, Kanal 1 = Grundfarbe,
Kanal 15 = Blinken zwischen Grundfarbe und zweiter Farbe. Dunkler geht nur ueber die dunklen Toene der Palette."""

from midi_pulte._hilfe import palette, suche, ton

NAME = "Akai APC40 mkII"
NOTE = [(4 - r) * 8 + s for r in range(5) for s in range(8)]
HELLIGKEIT = "steps"
TASTEN = {(0x90, note): n for n, note in enumerate(NOTE)}


def _modus(m):
    return [0xF0, 0x47, 0x7F, 0x29, 0x60, 0x00, 0x04, m, 1, 0, 0, 0xF7]


START = [_modus(0x42)]            # alle Lampen steuert der Rechner
ENDE = [_modus(0x40)]             # zurueck in den normalen Modus


def passt(port):
    return "apc40 mk" in port.lower()


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art, prozent=100):
    if n >= len(NOTE):
        return []
    aus = [0x90, NOTE[n], 0]
    if art == "aus":
        return [aus]
    if art == "blinkt":
        return [aus, [0x9E, NOTE[n], palette(farbe, ton(art, prozent))]]
    return [[0x90, NOTE[n], palette(farbe, ton(art, prozent))]]
