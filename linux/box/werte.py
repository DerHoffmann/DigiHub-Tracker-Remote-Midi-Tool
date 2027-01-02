"""Messwerte fuer die Anzeige am HDMI-Ausgang (nur im Debug-Modus): Auslastung des Geraets, Netz und Live-Bild. Gehoert zu bild.py.
Was sich nicht messen laesst, fehlt oder steht als "nicht messbar" da. Ein Pi 3 meldet die Auslastung der Grafik nicht, erst Pi 4 und 5."""
import collections
import glob
import os
import re
import shutil
import socket
import subprocess
import threading
import time

FENSTER_S = 5.0            # ueber so viele Sekunden wird gemittelt
LANGSAM = 0.6              # ab diesem Anteil der Zeit, in der ein Bild noch unterwegs ist, bremst das Netz


def _text(pfad):
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return f.read(20000).replace("\0", "").strip()
    except OSError:
        return ""


def _befehl(*a):
    try:
        return subprocess.run(a, capture_output=True, text=True, timeout=3, env={**os.environ, "PATH": os.environ.get("PATH", "") + ":/usr/sbin:/sbin:/usr/bin"}).stdout
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


class Strom:
    """Zerlegt den Live-Strom (multipart, je Bild mit Content-Length) in Bilder und misst dabei"""

    def __init__(self):
        self.neu()

    def neu(self):
        self._kopf, self._teile, self._offen, self._anfang, self._groesse, self._warten = b"", [], 0, None, 0, 0.0
        self._alles = b""
        self.neuestes, self.ohne_laenge = b"", False          # letztes fertiges Bild mit Kopf; True = so nicht zu zerlegen
        self.beginn, self.bilder = time.monotonic(), collections.deque(maxlen=400)          # (fertig, Bytes, Sekunden unterwegs)

    def gewartet(self, s):
        """So lange hat der Browser das Programm aufgehalten, das zaehlt nicht als Netz"""
        self._warten += s

    def rest(self, teil):
        """Zum Durchreichen: beim ersten Mal alles, was schon da war"""
        alles, self._alles = self._alles, None
        return teil if alles is None else alles

    def stueck(self, daten, jetzt):
        if self._alles is not None:
            self._alles = self._alles + daten if self.ohne_laenge or not self.bilder else None
        while daten:
            if self._anfang is None:
                self._anfang, self._warten = jetzt, 0.0
            if not self._offen:
                alt = len(self._kopf)
                self._kopf += daten
                ende = self._kopf.find(b"\r\n\r\n")
                if ende < 0:
                    self._kopf = self._kopf[-4000:]
                    return
                laenge = re.search(rb"content-length:\s*(\d+)", self._kopf[:ende], re.I)
                self._teile = [self._kopf[:ende + 4]]
                daten, self._kopf = daten[max(0, ende + 4 - alt):], b""
                if not laenge:
                    self.ohne_laenge = True
                    continue
                self._groesse, self._offen = int(laenge[1]), int(laenge[1]) + 2              # danach folgt noch ein Zeilenende
            n = min(len(daten), self._offen)
            self._offen -= n
            self._teile.append(daten[:n])
            daten = daten[n:]
            if not self._offen and self._groesse:
                self.bilder.append((jetzt, self._groesse, max(0.0, jetzt - self._anfang - self._warten)))
                self.neuestes, self._teile = b"".join(self._teile), []
                self._anfang, self._groesse = None, 0

    def stand(self, jetzt):
        """-> {} ohne Live-Bild, sonst Bilder/s, kB je Bild, Mbit/s, Anteil der Zeit unterwegs, groesste Luecke und Alter des letzten Bildes in s"""
        alle = list(self.bilder)
        if not alle:
            return {}
        zeit = min(FENSTER_S, max(1.0, jetzt - self.beginn))
        drin = [b for b in alle if b[0] > jetzt - zeit]
        zeiten = [b[0] for b in alle if b[0] > jetzt - zeit - 1] + [jetzt]
        menge = sum(b[1] for b in drin)
        return {"fps": len(drin) / zeit, "kb": menge / max(1, len(drin)) / 1000, "mbit": menge * 8 / zeit / 1e6, "unterwegs": min(1.0, sum(b[2] for b in drin) / zeit),
                "luecke": max([b - a for a, b in zip(zeiten, zeiten[1:])] or [0.0]), "alter": jetzt - alle[-1][0]}


