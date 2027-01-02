"""Einstellungen des Pult-Programms. Windows: Schluessel mit DPAPI verschluesselt, Mac: im Schluesselbund, Linux: Datei nur fuer den Benutzer lesbar."""

import base64
import json
import logging
import os
import sys

WINDOWS, MAC = sys.platform.startswith("win"), sys.platform == "darwin"
PROFILE = (1, 2)
SKALA = (50, 60, 70, 80, 90, 100, 110, 125, 150, 175, 200)          # Groesse der Raum-Ansicht in Prozent
GUETE = (0, 480, 720, 1080)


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


def _profil(d):
    return 2 if d.get("profil") == 2 else 1


def _zugang(d, n):
    """Der Teil der Datei mit Adresse und Schluessel. Profil 1 liegt ganz oben wie vor 1.14, so passen alte Dateien ohne Umbau."""
    if n == 1:
        return d
    return d["profil2"] if isinstance(d.get("profil2"), dict) else {}


def _konto(n):
    """Name des Eintrags im Schluesselbund (Mac)"""
    return ordner() if n == 1 else ordner() + "#2"


def _zu(text, konto):
    """Geheimes so, wie es in der Datei stehen darf"""
    if WINDOWS and text:
        return "dpapi:" + base64.b64encode(_dpapi(text.encode("utf-8"), True)).decode("ascii")
    if MAC and text:
        from pult import mac
        mac.schluessel_speichern(konto, text)
        return "keychain"
    return text


def _auf(wert, konto):
    """Gegenstueck zu _zu. "" = fehlt oder nicht lesbar"""
    wert = str(wert or "")
    if wert.startswith("dpapi:"):
        try:
            return _dpapi(base64.b64decode(wert[6:]), False).decode("utf-8")
        except Exception:                            # anderes Windows-Konto oder anderer PC
            return ""
    if wert == "keychain":
        from pult import mac
        return mac.schluessel_lesen(konto)
    return wert


def pin(profil=None):
    """PIN des Raum-Bedieners fuer die Raum-Ansicht, "" = keine"""
    d = _lesen("einstellungen.json")
    n = profil or _profil(d)
    return _auf(_zugang(d, n).get("pin"), _konto(n) + "#pin")


def pin_speichern(neu, profil=None):
    """"" loescht sie. ValueError, wenn es keine PIN sein kann: Der Tracker nimmt nur 4 bis 12 Ziffern."""
    neu = str(neu or "").strip()
    if neu and not (neu.isascii() and neu.isdigit() and 4 <= len(neu) <= 12):
        raise ValueError("pin")
    d = _lesen("einstellungen.json")
    n = profil or _profil(d)
    z = {**_zugang(d, n), "pin": _zu(neu, _konto(n) + "#pin")}
    _schreiben("einstellungen.json", z if n == 1 else {**d, "profil2": z})


def ansicht():
    """Raum-Ansicht: {"an", "schirm": Nummer des Bildschirms ab 0, "bedienen": darf man dort auch schalten, "bild": {Profil: Kamera, die der Bildschirm zeigt}, "skala": Groesse in Prozent, "guete": Hoehe des Live-Bildes, 0 = automatisch}"""
    d = _lesen("ansicht.json")
    schirm, bild = d.get("schirm"), d.get("bild")
    return {"an": d.get("an") is True, "schirm": schirm if type(schirm) is int and schirm >= 0 else None, "bedienen": d.get("bedienen") is True, "skala": d["skala"] if d.get("skala") in SKALA else 100, "guete": d["guete"] if d.get("guete") in GUETE else 0,
            "bild": {n: k for n, k in bild.items() if isinstance(k, str) and k} if isinstance(bild, dict) else {}}


def ansicht_setzen(**neu):
    _schreiben("ansicht.json", {**ansicht(), **neu})


def bild(profil):
    """Welche Kamera der Bildschirm in diesem Profil zeigt. "" = automatisch"""
    return ansicht()["bild"].get(str(profil), "")


def debug():
    """Debug-Modus: Das Protokoll wird ausfuehrlich"""
    return _lesen("debug.json").get("an") is True


def debug_setzen(an):
    _schreiben("debug.json", {"an": bool(an)})


def debug_anwenden():
    """Gilt ohne Neustart, die Dienste rufen das jede Sekunde auf"""
    stufe, wurzel = logging.DEBUG if debug() else logging.INFO, logging.getLogger()
    if wurzel.level != stufe:
        wurzel.setLevel(stufe)
        logging.info("Debug mode %s", "on" if stufe == logging.DEBUG else "off")


