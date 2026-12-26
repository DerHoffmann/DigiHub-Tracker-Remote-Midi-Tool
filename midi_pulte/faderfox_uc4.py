"""Faderfox UC4 in der Werkseinstellung (nach dem "User manual UC4 version 3").

Benutzt werden die 8 gruenen Tasten in Setup 1, Tastengruppe 1: Note 64 bis 71 auf Kanal 1. Lampen nur an und aus:
Verfuegbare Tasten bleiben dunkel, aktive leuchten."""

from midi_pulte._hilfe import suche

NAME = "Faderfox UC4"
SELBST_BLINKEN = True
TASTEN = {(0x90, 64 + n): n for n in range(8)}


def passt(port):
    return "uc4" in port.lower()


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art):
    return [[0x90, 64 + n, 127 if art == "hell" else 0]] if n < 8 else []
