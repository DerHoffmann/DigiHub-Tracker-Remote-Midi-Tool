"""HDMI-Ausgang: immer 1080p mit 50 Hz, auch wenn Monitor und Geraet 2K oder 4K koennen. Gehoert zu bild.py.
Spricht direkt mit cage (Wayland, wlr-output-management), damit auf Geraeten ohne Internet kein weiteres Paket noetig ist. Bleibt verbunden und stellt auch
einen Monitor um, der erst spaeter angesteckt wird."""
import os
import socket
import struct
import threading

BREITE, HOEHE, HZ = 1920, 1080, (50, 60)          # die erste Bildrate, die der Monitor kann


def auswahl(modi):
    """modi: {Nummer: (Breite, Hoehe, mHz)} -> Nummer, None = so lassen. Kann der Monitor kein 1080p, bleibt, was er selbst vorschlaegt"""
    passend = {n: m[2] for n, m in modi.items() if m[:2] == (BREITE, HOEHE)}
    for hz in HZ:
        nah = [n for n, mhz in passend.items() if abs(mhz - hz * 1000) < 600]
        if nah:
            return min(nah, key=lambda n: abs(passend[n] - hz * 1000))
    return max(passend, key=passend.get, default=None)


class Ausgang(threading.Thread):
    """stand: {Name des Ausgangs: (Breite, Hoehe, Hz)}"""

    def __init__(self, melden):
        super().__init__(daemon=True)
        self.melden, self.stand = melden, {}
        self._naechste, self._arten, self._koepfe, self._modi, self._versucht = 2, {1: "display"}, {}, {}, {}

    def _neu(self, art):
        n = self._naechste
        self._naechste += 1
        self._arten[n] = art
        return n

    def _senden(self, wer, was, daten=b""):
        self._s.sendall(struct.pack("=II", wer, (8 + len(daten)) << 16 | was) + daten)

    @staticmethod
    def _text(daten, ab=0):
        n = struct.unpack_from("=I", daten, ab)[0]
        return daten[ab + 4:ab + 3 + n].decode("utf-8", "replace"), ab + 4 + (n + 3) // 4 * 4

    def run(self):
        try:
            self._s = socket.socket(socket.AF_UNIX)
            self._s.connect(os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), os.environ.get("WAYLAND_DISPLAY", "wayland-0")))
            self._register = self._neu("register")
            self._senden(1, 1, struct.pack("=I", self._register))
            puffer = b""
            while True:
                teil = self._s.recv(65536)
                if not teil:
                    return
                puffer += teil
                while len(puffer) >= 8:
                    wer, kopf = struct.unpack_from("=II", puffer)
                    if len(puffer) < kopf >> 16:
                        break
                    self._ereignis(wer, kopf & 0xFFFF, puffer[8:kopf >> 16])
                    puffer = puffer[kopf >> 16:]
        except Exception as exc:                              # dann bleibt es bei der Einstellung des Monitors
            self.melden(f"output: {exc!r}")

    def _ereignis(self, wer, was, d):
        art = self._arten.get(wer)
        if art == "display" and was == 0:
            raise ConnectionError(self._text(d, 8)[0])
        if art == "register" and was == 0:
            name = struct.unpack_from("=I", d)[0]
            schnitt = self._text(d, 4)[0]
            if schnitt == "zwlr_output_manager_v1":
                self._verwalter = self._neu("verwalter")
                roh = schnitt.encode() + b"\0"
                self._senden(self._register, 0, struct.pack("=II", name, len(roh)) + roh.ljust((len(roh) + 3) // 4 * 4, b"\0") + struct.pack("=II", 1, self._verwalter))
        elif art == "verwalter" and was == 0:
            n = struct.unpack("=I", d)[0]
            self._arten[n], self._koepfe[n] = "kopf", {"name": "", "an": False, "modi": [], "jetzt": None}
        elif art == "verwalter" and was == 1:
            self._pruefen(struct.unpack("=I", d)[0])
        elif art == "kopf":
            k = self._koepfe.get(wer)
            if not k:
                return
            if was == 0:
                k["name"] = self._text(d)[0]
            elif was == 3:
                n = struct.unpack("=I", d)[0]
                self._arten[n], self._modi[n] = "modus", [0, 0, 0]
                k["modi"].append(n)
            elif was == 4:
                k["an"] = struct.unpack("=i", d)[0] == 1
            elif was == 5:
                k["jetzt"] = struct.unpack("=I", d)[0]
            elif was == 9:                                    # abgesteckt: beim naechsten Mal wieder umstellen
                self._versucht.pop(k["name"], None)
                self._koepfe.pop(wer, None)
        elif art == "modus" and wer in self._modi:
            if was == 0:
                self._modi[wer][:2] = struct.unpack("=ii", d)
            elif was == 1:
                self._modi[wer][2] = struct.unpack("=i", d)[0]
            elif was == 3:
                self._modi.pop(wer, None)
        elif art == "auftrag":
            self.melden("output: " + ("changed" if was == 0 else "the screen did not accept the change" if was == 1 else "changed meanwhile"))
            if was == 2:                                      # inzwischen hat sich etwas geaendert, der naechste Stand kommt gleich
                self._versucht.clear()
            self._senden(wer, 4)

    def _pruefen(self, serie):
        """Alle Ausgaenge sind gemeldet"""
        ziele, aendern = {}, False
        self.stand = {}
        for n, k in self._koepfe.items():
            modi = {m: tuple(self._modi[m]) for m in k["modi"] if m in self._modi}
            jetzt = modi.get(k["jetzt"])
            if k["an"] and jetzt:
                self.stand[k["name"]] = (*jetzt[:2], jetzt[2] / 1000)
            ziel = auswahl(modi) if k["an"] else None
            # jeder Monitor bekommt genau einen Versuch: lehnt er ab, bleibt das Bild, wie es war
            if ziel is not None and modi[ziel] != jetzt and self._versucht.get(k["name"]) != modi[ziel]:
                self._versucht[k["name"]], aendern = modi[ziel], True
                self.melden(f"output {k['name']}: {jetzt} -> {modi[ziel]}")
            else:
                ziel = None
            ziele[n] = ziel
        if not aendern:
            return
        auftrag = self._neu("auftrag")
        self._senden(self._verwalter, 0, struct.pack("=II", auftrag, serie))
        for n, ziel in ziele.items():                         # jeder Ausgang muss genannt werden, auch die unveraenderten
            if not self._koepfe[n]["an"]:
                self._senden(auftrag, 1, struct.pack("=I", n))
                continue
            teil = self._neu("teil")
            self._senden(auftrag, 0, struct.pack("=II", teil, n))
            if ziel is not None:
                self._senden(teil, 0, struct.pack("=I", ziel))
        self._senden(auftrag, 2)
