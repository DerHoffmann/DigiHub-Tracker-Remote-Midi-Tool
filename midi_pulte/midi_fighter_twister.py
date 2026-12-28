"""DJ TechTools Midi Fighter Twister in der Werkseinstellung (nach dem "Midi Fighter Twister User Guide").

Benutzt werden die 16 Druckregler der Bank 1: Control Change 0 bis 15 auf Kanal 2, als Feld 4x4. Lampen: Kanal 2 = Farbe
(1 bis 126 im Farbkreis), Kanal 3 = Blinken oder Helligkeit. Die Helligkeitswerte 17 bis 47 stehen nicht in dieser
Anleitung, sie gelten fuer neuere Firmware. Weiss gibt es nicht, es wird Hellblau."""

from midi_pulte._hilfe import suche

NAME = "Midi Fighter Twister"
START = [[0x92, 0, 127]]                                     # Bank 1
FARBE = {"red": 85, "orange": 74, "yellow": 64, "green": 43, "cyan": 22, "blue": 1, "purple": 114, "pink": 95}
ART = {"aus": 17, "schwach": 25, "hell": 47, "blinkt": 4}
HELLIGKEIT = "fine"
TASTEN = {(0xB1, r * 4 + s): r * 8 + s for r in range(4) for s in range(4)}
CC = {n: cc for (_, cc), n in TASTEN.items()}


def passt(port):
    return "midi fighter twister" in port.lower()


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art, prozent=100):
    if n not in CC:
        return []
    licht = ART[art] if art in ("aus", "blinkt") else max(18 + (art == "hell"), 17 + round((ART[art] - 17) * prozent / 100))
    return [[0xB1, CC[n], 0 if art == "aus" else FARBE.get(farbe, 28)], [0xB2, CC[n], licht]]
