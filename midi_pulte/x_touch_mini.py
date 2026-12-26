"""Behringer X-Touch Mini (nach dem "X-TOUCH MINI Quick Start Guide" von Behringer).

Benutzt werden die zwei Tastenreihen in Ebene A: Note 8 bis 23 auf Kanal 11. Die Lampen haben eigene Nummern (0 bis 15)
auf dem globalen Kanal, ab Werk Kanal 1. Sie koennen an, aus und blinken: Verfuegbare Tasten bleiben dunkel."""

from midi_pulte._hilfe import suche

NAME = "Behringer X-Touch Mini"
START = [[0xB0, 127, 0], [0xC0, 0]]                          # Standardmodus, Ebene A
TASTEN = {(0x9A, 8 + n): n for n in range(16)}


def passt(port):
    return "x-touch mini" in port.lower()


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art):
    return [[0x90, n, {"hell": 1, "blinkt": 2}.get(art, 0)]] if n < 16 else []
