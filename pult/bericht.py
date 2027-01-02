"""Fehlerbericht: alles, was man zum Suchen eines Fehlers braucht, in einem Text. Schluessel, PIN und Passwoerter werden darin unkenntlich gemacht."""

import json
import os
import platform
import re
import sys
import time

from pult import PULT_VERSION, diagnose, konfig

LOG_MAX = 1_500_000        # so viel vom Ende eines Protokolls
GEHEIM = re.compile(r"((?:desk|token|session|sitzung|psk|passwort|password|schluessel|X-DH-Token|X-Pult-Key)[\"']?\s*[=:]\s*[\"']?)[^\s\"'&;,]+", re.I)


def ende(pfad, n=LOG_MAX):
    try:
        with open(pfad, "rb") as f:
            f.seek(max(0, os.path.getsize(pfad) - n))
            return f.read().decode("utf-8", "replace")
    except OSError as exc:
        return f"({exc.strerror or exc})"


def unkenntlich(text, geheim=()):
    werte = {str(g) for g in geheim if g}
    for n in konfig.PROFILE:
        werte |= {konfig.laden(n)["schluessel"], konfig.pin(n)}
    for g in sorted((w for w in werte if len(w) >= 4), key=len, reverse=True):
        text = text.replace(g, "***")
    return GEHEIM.sub(r"\1***", text)


def _einstellungen():
    c = konfig.laden()
    return {"profile": c["profil"], "tracker": f"{c['ip']}:{c['port']}", "midi": c["midi"], "has_key": bool(c["schluessel"]), "has_pin": bool(konfig.pin()),
            "view": konfig.ansicht(), "debug": konfig.debug(), "language": konfig.sprache() or "auto"}


def erstellen(teile=(), geheim=(), stand=None):
    """teile: weitere (Ueberschrift, Text). stand: was das Pult gerade meldet"""
    try:
        system = diagnose.lesen()
    except Exception as exc:                                  # ein Bericht ohne diese Angaben ist besser als keiner
        system = {"error": str(exc)}
    kopf = {"version": PULT_VERSION, "time": time.strftime("%Y-%m-%d %H:%M:%S %z"), "platform": platform.platform(), "python": sys.version.split()[0], "system": system,
            "settings": _einstellungen(), **({"state": stand} if stand is not None else {})}
    text = "DigiHub-Tracker-Remote-Midi-Tool: debug report\nKeys, PINs and passwords are removed. Names of rooms and Wi-Fi and IP addresses in the local network are included.\n\n" + json.dumps(kopf, indent=2, ensure_ascii=False, default=str)
    for titel, inhalt in teile:
        text += f"\n\n===== {titel}\n{str(inhalt).rstrip()}"
    return unkenntlich(text, geheim) + "\n"


def protokolle():
    """Windows und Mac: die Dateien, die das Programm selbst schreibt"""
    pfad = os.path.join(konfig.ordner(), "pult.log")
    return [(os.path.basename(p), ende(p)) for p in (pfad + ".1", pfad) if os.path.exists(p)]


LINUX = (("Services", ("systemctl", "status", "--no-pager", "-l", "-n", "0", "digihub-pult", "digihub-box", "digihub-schirm", "ssh")),
         ("Network", ("ip", "-br", "addr")), ("Devices", ("nmcli", "dev")), ("Routes", ("ip", "route")), ("Wi-Fi", ("iw", "dev")),
         ("USB", ("lsusb",)), ("Clock", ("timedatectl",)), ("Memory", ("free", "-m")), ("Storage", ("df", "-h", "/")), ("Programs", ("ps", "-eo", "pid,pcpu,pmem,rss,etime,comm", "--sort=-pcpu")),
         ("Power", ("vcgencmd", "get_throttled")), ("Screens", ("sh", "-c", "head -n 3 /sys/class/drm/card*-*/status /sys/class/drm/card*-*/modes")),
         ("System messages", ("journalctl", "--no-pager", "-b", "-p", "warning", "-n", "300")),
         ("Log", ("journalctl", "--no-pager", "-b", "-o", "short-iso-precise", "-n", "8000", *(f"_SYSTEMD_UNIT=digihub-{d}.service" for d in ("pult", "box", "schirm", "update", "schirm-einbau")), "_COMM=cage", "_COMM=python3", "_COMM=digihub-pult", "_COMM=WebKitWebProces")))


def linux(lauf):
    """lauf(*befehl, zeit=) -> (Rueckgabe, Ausgabe)"""
    return [(titel, lauf(*befehl, zeit=15)[1][-LOG_MAX:]) for titel, befehl in LINUX]


def dateiname():
    return time.strftime(f"DigiHub-Midi-debug_{PULT_VERSION}_%Y-%m-%d_%H%M.txt")
