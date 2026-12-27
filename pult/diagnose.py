"""Angaben zum Rechner fuer die Diagnose im Tracker (Feld "sys" in /pult/status, siehe INTERFACE.md).

Was sich nicht ermitteln laesst, fehlt. Rechnername, Benutzer, Schluessel und Seriennummern gehen nie mit."""

import glob
import os
import re
import subprocess
import sys

EDITIONEN = {"Professional": " Pro", "Core": " Home", "Enterprise": " Enterprise", "Education": " Education"}

HEISS_C, PLATTE_MB, SPEICHER_MB, WLAN_DBM = 80, 200, 60, -75          # ab hier warnt das Pult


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


def _platte():
    """-> (freier Platz auf der SD-Karte in MB, nur noch lesbar?) oder None"""
    try:
        s = os.statvfs("/")
        return s.f_bavail * s.f_frsize // 10 ** 6, bool(s.f_flag & os.ST_RDONLY)
    except (AttributeError, OSError):
        return None


def _wlan_dbm():
    """Empfang in dBm, nur wenn der Pi gerade ueber WLAN im Netz ist"""
    wege = [z.split() for z in _text("/proc/net/route").splitlines()[1:]]
    wege = sorted((int(w[6]), w[0]) for w in wege if len(w) > 6 and w[1] == "00000000" and w[6].isdigit())
    if not wege or not wege[0][1].startswith("wl"):
        return None
    m = re.search(rf"^\s*{re.escape(wege[0][1])}:\s+\S+\s+\S+\s+(-\d+)", _text("/proc/net/wireless"), re.M)
    return int(m[1]) if m else None


def _pi_werte(out):
    """Weitere Messwerte und daraus die Warnungen (Kuerzel, den Text dazu hat der Tracker)"""
    warn, t = [], _throttled()
    if t is not None:
        out.update(volt_low=bool(t & 1), volt_was=bool(t & 1 << 16), slow=bool(t & 4))
        warn += ["volt"] * out["volt_low"] + ["slow"] * out["slow"]
    if out.get("temp", 0) >= HEISS_C:
        warn.append("hot")
    platte = _platte()
    if platte:
        out["disk_mb"] = platte[0]
        warn += ["readonly"] if platte[1] else ["disk"] if platte[0] < PLATTE_MB else []
    m = re.search(r"^MemAvailable:\s+(\d+) kB", _text("/proc/meminfo"), re.M)
    if m:
        out["ram_mb"] = int(m[1]) // 1000
        warn += ["memory"] * (out["ram_mb"] < SPEICHER_MB)
    dbm = _wlan_dbm()
    if dbm is not None:
        out["wifi_dbm"] = dbm
        warn += ["wifi"] * (dbm < WLAN_DBM)
    out["warn"] = warn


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
        _pi_werte(out)
    ma = _usb_ma(port)
    if ma is not None:
        out["usb_ma"] = ma
    return out


def lesen(port=""):
    """port: Name des offenen MIDI-Anschlusses. Kann etwas dauern, deshalb nie aus der Abfrage heraus aufrufen."""
    return _windows() if os.name == "nt" else _mac() if sys.platform == "darwin" else _linux(port)
