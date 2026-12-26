"""Novation Launch Control XL, Ausgabe 1 und 2 (nach dem "Launch Control XL Programmer's Reference Guide" von Novation).

Benutzt werden die zwei Tastenreihen unter den Fadern in der Werksvorlage 1 (Kanal 9). Die Notennummern stehen nicht in
der Anleitung, sie stammen aus dem Ableton-Script fuer das Geraet. Lampen: Rot und Gruen in je zwei Helligkeiten."""

from midi_pulte._hilfe import novation_rot_gruen, suche

NAME = "Novation Launch Control XL"
VORLAGE = 8                       # Werksvorlage 1
SYSEX = [0xF0, 0x00, 0x20, 0x29, 0x02, 0x11]
START = [SYSEX + [0x77, VORLAGE, 0xF7]]
SELBST_BLINKEN = True
TASTEN = {(0x90 | VORLAGE, note): n for n, note in enumerate((41, 42, 43, 44, 57, 58, 59, 60, 73, 74, 75, 76, 89, 90, 91, 92))}


def passt(port):
    p = port.lower()
    return "launch control xl" in p and "xl 3" not in p and "xl3" not in p


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art):
    return [SYSEX + [0x78, VORLAGE, 24 + n, novation_rot_gruen(farbe, art), 0xF7]] if n < 16 else []