def laden(profil=None):
    """-> {"profil", "ip", "port", "midi", "schluessel"}, ohne Angabe vom gewaehlten Profil. Der Schluessel ist "", wenn er fehlt
    oder nicht lesbar ist. Das MIDI-Pult gilt fuer beide Profile."""
    d = _lesen("einstellungen.json")
    n = profil or _profil(d)
    z = _zugang(d, n)
    key = _auf(z.get("schluessel"), _konto(n))
    port = z.get("port")
    return {"profil": n, "ip": str(z.get("ip") or ""), "port": port if isinstance(port, int) else 8100, "midi": str(d.get("midi") or ""), "schluessel": key}


def titel():
    """Was unter Profil 1 und 2 steht: der Name des Pults im Tracker, vor der ersten Verbindung die IP-Adresse, "" = noch nicht eingerichtet"""
    d, namen, out = _lesen("einstellungen.json"), _lesen("namen.json"), []
    for n in PROFILE:
        z, name = _zugang(d, n), namen.get(str(n))
        ip = str(z.get("ip") or "")
        passt = isinstance(name, dict) and name.get("von") == _belegung_von({"profil": n, "ip": ip, "port": z.get("port")})
        out.append(ip and (passt and str(name.get("name") or "") or ip))
    return out


def name_merken(cfg, name):
    d, neu = _lesen("namen.json"), {"von": _belegung_von(cfg), "name": name}
    n = str(cfg.get("profil", 1))
    if d.get(n) != neu:
        _schreiben("namen.json", {**d, n: neu})


def speichern(ip, port, midi, schluessel, profil=None):
    """In das gewaehlte oder das angegebene Profil. Das andere bleibt, wie es ist."""
    ip, port = pruefen(ip, port)
    d = _lesen("einstellungen.json")
    n = profil or _profil(d)
    if _zugang(d, n).get("ip") != ip:                               # die PIN gehoert zu einem Tracker, woanders zaehlt sie als Fehlversuch
        _zugang(d, n).pop("pin", None)
    pin_alt = _zugang(d, n).get("pin")
    zugang = {"ip": ip, "port": port, "schluessel": _zu(schluessel, _konto(n)), **({"pin": pin_alt} if pin_alt else {})}
    d.update({"midi": midi, **zugang} if n == 1 else {"midi": midi, "profil2": zugang})
    _schreiben("einstellungen.json", d)
    try:
        os.remove(os.path.join(ordner(), "belegung.json"))          # kann zu einem anderen Schluessel gehoeren, wird gleich neu geholt
    except OSError:
        pass


def profil_waehlen(n):
    """Bleibt auch nach einem Neustart gewaehlt"""
    if n not in PROFILE:
        raise ValueError("profil")
    _schreiben("einstellungen.json", {**_lesen("einstellungen.json"), "profil": n})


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


def sprache():
    """Die Wahl im Programm: "de", "en" oder "" = automatisch"""
    s = _lesen("sprache.json").get("wahl")
    return s if s in ("de", "en") else ""


def sprache_setzen(**neu):
    """wahl: siehe oben. browser: Sprache des Handys, mit dem die Raspberry-Pi-Seite bedient wird; das Geraet selbst hat keine eingestellt"""
    if any(v not in ("", "de", "en") for v in neu.values()):
        raise ValueError("sprache")
    alt = _lesen("sprache.json")
    if {**alt, **neu} != alt:
        _schreiben("sprache.json", {**alt, **neu})


def deutsch_ohne_fenster():
    """Linux: erst die Wahl, dann die Sprache des Systems oder auf dem fertigen Raspberry-Pi-Image die des Handys"""
    system = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return (sprache() or str(_lesen("sprache.json").get("browser") or "") or system).lower().startswith("de")


def _belegung_von(cfg):
    return f"{cfg.get('profil', 1)} {cfg['ip']}:{cfg['port']}"


def belegung_laden(cfg):
    """Nur die Belegung, die zu diesem Profil und dieser Adresse gehoert, sonst ("", {})"""
    d = _lesen("belegung.json")
    keys = d.get("keys")
    return (str(d.get("rev") or ""), keys) if isinstance(keys, dict) and d.get("von") == _belegung_von(cfg) else ("", {})


def belegung_speichern(cfg, rev, keys):
    _schreiben("belegung.json", {"von": _belegung_von(cfg), "rev": rev, "keys": keys})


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
