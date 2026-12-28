"""Ableton Push, erste Generation (gebaut von Akai). Push 2 und 3 sind andere Geraete.

Im User-Modus sendet das 8x8-Feld am zweiten Anschluss die Noten 36 (unten links) bis 99 (oben rechts). Lampen: freie
Farbwerte per SysEx, am Geraet geprueft. Die 8 Drehregler ueber dem Display und der Master rechts drehen endlos und melden nur Schritte. Dafuer gibt es keine Anleitung von Ableton, die Befehle sind allgemein bekannt."""

import re

from midi_pulte._hilfe import rgb, suche, zweiter_anschluss

NAME = "Ableton Push (1)"
NOTE = [36 + (7 - r) * 8 + s for r in range(8) for s in range(8)]
HELLIGKEIT = "fine"
DUNKELSTE = 35                     # darunter ist am Geraet nichts mehr zu erkennen: 10 % am Regler sieht so aus wie sonst 35 %
SELBST_BLINKEN = True              # das Blinken des Geraets kennt nur die Palette
TASTEN = {(0x90, note): n for n, note in enumerate(NOTE)}
START = [[0xF0, 0x47, 0x7F, 0x15, 0x62, 0x00, 0x01, 0x01, 0xF7]]      # User-Modus, geht ohne Ableton Live
LEICHT = 20                # schwaecher gedrueckt gilt nicht: Nachbarpads melden oft 4 bis 15 von 127, gewollte Druecke meist ueber 35 (gemessen)
REGLER = {(0xB0, 71 + n): n for n in range(9)}
SCHIRM = 4                         # Textzeilen im Display, je 68 Zeichen
ENDE = [*([0xF0, 0x47, 0x7F, 0x15, 0x1C + z, 0x00, 0x00, 0xF7] for z in range(SCHIRM)), [0xF0, 0x47, 0x7F, 0x15, 0x62, 0x00, 0x01, 0x00, 0xF7]]


def passt(port):
    """Der User-Anschluss: unter Windows und Linux der zweite, am Mac "User Port". Der andere gehoert Ableton Live."""
    p = port.lower()
    if not re.search(r"ableton push(?! [23]\b)", p):
        return False
    return zweiter_anschluss(p) or "user port" in p or p.endswith("midi 2")


def taste(nachricht):
    t = suche(TASTEN, nachricht)
    return None if t and t[1] and nachricht[2] < LEICHT else t


def schirm(zeile, text):
    return [0xF0, 0x47, 0x7F, 0x15, 0x18 + zeile, 0x00, 0x45, 0x00, *(ord(c) if 32 <= ord(c) < 127 else 63 for c in text[:68].ljust(68)), 0xF7]


def lampe(n, farbe, art, prozent=100):
    if n >= len(NOTE):
        return []
    farben = [w for x in rgb(farbe, art, DUNKELSTE + (max(10, min(100, prozent)) - 10) * (100 - DUNKELSTE) / 90) for w in (x >> 4, x & 15)]
    return [[0xF0, 0x47, 0x7F, 0x15, 0x04, 0x00, 0x08, NOTE[n] - 36, 0x00, *farben, 0xF7]]
