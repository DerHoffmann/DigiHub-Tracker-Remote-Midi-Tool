"""Neue Versionen von GitHub holen (Windows-exe; auf dem Mac nur suchen und die Download-Seite zeigen).

Gesucht wird das neueste veroeffentlichte Release, Entwuerfe zaehlen nicht. Eingespielt wird nur auf Knopfdruck, denn das
Pult ist dabei ein paar Sekunden getrennt. Die laufende exe wird umbenannt (Windows erlaubt das), die neue kommt an ihre
Stelle. So bleiben Verknuepfungen und Autostart gueltig, und wenn etwas schiefgeht, kommt die alte zurueck."""

import hashlib
import json
import logging
import os
import re
import ssl
import subprocess
import sys
import threading
import urllib.request

from pult import PULT_VERSION
from pult.konfig import MAC

REPO = "DerHoffmann/DigiHub-Tracker-Remote-Midi-Tool"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
QUELLE = f"https://github.com/{REPO}/releases/download/"
SEITE = f"https://github.com/{REPO}/releases/latest"
EXE = "DigiHub-Tracker-Remote-Midi-Tool.exe"
ERSTE_SUCHE_S, SUCHE_S = 10, 6 * 3600
MAX_GROESSE = 300_000_000
DEINSTALLATION = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{B1D0B0A5-5E0C-4F0E-9C1B-6E1C6B0F2A47}_is1"


def nummer(text):
    """"v1.9.1" -> (1, 9, 1), "v1.10" -> (1, 10, 0), sonst None"""
    m = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?", str(text or ""))
    return tuple(int(x or 0) for x in m.groups()) if m else None


def _oeffnen(url):
    # im Mac-Paket steckt keine Liste vertrauenswuerdiger Zertifikate, die vom System liegt immer dort
    tls = ssl.create_default_context(cafile="/etc/ssl/cert.pem") if MAC else None
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "DigiHub-Tracker-Remote-Midi-Tool"}), timeout=15, context=tls)


def suchen():
    """-> {"version", "url", "groesse", "sha256"} oder None, wenn es nichts Neueres gibt. OSError/ValueError bei Problemen"""
    with _oeffnen(API) as r:
        d = json.loads(r.read(2_000_000))
    neu = nummer(d.get("tag_name")) if isinstance(d, dict) else None
    if not neu:
        raise ValueError("unexpected answer from GitHub")
    if neu <= nummer(PULT_VERSION):
        return None
    if MAC:                                                    # nicht jedes Release muss eine Mac-Version haben
        da = any(str(a.get("name")).endswith("_mac_arm64.dmg") for a in d.get("assets") or [])
        return {"version": d["tag_name"].lstrip("v")} if da else None
    for a in d.get("assets") or []:
        if a.get("name") == EXE:
            url, summe, groesse = str(a.get("browser_download_url")), str(a.get("digest")), a.get("size")
            if not url.startswith(QUELLE) or not re.fullmatch(r"sha256:[0-9a-f]{64}", summe) or not isinstance(groesse, int) or not 0 < groesse <= MAX_GROESSE:
                raise ValueError("release without a usable checksum")
            return {"version": d["tag_name"].lstrip("v"), "url": url, "groesse": groesse, "sha256": summe[7:]}
    raise ValueError("release without an exe")


