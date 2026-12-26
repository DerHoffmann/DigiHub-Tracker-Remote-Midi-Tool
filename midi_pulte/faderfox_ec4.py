"""Faderfox EC4 in der Werkseinstellung (nach dem "User manual EC4 version 3").

Benutzt werden die 16 Druckregler in Setup 1, Gruppe 1: Note 0 bis 15 auf Kanal 1, als Feld 4x4. Das Geraet hat keine
Lampen. Ein Stern im Display zeigt aktive Tasten, verfuegbare haben keinen."""

from midi_pulte._hilfe import suche

NAME = "Faderfox EC4"
SELBST_BLINKEN = True
TASTEN = {(0x90, r * 4 + s): r * 8 + s for r in range(4) for s in range(4)}
NOTE = {n: note for (_, note), n in TASTEN.items()}


def passt(port):
    return "ec4" in port.lower()


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art):
    return [[0x90, NOTE[n], 127 if art == "hell" else 0]] if n in NOTE else []
