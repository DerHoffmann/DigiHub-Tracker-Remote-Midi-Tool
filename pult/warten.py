"""Ruhige Warte-Animation auf dem Tastenfeld, solange der Tracker nicht erreichbar ist: ein langsames Sonar.

In der Mitte leuchtet ein Punkt auf, ein Ring laeuft nach aussen und verglimmt, dann folgt eine kurze Pause."""

import math

TEMPO = 2.0                # Tasten je Sekunde
SCHWEIF = 2.4              # so breit ist der Ring samt verglimmendem Schweif
PAUSE_S = 1.2              # dunkel bis zum naechsten Ring


def bild(felder, t, ring, schweif, dimmbar=(), kann_schwach=None, klein=False):
    """Felder, die t Sekunden nach dem Beginn leuchten: {Feld: (Farbe, Art)}
    ring, schweif: Farben. kann_schwach: Felder mit schwachem Licht, None = alle. klein: nur der Punkt in der Mitte, das schont die Lampen."""
    feld = [n for n in felder if n < 64] or list(felder)      # Randtasten bleiben dunkel, sie kennen nur an und aus
    if not feld:
        return {}
    x, y = [n % 8 for n in feld], [n // 8 for n in feld]
    mx, my = (min(x) + max(x)) / 2, (min(y) + max(y)) / 2
    weg = [math.hypot(a - mx, b - my) for a, b in zip(x, y)]
    innen = min(weg)                                          # der Ring beginnt auf der mittleren Taste
    dauer = (max(weg) - innen + SCHWEIF) / TEMPO + PAUSE_S
    radius, out = (t % dauer) * TEMPO, {}
    for n, w in zip(feld, weg):
        w -= innen
        schwach = "mittel" if n in dimmbar else "schwach"
        hinten = radius - w                                   # so weit ist der Ring schon vorbei
        if not 0 <= hinten < SCHWEIF or klein and w > 0.1:
            continue
        if kann_schwach is not None and n not in kann_schwach:
            if hinten < 1:                                    # nur an und aus: schmaler Ring ohne Schweif
                out[n] = (ring, "hell")
        elif hinten < 1:
            out[n] = (ring, "hell" if w < 1.2 and not klein else schwach)
        elif hinten < 1.7:
            out[n] = (schweif, schwach)
        elif n in dimmbar:
            out[n] = (schweif, "gedimmt")
    return out
