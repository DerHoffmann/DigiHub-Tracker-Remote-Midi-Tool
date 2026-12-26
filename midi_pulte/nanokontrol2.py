"""Korg nanoKONTROL2 in der Werkseinstellung (Modus CC, Kanal 1).

Benutzt werden die Reihen S, M und R (Control Change 32-39, 48-55, 64-71) und die Transporttasten. Die Nummern stehen
nicht in Korgs MIDI-Tabelle, sie sind aus den Profilen von QLC+ und Zynthian abgeglichen. Damit das Programm die Lampen
steuern kann, muss im KORG KONTROL Editor "LED Mode" auf "External" stehen. Sie koennen nur an und aus:
Verfuegbare Tasten bleiben dunkel, aktive leuchten."""

from midi_pulte._hilfe import suche

NAME = "Korg nanoKONTROL2"
SELBST_BLINKEN = True
CC = [*range(32, 40), *range(48, 56), *range(64, 72), 43, 44, 42, 41, 45]       # S, M, R, dann Zurueck, Vor, Stopp, Start, Aufnahme
TASTEN = {(0xB0, cc): n for n, cc in enumerate(CC)}


def passt(port):
    return "nanokontrol2" in port.lower()


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art):
    return [[0xB0, CC[n], 127 if art == "hell" else 0]] if n < len(CC) else []
