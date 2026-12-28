"""Ableton Push, erste Generation (gebaut von Akai). Push 2 und 3 sind andere Geraete.

Im User-Modus sendet das 8x8-Feld am zweiten Anschluss die Noten 36 (unten links) bis 99 (oben rechts). Lampen: Kanal 1 =
Farbe aus der Palette, Kanal 15 = Blinken. Dafuer gibt es keine Anleitung von Ableton, die Befehle sind allgemein bekannt."""

import re

from midi_pulte._hilfe import palette, suche, ton, zweiter_anschluss

NAME = "Ableton Push (1)"
NOTE = [36 + (7 - r) * 8 + s for r in range(8) for s in range(8)]
HELLIGKEIT = "steps"
TASTEN = {(0x90, note): n for n, note in enumerate(NOTE)}
START = [[0xF0, 0x47, 0x7F, 0x15, 0x62, 0x00, 0x01, 0x01, 0xF7]]      # User-Modus, geht ohne Ableton Live
LEICHT = 20                # schwaecher gedrueckt gilt nicht: Nachbarpads melden oft 4 bis 15 von 127, gewollte Druecke meist ueber 35 (gemessen)
ENDE = [[0xF0, 0x47, 0x7F, 0x15, 0x62, 0x00, 0x01, 0x00, 0xF7]]


def passt(port):
    """Der User-Anschluss: unter Windows und Linux der zweite, am Mac "User Port". Der andere gehoert Ableton Live."""
    p = port.lower()
    if not re.search(r"ableton push(?! [23]\b)", p):
        return False
    return zweiter_anschluss(p) or "user port" in p or p.endswith("midi 2")


def taste(nachricht):
    t = suche(TASTEN, nachricht)
    return None if t and t[1] and nachricht[2] < LEICHT else t


def lampe(n, farbe, art, prozent=100):
    if n >= len(NOTE):
        return []
    aus = [0x90, NOTE[n], 0]
    if art == "aus":
        return [aus]
    if art == "blinkt":
        return [aus, [0x9E, NOTE[n], palette(farbe, ton(art, prozent))]]
    return [[0x90, NOTE[n], palette(farbe, ton(art, prozent))]]
