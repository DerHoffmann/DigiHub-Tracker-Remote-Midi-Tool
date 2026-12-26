"""Behringer X-Touch Compact (nach dem "X-TOUCH COMPACT Quick Start Guide" von Behringer).

Benutzt werden in Ebene A die drei Tastenreihen oben, die Reihe unter den Fadern und die sechs Transporttasten:
Note 16 bis 47 und 49 bis 54 auf Kanal 1. Die Lampe einer Taste hat die Note minus 16. Sie koennen an, aus und blinken:
Verfuegbare Tasten bleiben dunkel."""

from midi_pulte._hilfe import suche

NAME = "Behringer X-Touch Compact"
START = [[0xB0, 127, 0], [0xC0, 0]]                          # Standardmodus, Ebene A
NOTE = [*range(16, 48), *range(49, 55)]
TASTEN = {(0x90, note): n for n, note in enumerate(NOTE)}


def passt(port):
    return "x-touch compact" in port.lower()


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art):
    return [[0x90, NOTE[n] - 16, {"hell": 1, "blinkt": 2}.get(art, 0)]] if n < len(NOTE) else []
