"""Novation Launch Control (nach dem "Launch Control Programmer's Reference Guide" von Novation).

Benutzt werden die 8 Pads in der Werksvorlage 1 (Kanal 9). Ihre Notennummern stehen nicht in der Anleitung, sie stammen
aus dem Ableton-Script fuer das Geraet. Die Lampen mischen Rot und Gruen in je zwei Helligkeiten."""

from midi_pulte._hilfe import novation_rot_gruen, suche

NAME = "Novation Launch Control"
VORLAGE = 8                       # Werksvorlage 1
SYSEX = [0xF0, 0x00, 0x20, 0x29, 0x02, 0x0A]
START = [SYSEX + [0x77, VORLAGE, 0xF7]]
SELBST_BLINKEN = True
TASTEN = {(0x90 | VORLAGE, note): n for n, note in enumerate((9, 10, 11, 12, 25, 26, 27, 28))}


def passt(port):
    return "launch control" in port.lower() and "xl" not in port.lower()


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art):
    return [SYSEX + [0x78, VORLAGE, n, novation_rot_gruen(farbe, art), 0xF7]] if n < 8 else []
