"""MIDI-Anschluesse ueber python-rtmidi: Geraete auflisten, oeffnen, Ausstecken bemerken."""

import re

from midi_pulte import profil_fuer


def sauber(port):
    """Anschlussname ohne die wechselnde Nummer am Ende (Windows: " 1", Linux: " 24:0")."""
    return re.sub(r"\s+\d+(:\d+)?$", "", port)


def paar(port):
    """Eingang und Ausgang eines Geraets heissen oft verschieden ("MIDIIN2 (x)" und "MIDIOUT2 (x)", "x In" und "x Out")"""
    return re.sub(r"\b(input|output|in|out)$", "", re.sub(r"^midi(in|out)(\d+)", r"midi\2", port.lower())).strip()


class Midi:
    _schwach = None, set()                          # Profil und seine Felder mit schwachem Licht

    def __init__(self):
        import rtmidi
        self._rt = rtmidi
        self._in, self._out = rtmidi.MidiIn(), rtmidi.MidiOut()      # nur zum Auflisten
        self._auf_in = self._auf_out = None
        self.port, self.profil = "", None

    def geraete(self):
        """[(Name, unterstuetzt)] aller MIDI-Eingaenge"""
        return [(n, profil_fuer(n) is not None) for n in dict.fromkeys(sauber(p) for p in self._in.get_ports())]

    def da(self):
        """Ist das geoeffnete Geraet noch eingesteckt?"""
        return bool(self.port) and any(sauber(p) == self.port for p in self._in.get_ports())

    def oeffnen(self, wunsch):
        """Gewuenschtes Geraet oder das erste passende oeffnen. -> True/False; OSError, wenn es belegt ist"""
        self.schliessen()
        ein, aus = self._in.get_ports(), self._out.get_ports()
        name = next((sauber(p) for p in ein if profil_fuer(sauber(p)) and (not wunsch or sauber(p) == wunsch)), None)
        i = next((k for k, p in enumerate(ein) if sauber(p) == name), None)
        if name is None:
            return False
        profil = profil_fuer(name)
        o = next((k for k, p in enumerate(aus) if paar(sauber(p)) == paar(name)), None)
        if o is None:
            o = next((k for k, p in enumerate(aus) if profil_fuer(sauber(p)) is profil), None)
        if o is None:
            return False
        m_in, m_out = self._rt.MidiIn(), self._rt.MidiOut()
        try:
            m_out.open_port(o)
            m_in.open_port(i)
            for m in getattr(profil, "START", ()):
                m_out.send_message(m)
        except Exception as exc:                    # rtmidi hat eigene Fehlerklassen
            m_in.delete()
            m_out.delete()
            raise OSError(str(exc)) from None
        self._auf_in, self._auf_out, self.port, self.profil = m_in, m_out, name, profil
        return True

    @property
    def modell(self):
        return self.profil.NAME if self.profil else ""

    @property
    def felder(self):
        """Felder, die es an diesem Geraet gibt, aufsteigend"""
        return sorted(self.profil.TASTEN.values()) if self.profil else []

    @property
    def dimmbar(self):
        """Felder, deren Lampe die Art "gedimmt" kennt"""
        return getattr(self.profil, "DIMMBAR", ())

    @property
    def kann_schwach(self):
        """Felder, deren Lampe schwach leuchten kann. Bei den anderen ist "schwach" dasselbe wie aus."""
        if self._schwach[0] is not self.profil:
            p = self.profil
            self._schwach = p, {n for n in self.felder if p.lampe(n, "blue", "schwach") != p.lampe(n, "blue", "aus")}
        return self._schwach[1]

    def ereignisse(self):
        """Alles seit dem letzten Aufruf: [{"midi": [...]}], bei Tasten mit "key" und "down", bei Fadern mit "fader" und "value", bei endlosen
        Drehreglern mit "fader" und "step" (Schritte, links negativ)."""
        out = []
        while self._auf_in:
            m = self._auf_in.get_message()
            if not m:
                break
            roh = list(m[0])
            if not roh or roh[0] >= 0xF0:           # SysEx, Takt und Aehnliches
                continue
            e, t, f = {"midi": roh[:3]}, self.profil.taste(roh), getattr(self.profil, "FADER", {}).get(tuple(roh[:2]))
            if t:
                e.update(key=t[0], down=t[1])
            elif f is not None and len(roh) > 2:
                e.update(fader=f, value=roh[2])
            elif len(roh) > 2 and roh[2] and tuple(roh[:2]) in getattr(self.profil, "REGLER", {}):
                e.update(fader=self.profil.REGLER[tuple(roh[:2])], step=roh[2] - 128 * (roh[2] > 63))
            out.append(e)
        return out

    @property
    def selbst_blinken(self):
        """Das Geraet kann nicht blinken: Dann schaltet das Programm die Lampe an und aus."""
        return getattr(self.profil, "SELBST_BLINKEN", False)

    @property
    def testfarben(self):
        """Farben fuer den Lampentest nach dem Anschliessen. Was auf dem Geraet gleich aussieht, kommt nur einmal vor."""
        bilder = {}
        for farbe in ("red", "green", "blue", "white") if self.profil else ():
            bilder.setdefault(repr(self.profil.lampe(0, farbe, "hell")), farbe)
        return list(bilder.values())

    @property
    def helligkeit(self):
        """Regelbar? "fine" = in vielen Stufen, "steps" = nur hell und dunkler, "none" = nicht"""
        return getattr(self.profil, "HELLIGKEIT", "none") if self.profil else ""

    def lampe(self, taste, farbe, art, prozent=100):
        if self._auf_out:
            for m in self.profil.lampe(taste, farbe, art, *([prozent] if hasattr(self.profil, "HELLIGKEIT") else [])):
                self._auf_out.send_message(m)

    @property
    def hat_schirm(self):
        """Textdisplay mit 4 Zeilen zu 68 Zeichen"""
        return bool(getattr(self.profil, "SCHIRM", 0))

    def schirm(self, zeile, text):
        if self._auf_out:
            self._auf_out.send_message(self.profil.schirm(zeile, text))

    def schliessen(self):
        try:
            for m in getattr(self.profil, "ENDE", ()) if self._auf_out else ():
                self._auf_out.send_message(m)
        except Exception:                           # Geraet ist schon weg
            pass
        for m in (self._auf_in, self._auf_out):
            if m:
                try:
                    m.close_port()
                    m.delete()
                except Exception:                   # Geraet ist schon weg
                    pass
        self._auf_in = self._auf_out = None
        self.port, self.profil = "", None