class Guete:
    """Groesse des Live-Bildes wie die automatische Qualitaet bei YouTube: schnell kleiner, wenn es klemmt, und erst nach einer ruhigen Zeit wieder groesser.
    Der Tracker muss mehrere Groessen koennen, dann nennt er sie im Kopf der Antwort (bild.py). Sonst bleibt alles, wie es ist"""
    STUFEN = (480, 720, 1080)
    MEHR = 2.0                 # so viel groesser wird ein Bild je Stufe ungefaehr
    RUHE_S, RUHE_MAX_S = 10.0, 300.0

    def __init__(self):
        self.wahl, self.hoehe, self.ist = 0, 720, None        # wahl: 0 = automatisch. ist: was der Tracker zuletzt schickte, None = er kann nur eine Groesse
        self._seit = self._ruhig = self._hoch = self._geprueft = 0.0
        self._ruhe, self._schlecht = self.RUHE_S, 0

    def waehlen(self, hoehe):
        self.wahl = hoehe if hoehe in self.STUFEN else 0
        if self.wahl:
            self.hoehe = self.wahl

    def begonnen(self, ist, jetzt):
        """Ein Strom faengt an"""
        self.ist, self._seit, self._ruhig, self._schlecht = ist, jetzt, jetzt, 0

    def pruefen(self, w, gezeigt, jetzt):
        """Nach jedem Bild. w: Werte aus Strom.stand(), gezeigt: Bilder/s auf dem Bildschirm oder None. Aendert hoehe"""
        if self.wahl or self.ist is None or not w or jetzt - self._geprueft < 0.9 or jetzt - self._seit < 3:
            return
        self._geprueft, i = jetzt, self.STUFEN.index(self.hoehe)
        lahm = gezeigt is not None and jetzt - self._seit > 8 and gezeigt < 0.75 * w["fps"] - 0.2
        if w["unterwegs"] > LANGSAM or w["luecke"] > 1.2 or lahm:
            self._ruhig, self._schlecht = jetzt, self._schlecht + 1
            if i and self._schlecht >= 2:
                if self._hoch and jetzt - self._hoch < 30:    # eben erst groesser geworden und gleich gescheitert: beim naechsten Mal laenger warten
                    self._ruhe = min(self.RUHE_MAX_S, self._ruhe * 2)
                self.hoehe, self._hoch = self.STUFEN[i - 1], 0.0
            return
        self._schlecht = 0
        if self._hoch and jetzt - self._hoch > 60:
            self._ruhe, self._hoch = self.RUHE_S, 0.0
        if w["unterwegs"] * self.MEHR > 0.75 * LANGSAM:       # geht gerade so, das naechste waere zu viel
            self._ruhig = jetzt
        elif i + 1 < len(self.STUFEN) and self.ist >= self.hoehe and jetzt - self._ruhig >= self._ruhe:          # liefert er weniger als gewuenscht, gibt es nicht mehr
            self.hoehe, self._hoch = self.STUFEN[i + 1], jetzt


