"""Angaben zum Rechner fuer die Diagnose im Tracker (Feld "sys" in /pult/status, siehe INTERFACE.md).

Was sich nicht ermitteln laesst, fehlt. Rechnername, Benutzer, Schluessel und Seriennummern gehen nie mit."""

import glob
import os
import re
import subprocess
import sys

EDITIONEN = {"Professional": " Pro", "Core": " Home", "Enterprise": " Enterprise", "Education": " Education"}


def _text(pfad):
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return f.read(4000).replace("\0", "").strip()
    except OSError:
        return ""


def _befehl(*a):
    env = dict(os.environ)
    env.pop("LD_LIBRARY_PATH", None)                          # PyInstaller biegt ihn auf die eigenen Bibliotheken um
    try:
        return subprocess.run(a, capture_output=True, text=True, timeout=3, env=env).stdout
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def _windows():
    import ctypes
    import platform
    v, out = sys.getwindowsversion(), {"os": "windows"}
    if v.product_type != 1:
        out["name"] = "Windows Server"
    elif v.build >= 10240:
        out["name"] = f"Windows {11 if v.build >= 22000 else 10}{EDITIONEN.get(platform.win32_edition(), '')}"
    ticks = ctypes.windll.kernel32.GetTickCount64
    ticks.restype = ctypes.c_uint64
    out["uptime"] = int(ticks() // 1000)
    return out


def _mac():
    import platform
    import time
    out, start = {"os": "mac", "name": f"macOS {platform.mac_ver()[0]}".strip()}, re.search(r"sec = (\d+)", _befehl("/usr/sbin/sysctl", "-n", "kern.boottime"))
    if start:
        out["uptime"] = max(0, int(time.time()) - int(start[1]))
    return out


def _throttled():
    """Meldung der Pi-Firmware als Zahl oder None"""
    t = re.search(r"throttled=0x([0-9a-fA-F]+)", _befehl("vcgencmd", "get_throttled"))
    werte = [t[1]] if t else [_text(p) for p in glob.glob("/sys/devices/platform/soc*/*firmware/get_throttled")]
    try:
        return int(werte[0], 16)
    except (IndexError, ValueError):
        return None


def _usb_ma(port):
    """Hoechststrom laut USB-Angabe des Geraets, nur wenn es eindeutig zu finden ist"""
    name, treffer = port.split(":")[0].strip().lower(), set()
    for karte in glob.glob("/sys/class/sound/card*/device") if name else ():
        geraet = os.path.dirname(os.path.realpath(karte))     # die Karte haengt an einer Schnittstelle, die Angaben stehen eine Ebene hoeher
        if _text(geraet + "/product").lower() == name:
            ma = re.fullmatch(r"(\d+)mA", _text(geraet + "/bMaxPower"))
            if ma:
                treffer.add((geraet, int(ma[1])))
    return treffer.pop()[1] if len(treffer) == 1 else None


def _linux(port):
    modell, out = _text("/proc/device-tree/model"), {"os": "linux"}
    name = re.search(r'^PRETTY_NAME="?([^"\n]+)', _text("/etc/os-release"), re.M)
    if name:
        out["name"] = name[1][:60]
    try:
        out["uptime"] = int(float(_text("/proc/uptime").split()[0]))
    except (IndexError, ValueError):
        pass
    if modell.startswith("Raspberry Pi"):
        kurz = re.sub(r" Rev [\d.]+$", "", modell).replace(" Model ", " ").replace(" Plus", "+")
        kurz = re.sub(r"(\d) ([AB]\+?)(?= |$)", r"\1\2", kurz)   # "Raspberry Pi 3 Model B Plus Rev 1.3" -> "Raspberry Pi 3B+"
        system = re.sub(r"GNU/Linux | \(.*", "", out.get("name", ""))
        out.update(os="raspberry", board=modell[:60], name=(f"{kurz} ({system})" if system else kurz)[:60])
        try:
            out["temp"] = round(int(_text("/sys/class/thermal/thermal_zone0/temp")) / 1000, 1)
        except ValueError:
            pass
        t = _throttled()
        if t is not None:
            out.update(volt_low=bool(t & 1), volt_was=bool(t & 1 << 16))
    ma = _usb_ma(port)
    if ma is not None:
        out["usb_ma"] = ma
    return out


def lesen(port=""):
    """port: Name des offenen MIDI-Anschlusses. Kann etwas dauern, deshalb nie aus der Abfrage heraus aufrufen."""
    return _windows() if os.name == "nt" else _mac() if sys.platform == "darwin" else _linux(port)
