"""Native Instruments Traktor Kontrol X1, erste Ausgabe (nach der MIDI-Tabelle im Handbuch, Seite "Basic").

Das Geraet muss im MIDI-Modus sein (SHIFT + HOTCUE), der Controller Editor von Native Instruments muss laufen. Benutzt
werden die fuenf Reihen mit je vier Tasten von FX bis PLAY/SYNC. Lampen nur an und aus, verfuegbare Tasten bleiben dunkel."""

from midi_pulte._hilfe import suche

NAME = "NI Traktor Kontrol X1"
SELBST_BLINKEN = True
CC = {r * 8 + s: cc for r, reihe in enumerate(((20, 22, 21, 23), (28, 30, 29, 31), (32, 34, 33, 35), (36, 38, 37, 39), (40, 42, 41, 43)))
      for s, cc in enumerate(reihe)}
TASTEN = {(0xB0, cc): n for n, cc in CC.items()}


def passt(port):
    p = port.lower()
    return "kontrol x1" in p and "mk2" not in p and "mk3" not in p


def taste(nachricht):
    return suche(TASTEN, nachricht)


def lampe(n, farbe, art):
    return [[0xB0, CC[n], 127 if art == "hell" else 0]] if n in CC else []