def urteil(w, deutsch=True):
    """Woran es liegt, in einem Satz. w: Werte aus Strom.stand() und Geraet.lesen()"""
    def t(de, en):
        return de if deutsch else en
    if "fps" not in w:
        return t("Gerade läuft kein Live-Bild.", "No live picture at the moment.")
    pi, netz = w.get("cpu", 0) >= 90, t("WLAN", "Wi-Fi") if w.get("wlan") else t("Netz", "network")
    if w["alter"] > 2:
        return t(f"Seit {w['alter']:.0f} s kommt kein Bild an.", f"No picture has arrived for {w['alter']:.0f} s.")
    if w["unterwegs"] > LANGSAM and not pi:
        return t(f"Bremse: {netz}. Die Bilder sind zu lange unterwegs.", f"Limit: {netz}. The pictures take too long to arrive.")
    if pi and w["unterwegs"] > LANGSAM or w.get("gezeigt") is not None and w["gezeigt"] < 0.8 * w["fps"] - 0.2:
        if w.get("gedrosselt") or w.get("spannung"):
            return t("Bremse: das Netzteil ist zu schwach, das Gerät läuft deshalb langsamer.", "Limit: the power supply is too weak, so the device runs slower.")
        return t("Bremse: dieses Gerät. Es kommt mit dem Anzeigen nicht nach.", "Limit: this device. It cannot display the pictures fast enough.")
    if w["luecke"] > max(0.4, 3 / max(w["fps"], 0.1)):
        if w.get("ping_max", 0) > 150:
            return t(f"Bremse: {netz}. Es hat Aussetzer.", f"Limit: {netz}. It has dropouts.")
        return t("Die Bilder kommen ungleichmäßig, das Netz antwortet aber schnell.", "The pictures arrive unevenly, but the network responds quickly.")
    return t(f"Netz und Gerät kommen mit. Der Tracker schickt {w['fps']:.0f} Bilder/s.", f"Network and device keep up. The tracker sends {w['fps']:.0f} pictures/s.")