def laden(neu, ziel, fortschritt=lambda prozent: None):
    """Herunterladen und pruefen. Bei einem Fehler bleibt keine Datei zurueck."""
    summe, da = hashlib.sha256(), 0
    try:
        with open(ziel, "wb") as f, _oeffnen(neu["url"]) as r:
            while block := r.read(262_144):
                da += len(block)
                if da > neu["groesse"]:
                    break
                summe.update(block)
                f.write(block)
                fortschritt(da * 100 // neu["groesse"])
        if da != neu["groesse"] or summe.hexdigest() != neu["sha256"]:
            raise ValueError("download damaged")
    except BaseException:
        _weg(ziel)
        raise


def _weg(datei):
    try:
        os.remove(datei)
    except OSError:
        pass


def austauschen(exe):
    """exe.neu an die Stelle der laufenden exe setzen und starten. Geht das nicht, bleibt die alte."""
    os.replace(exe, exe + ".alt")
    try:
        os.replace(exe + ".neu", exe)
        # ohne die Angaben von PyInstaller, sonst haelt sich die neue exe fuer einen Teil der alten
        umgebung = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI", "_MEI"))}
        subprocess.Popen([exe, "--after-update"], env={**umgebung, "PYINSTALLER_RESET_ENVIRONMENT": "1"}, cwd=os.path.dirname(exe), close_fds=True)
    except BaseException:
        os.replace(exe + ".alt", exe)
        raise


def nach_dem_update():
    """Die Liste der installierten Programme soll die neue Version zeigen"""
    if not os.path.exists(os.path.join(os.path.dirname(sys.executable), "unins000.exe")):
        return
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, DEINSTALLATION, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, PULT_VERSION)
    except OSError as exc:
        logging.warning("Installed version: %s", exc)


class Updater:
    """Zustand fuer das Fenster: "" (noch nichts), "sucht", "aktuell", "da", "laedt", "startet" oder "fehler" """

    def __init__(self, melden=lambda version: None, beenden=lambda: None):
        self.melden, self.beenden = melden, beenden
        self.zustand, self.fehler, self.prozent, self.neu = "", "", 0, None
        self.kann = bool(getattr(sys, "frozen", False)) and not MAC        # aus dem Quelltext gestartet gibt es keine exe zum Austauschen
        self.sperre, self.ende = threading.Lock(), threading.Event()

    def stand(self):
        return {"zustand": self.zustand, "fehler": self.fehler, "prozent": self.prozent, "version": self.neu["version"] if self.neu else "", "kann": self.kann}

    def start(self):
        threading.Thread(target=self._regelmaessig, daemon=True).start()

    def _regelmaessig(self):
        gemeldet, warten = "", ERSTE_SUCHE_S
        while not self.ende.wait(warten):
            warten = SUCHE_S
            if self.kann:
                _weg(sys.executable + ".alt")                  # vom letzten Update, jetzt nicht mehr in Benutzung
            self.suche(still=True)
            if self.neu and self.neu["version"] != gemeldet:
                gemeldet = self.neu["version"]
                self.melden(gemeldet)

    def suche(self, still=False):
        """still: ein Fehler (z. B. kein Internet) wird nur protokolliert"""
        if not self.sperre.acquire(blocking=False):
            return
        try:
            vorher = self.zustand
            if not still:
                self.zustand = "sucht"
            try:
                self.neu = suchen()
                self.zustand, self.fehler = ("da" if self.neu else "aktuell"), ""
            except (OSError, ValueError) as exc:
                logging.info("Update check: %s", exc)
                self.zustand, self.fehler = (vorher, self.fehler) if still else ("fehler", "suche")
        finally:
            self.sperre.release()

    def einspielen(self):
        if not self.neu or not self.kann or not self.sperre.acquire(blocking=False):
            return
        try:
            exe, neu = sys.executable, self.neu
            self.zustand, self.fehler, self.prozent = "laedt", "", 0
            logging.info("Update to %s", neu["version"])
            try:
                laden(neu, exe + ".neu", lambda p: setattr(self, "prozent", p))
            except (OSError, ValueError) as exc:
                logging.warning("Update download: %s", exc)
                self.zustand, self.fehler = "fehler", "ordner" if isinstance(exc, PermissionError) else "laden"
                return
            try:
                austauschen(exe)
            except OSError as exc:
                logging.warning("Update install: %s", exc)
                _weg(exe + ".neu")
                self.zustand, self.fehler = "fehler", "ordner"
                return
            self.zustand = "startet"
            self.beenden()                                     # die neue exe wartet, bis diese hier weg ist
        finally:
            self.sperre.release()
