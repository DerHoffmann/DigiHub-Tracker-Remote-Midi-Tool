"""Einstellungen des Pult-Programms. Windows: Schluessel mit DPAPI verschluesselt, Mac: im Schluesselbund, Linux: Datei nur fuer den Benutzer lesbar."""

import base64
import json
import os
import sys

WINDOWS, MAC = sys.platform.startswith("win"), sys.platform == "darwin"


def ordner():
    if os.environ.get("DIGIHUB_PULT_ORDNER"):
        return os.environ["DIGIHUB_PULT_ORDNER"]
    if WINDOWS:
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "DigiHubPult")
    if MAC:
        return os.path.expanduser("~/Library/Application Support/DigiHub-Tracker-Remote-Midi-Tool")
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "digihub-pult")


def _dpapi(daten, verschluesseln):
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]
    puffer = ctypes.create_string_buffer(daten, len(daten))
    ein, aus = Blob(len(daten), ctypes.cast(puffer, ctypes.POINTER(ctypes.c_char))), Blob()
    c32, k32 = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.WinDLL("kernel32")
    k32.LocalFree.argtypes = [ctypes.c_void_p]
    fn = c32.CryptProtectData if verschluesseln else c32.CryptUnprotectData
    if not fn(ctypes.byref(ein), None, None, None, None, 1, ctypes.byref(aus)):        # 1 = nie nachfragen
        raise OSError(f"DPAPI-Fehler {ctypes.get_last_error()}")
    try:
        return ctypes.string_at(aus.p, aus.n)
    finally:
        k32.LocalFree(ctypes.cast(aus.p, ctypes.c_void_p))


def _lesen(name):
    try:
        with open(os.path.join(ordner(), name), encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _schreiben(name, daten):
    os.makedirs(ordner(), exist_ok=True)
    datei_schreiben(os.path.join(ordner(), name), daten)


def datei_schreiben(ziel, daten):
    """Ganz oder gar nicht, auch wenn mittendrin der Strom weg ist"""
    fd = os.open(ziel + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(daten, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(ziel + ".tmp", ziel)


def pruefen(ip, port):
    """-> (ip, port) oder ValueError"""
    ip = str(ip or "").strip()
    if not ip or len(ip) > 100 or any(c in ip for c in "/:@? \t\r\n"):
        raise ValueError("ip")
    try:
        port = int(port)
    except (TypeError, ValueError):
        raise ValueError("port") from None
    if not 1 <= port <= 65535:
        raise ValueError("port")
    return ip, port


def laden():
    """-> {"ip", "port", "midi", "schluessel"}; der Schluessel ist "", wenn er fehlt oder nicht lesbar ist"""
    d = _lesen("einstellungen.json")
    key = str(d.get("schluessel") or "")
    if key.startswith("dpapi:"):
        try:
            key = _dpapi(base64.b64decode(key[6:]), False).decode("utf-8")
        except Exception:                            # anderes Windows-Konto oder anderer PC
            key = ""
    elif key == "keychain":
        from pult import mac
        key = mac.schluessel_lesen(ordner())
    port = d.get("port")
    return {"ip": str(d.get("ip") or ""), "port": port if isinstance(port, int) else 8100, "midi": str(d.get("midi") or ""), "schluessel": key}


def speichern(ip, port, midi, schluessel):
    ip, port = pruefen(ip, port)
    key = schluessel
    if WINDOWS and key:
        key = "dpapi:" + base64.b64encode(_dpapi(key.encode("utf-8"), True)).decode("ascii")
    elif MAC and key:
        from pult import mac
        mac.schluessel_speichern(ordner(), key)
        key = "keychain"
    _schreiben("einstellungen.json", {"ip": ip, "port": port, "midi": midi, "schluessel": key})


def import_datei(pfad):
    """pult.json aus dem Tracker lesen -> {"ip", "port", "schluessel"} oder ValueError"""
    try:
        with open(pfad, encoding="utf-8-sig") as f:
            return import_text(f.read())
    except (OSError, ValueError):
        raise ValueError("datei") from None


def import_text(text):
    """Inhalt der pult.json, sonst wie import_datei"""
    try:
        d = json.loads(text.lstrip("\ufeff"))
        ip, port = pruefen(d.get("ip"), d.get("port"))
        key = str(d.get("schluessel") or "").strip()
    except (ValueError, AttributeError):
        raise ValueError("datei") from None
    if not key:
        raise ValueError("datei")
    return {"ip": ip, "port": port, "schluessel": key}


def belegung_laden():
    d = _lesen("belegung.json")
    keys = d.get("keys")
    return (str(d.get("rev") or ""), keys) if isinstance(keys, dict) else ("", {})


def belegung_speichern(rev, keys):
    _schreiben("belegung.json", {"rev": rev, "keys": keys})


def einzeln():
    """False, wenn das Programm mit diesen Einstellungen schon laeuft (Linux, Mac; unter Windows prueft das Fenster)"""
    if WINDOWS:
        return True
    import fcntl
    os.makedirs(ordner(), exist_ok=True)
    einzeln.griff = open(os.path.join(ordner(), "laeuft.lock"), "w")          # bleibt bis zum Ende offen
    try:
        fcntl.flock(einzeln.griff, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True