class Geraet:
    """Werte des Geraets. lesen() einmal je Sekunde, nicht aus der Oberflaeche heraus"""

    def __init__(self):
        self._cpu, self._gpu, self._langsam, self._naechste = {}, None, {}, 0.0
        self.ping = collections.deque(maxlen=5)

    def _last(self):
        """-> (alle Kerne zusammen, der am staerksten belastete) in Prozent"""
        neu = {}
        for z in _text("/proc/stat").splitlines():
            f = z.split()
            if f and f[0].startswith("cpu"):
                zahlen = [int(x) for x in f[1:9]]
                neu[f[0]] = (sum(zahlen), zahlen[3] + zahlen[4])
        alt, self._cpu = self._cpu, neu
        last = {k: 100 * (1 - (neu[k][1] - alt[k][1]) / (neu[k][0] - alt[k][0])) for k in neu if k in alt and neu[k][0] > alt[k][0]}
        return {"cpu": last["cpu"], "kern": max(v for k, v in last.items() if k != "cpu")} if len(last) > 1 else {}

    def _grafik(self):
        """Auslastung des 3D-Teils aus der Zeit, die er gearbeitet hat (Pi 4 und 5)"""
        beste = None
        for pfad in (p for tiefe in ("*", "*/*", "*/*/*") for p in glob.glob(f"/sys/devices/platform/{tiefe}/gpu_stats")):          # nicht rekursiv: dort gibt es Verweise im Kreis
            for z in _text(pfad).splitlines()[1:]:
                f = z.split()
                if len(f) >= 4 and f[0] == "render":
                    beste = (int(f[1]), int(f[3]))
        alt, self._gpu = self._gpu, beste
        return {"gpu": min(100.0, 100 * (beste[1] - alt[1]) / (beste[0] - alt[0]))} if alt and beste and beste[0] > alt[0] else {}

    @staticmethod
    def _karte(ziel):
        """Netzwerkkarte, ueber die der Tracker erreicht wird"""
        m = re.search(r"\bdev (\S+)", _befehl("ip", "-4", "route", "get", ziel))
        return m[1] if m else ""

    def _selten(self, ziel):
        """Alles, wofuer ein Programm laufen muss: alle paar Sekunden"""
        d = {}
        if shutil.which("vcgencmd"):
            m = re.search(r"=(\d+)", _befehl("vcgencmd", "measure_clock", "v3d"))
            if m:
                d["gpu_mhz"] = int(m[1]) // 1_000_000
            m = re.search(r"=0x([0-9a-fA-F]+)", _befehl("vcgencmd", "get_throttled"))
            if m:
                d["gedrosselt"], d["spannung"] = bool(int(m[1], 16) & 0xE), bool(int(m[1], 16) & 1)
        karte = self._karte(ziel) if ziel else ""
        if karte:
            d["karte"], d["wlan"] = karte, os.path.isdir(f"/sys/class/net/{karte}/wireless") or karte.startswith("wl")
            if d["wlan"]:
                link = _befehl("iw", "dev", karte, "link")
                for name, muster in (("dbm", r"signal: (-\d+)"), ("rate", r"[rt]x bitrate: ([\d.]+)"), ("mhz", r"freq: (\d+)")):
                    m = re.search(muster, link)
                    if m:
                        d[name] = float(m[1])
                d["sparen"] = "on" in _befehl("iw", "dev", karte, "get", "power_save").split()
            else:
                try:
                    d["rate"] = float(_text(f"/sys/class/net/{karte}/speed"))
                except ValueError:
                    pass
        return d

    def _antwortzeit(self, ziel, port):
        """Nur verbinden und wieder trennen: das beantwortet der Rechner selbst, auch wenn der Tracker gerade viel zu tun hat"""
        beginn = time.monotonic()
        try:
            socket.create_connection((ziel, port), timeout=2).close()
            self.ping.append((time.monotonic() - beginn) * 1000)
        except OSError:
            self.ping.append(2000.0)

    def lesen(self, ziel="", port=0):
        jetzt, w = time.monotonic(), {**self._last(), **self._grafik()}
        speicher = {k: int(v) // 1000 for k, v in re.findall(r"^(\w+):\s+(\d+) kB", _text("/proc/meminfo"), re.M)}
        if "MemAvailable" in speicher:
            w["ram"], w["ram_alle"] = speicher["MemTotal"] - speicher["MemAvailable"], speicher["MemTotal"]
        if speicher.get("CmaTotal"):
            w["bildspeicher"], w["bildspeicher_alle"] = speicher["CmaTotal"] - speicher.get("CmaFree", 0), speicher["CmaTotal"]
        takt = _text("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
        if takt.isdigit():
            w["cpu_mhz"] = int(takt) // 1000
        grad = _text("/sys/class/thermal/thermal_zone0/temp")
        if grad.isdigit():
            w["grad"] = int(grad) / 1000
        if jetzt >= self._naechste:
            self._naechste, self._langsam = jetzt + 3, self._selten(ziel)
            if ziel:
                self._antwortzeit(ziel, port)
        w.update(self._langsam)
        if ziel and self.ping:
            w["ping"], w["ping_max"] = self.ping[-1], max(self.ping)
        return w


def zeilen(w, deutsch=True):
    """-> Text fuer den Bildschirm"""
    def t(de, en):
        return de if deutsch else en
    def z(wert, stellen=0):
        s = f"{wert:.{stellen}f}"
        return s.replace(".", ",") if deutsch else s
    nicht = t("nicht messbar", "not available")
    cpu = f"{z(w['cpu'])} %  ({t('stärkster Kern', 'busiest core')} {z(w['kern'])} %)" if "cpu" in w else nicht
    for da, text in (("cpu_mhz", "  {} MHz"), ("grad", "  {} °C")):
        cpu += text.format(z(w[da])) if da in w else ""
    cpu += t("  GEDROSSELT", "  THROTTLED") if w.get("gedrosselt") else ""
    cpu += t("  NETZTEIL ZU SCHWACH", "  POWER SUPPLY TOO WEAK") if w.get("spannung") else ""
    out = [("CPU", cpu), ("RAM", f"{w['ram']} / {w['ram_alle']} MB  ({z(100 * w['ram'] / w['ram_alle'])} %)" if "ram" in w else nicht)]
    gpu = f"{z(w['gpu'])} %" if "gpu" in w else t("Auslastung ", "load ") + nicht
    gpu += f"  {w['gpu_mhz']} MHz" if "gpu_mhz" in w else ""
    gpu += f"  {t('Bildspeicher', 'picture memory')} {w['bildspeicher']} / {w['bildspeicher_alle']} MB" if "bildspeicher" in w else ""
    gpu += "" if w.get("chip") is None else t("  zeichnet mit", "  in use") if w["chip"] else t("  AUS, der Prozessor zeichnet", "  OFF, the processor draws")
    out.append(("GPU", gpu))
    if w.get("hdmi"):
        out.append((t("Ausgang", "Output"), "   ".join(f"{b}x{h}  {z(hz)} Hz" for b, h, hz in w["hdmi"].values())))
    if "karte" in w:
        netz = t("WLAN", "Wi-Fi") + (f" {'5' if w['mhz'] > 4000 else '2,4' if deutsch else '2.4'} GHz" if "mhz" in w else "") if w["wlan"] else t("Kabel", "Cable")
        netz += f"  {z(w['dbm'])} dBm" if "dbm" in w else ""
        netz += f"  {z(w['rate'])} Mbit/s" if w.get("rate", 0) > 0 else ""
        netz += t("  Stromsparen an", "  power saving on") if w.get("sparen") else ""
        netz += f"  {t('Antwort', 'response')} {z(w['ping'])} ms (max {z(w['ping_max'])})" if "ping" in w else ""
        out.append((t("Netz", "Network"), netz))
    if "fps" in w:
        bild = f"MJPEG  {w['breite']}x{w['hoehe']}" if w.get("breite") else "MJPEG"
        if "wahl" in w:
            bild += "  " + (t("Größe fest vom Tracker", "size fixed by the tracker") if w["ist"] is None else t("automatisch", "automatic") if not w["wahl"] else t("fest", "fixed"))
        out.append(("Stream", f"{bild}  {z(w['mbit'], 1)} Mbit/s  {z(w['kb'])} kB/{t('Bild', 'picture')}"))
        text = f"{t('empfangen', 'received')} {z(w['fps'], 1)}/s"
        text += f"  {t('gezeigt', 'shown')} {z(w['gezeigt'], 1)}/s" if w.get("gezeigt") is not None else ""
        out.append((t("Bilder", "Pictures"), text + f"  {t('größte Lücke', 'longest gap')} {z(w['luecke'] * 1000)} ms  {t('unterwegs', 'in transit')} {z(w['unterwegs'] * 100)} %"))
    breit = max(len(n) for n, _ in out) + 2
    return "\n".join([n.ljust(breit) + text for n, text in out] + ["→ " + urteil(w, deutsch)])


class Messer(threading.Thread):
    """Misst jede Sekunde, solange der Debug-Modus an ist. ziel() -> "ip:port" des Trackers, zeigen(text, w) in der Oberflaeche"""

    def __init__(self, strom, guete, ziel, zeigen, deutsch):
        super().__init__(daemon=True)
        self.guete = guete
        self.strom, self.ziel, self.zeigen, self.deutsch = strom, ziel, zeigen, deutsch
        self.ausgang = None                                   # ausgang.Ausgang, setzt bild.py
        self.chip = None                                      # zeichnet der Grafikchip? Setzt bild.py
        self.an, self._seite = threading.Event(), collections.deque(maxlen=200)

    def seite(self, breite, hoehe):
        """Die Seite hat gerade ein Bild gezeigt"""
        self._seite.append((time.monotonic(), breite, hoehe))

    def gezeigt(self):
        """-> {} oder Bilder/s auf dem Bildschirm und Groesse des letzten"""
        alle, jetzt = list(self._seite), time.monotonic()
        if not alle:
            return {}
        zeit = min(FENSTER_S, max(1.0, jetzt - self.strom.beginn))
        return {"gezeigt": sum(s[0] > jetzt - zeit for s in alle) / zeit, "breite": alle[-1][1], "hoehe": alle[-1][2]}

    def messen(self, geraet):
        ip, _, port = self.ziel().partition(":")
        return {**geraet.lesen(ip, int(port or 80)), **self.strom.stand(time.monotonic()), **self.gezeigt(), "wahl": self.guete.wahl, "ist": self.guete.ist, "chip": self.chip, "hdmi": dict(self.ausgang.stand) if self.ausgang else {}}

    def run(self):
        geraet = None
        while True:
            if not self.an.is_set():
                geraet = None
                self.an.wait()
            geraet = geraet or Geraet()
            try:
                w = self.messen(geraet)
                self.zeigen(zeilen(w, self.deutsch), w)
            except Exception as exc:                          # eine Anzeige zum Fehlersuchen darf selbst nichts kaputt machen
                self.zeigen(f"Debug: {exc!r}", {})
            time.sleep(1)
