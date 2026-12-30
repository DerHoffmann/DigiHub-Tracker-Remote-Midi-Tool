"""Web-Port der Einrichtungsseite (Raspberry-Pi-Image), dazu Adresse und QR-Code fuer Terminal und Monitor.

Die Ports stehen in /etc/digihub-midi.conf. Ist einer belegt, nimmt die Seite den naechsten freien, denn ohne sie kaeme man nicht mehr an das Geraet."""

import errno
import json
import logging
import os
import re
import socket
import time

CONF = os.environ.get("DIGIHUB_WEB_CONF", "/etc/digihub-midi.conf")
LAUF = os.environ.get("DIGIHUB_WEB_LAUF", "/run/digihub-web")          # was gerade gilt: ports.json, motd, issue
HOTSPOT_IP = "10.42.0.1"
VORGABE = {"http": 80, "https": 443}
ERSATZ = {"http": range(8080, 8090), "https": range(8443, 8453)}
NAMEN = {"http": "WEB_PORT", "https": "HTTPS_PORT"}
KOPF = """# DigiHub-Tracker-Remote-Midi-Tool: ports of the setup page. After a change: sudo systemctl restart digihub-box
# If a port is used by another program, the page takes the next free one (from 8080 and 8443).
"""


# ---------------------------------------------------------------- Ports
def gewuenscht():
    """{"http": 80, "https": 443}. Unbrauchbares in der Datei zaehlt nicht"""
    p = dict(VORGABE)
    try:
        with open(CONF, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return p
    for art, name in NAMEN.items():
        m = re.findall(rf"^\s*{name}\s*=\s*[\"']?(\d+)[\"']?\s*(?:#.*)?$", text, re.M)
        if m and 1 <= int(m[-1]) <= 65535:
            p[art] = int(m[-1])
    return p if p["http"] != p["https"] else dict(VORGABE)


def speichern(ports):
    with open(CONF + ".tmp", "w", encoding="utf-8") as f:
        f.write(KOPF + "".join(f"{NAMEN[a]}={ports[a]}\n" for a in NAMEN))
        f.flush()
        os.fsync(f.fileno())
    os.chmod(CONF + ".tmp", 0o644)
    os.replace(CONF + ".tmp", CONF)


def frei(port):
    with socket.socket() as s:
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)          # wie der Server: gerade beendete Verbindungen stoeren nicht
        try:
            s.bind(("0.0.0.0", port))
            s.listen(1)
            return True
        except OSError:
            return False


def vorschlag(art, ausser=()):
    """Der naechste freie Port, oder None"""
    return next((p for p in ERSATZ[art] if p not in ausser and frei(p)), None)


def wer(port, lauf):
    """Name des Programms, das den Port benutzt, sonst "" """
    code, text = lauf("ss", "-Hltnp", f"sport = :{port}")
    m = re.search(r'users:\(\("([^"]+)"', text) if code == 0 else None
    return m[1] if m else ""


def oeffnen(art, bauen, geduld=5):
    """bauen(port) -> Server. -> (Server, Port). Ist der Port kurz nach einem Neustart noch belegt, erst etwas warten"""
    wunsch = gewuenscht()
    for n in range(geduld + 1):
        try:
            return bauen(wunsch[art]), wunsch[art]
        except OSError as exc:
            if exc.errno not in (errno.EADDRINUSE, errno.EACCES):
                raise
        if n < geduld:
            time.sleep(1)
    for port in ERSATZ[art]:
        if port in wunsch.values():
            continue
        try:
            s = bauen(port)
        except OSError:
            continue
        logging.warning("Port %d is used by another program, the web interface takes %d. Change it with: sudo digihub-midi --web-port", wunsch[art], port)
        return s, port
    raise OSError(errno.EADDRINUSE, f"Port {wunsch[art]} and the spare ports are in use")


def adresse(rechner, port, art="http"):
    return f"{art}://{rechner}" + ("" if port == VORGABE[art] else f":{port}")


def lesen(name):
    try:
        with open(os.path.join(LAUF, name), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def ports_jetzt():
    """Wo die Seite wirklich laeuft, {} wenn sie nicht laeuft"""
    try:
        d = json.loads(lesen("ports.json"))
        return {a: int(d[a]) for a in VORGABE if d.get(a)}
    except (ValueError, TypeError, AttributeError):
        return {}


def ablegen(name, text):
    """Nur wenn sich etwas geaendert hat. Darf jeder lesen: die Anmeldung am Bildschirm und die Raum-Ansicht brauchen es. -> geaendert"""
    if lesen(name) == text:
        return False
    os.makedirs(LAUF, mode=0o755, exist_ok=True)
    ziel = os.path.join(LAUF, name)
    with open(ziel + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.chmod(ziel + ".tmp", 0o644)
    os.replace(ziel + ".tmp", ziel)
    return True


# ---------------------------------------------------------------- Text fuer Terminal und Monitor
DE = {"titel": "DigiHub Midi", "wlan": "Einrichten mit dem Handy: Code scannen und mit dem WLAN verbinden.", "wlan2": "WLAN: {}   Passwort: {}", "von_selbst": "Die Seite öffnet sich dann von selbst, sonst: {}",
      "eigenes": "Zuerst mit dem WLAN {} verbinden (dein eigenes Passwort), dann Code scannen.", "seite": "Einrichten mit dem Handy: Code scannen. Das Handy muss im selben Netz sein.",
      "oder": "Oder im Browser öffnen: {}", "kein_netz": "Noch kein Netz. Bitte LAN-Kabel einstecken oder kurz warten, dann öffnet sich der Hotspot.",
      "belegt": "Port {} ist von einem anderen Programm belegt, die Seite läuft auf {}. Ändern: sudo digihub-midi --web-port", "menue": "Einstellungen im Terminal: sudo digihub-midi"}
EN = {"titel": "DigiHub Midi", "wlan": "Set up with your phone: scan the code and join the Wi-Fi.", "wlan2": "Wi-Fi: {}   Password: {}", "von_selbst": "The page then opens by itself, otherwise: {}",
      "eigenes": "First join the Wi-Fi {} (your own password), then scan the code.", "seite": "Set up with your phone: scan the code. The phone must be in the same network.",
      "oder": "Or open in a browser: {}", "kein_netz": "No network yet. Please plug in a LAN cable or wait a moment for the hotspot.",
      "belegt": "Port {} is used by another program, the page runs on {}. To change it: sudo digihub-midi --web-port", "menue": "Settings in the terminal: sudo digihub-midi"}


def begruessung(netz, ports, deutsch=True, startpasswort=""):
    """-> (Inhalt des QR-Codes oder "", Textzeilen). Das eigene Passwort steht nie darin, nur das bekannte Startpasswort"""
    t, http = DE if deutsch else EN, ports["http"]
    ips = [ip for ip in (netz.get("lan"), netz.get("wlan")) if ip]
    if ips:
        qr = adresse(ips[0], http)
        z = [t["seite"], t["oder"].format("  ".join([adresse(ip, http) for ip in ips] + [adresse("digihub-midi.local", http)]))]
        if netz.get("hotspot"):
            z.append(t["wlan2"].format(netz["hotspot"], startpasswort) if startpasswort else f"WLAN: {netz['hotspot']}" if deutsch else f"Wi-Fi: {netz['hotspot']}")
    elif netz.get("hotspot") and startpasswort:
        qr = f"WIFI:T:WPA;S:{netz['hotspot']};P:{startpasswort};;"
        z = [t["wlan"], t["wlan2"].format(netz["hotspot"], startpasswort), t["von_selbst"].format(adresse(HOTSPOT_IP, http))]
    elif netz.get("hotspot"):
        qr = adresse(HOTSPOT_IP, http)
        z = [t["eigenes"].format(netz["hotspot"]), t["oder"].format(qr)]
    else:
        qr, z = "", [t["kein_netz"]]
    wunsch = gewuenscht()
    z += [t["belegt"].format(wunsch[a], ports[a]) for a in VORGABE if ports.get(a) and ports[a] != wunsch[a]]
    return qr, [t["titel"], *z, t["menue"]]


def bild(qr, zeilen, monitor=False):
    """Fertiger Text mit QR-Code. monitor: nur Leerzeichen in Farbe, weil die Schrift dort keine Bloecke haben muss, und keine Umlaute"""
    text = "\n".join(zeilen)
    if monitor:
        text = text.translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})).replace("\\", "\\\\")
    return "\n" + (qr_zeichnen(qr_code(qr), monitor) + "\n" if qr else "") + text + "\n\n"


# ---------------------------------------------------------------- QR-Code: Bytes, Fehlerkorrektur L, Version 1 bis 5 (106 Zeichen)
_DATEN, _KORREKTUR = (19, 34, 55, 80, 108), (7, 10, 15, 20, 26)


def _korrektur(daten, n):
    """Reed-Solomon im GF(256) mit 0x11D"""
    def mal(a, b):
        r = 0
        while b:
            if b & 1:
                r ^= a
            a = a << 1 ^ (0x11D if a & 128 else 0)
            b >>= 1
        return r
    g, w = [1], 1
    for _ in range(n):
        g = [x ^ mal(y, w) for x, y in zip(g + [0], [0] + g)]
        w = mal(w, 2)
    rest = list(daten) + [0] * n
    for i in range(len(daten)):
        f = rest[i]
        for j, x in enumerate(g):
            rest[i + j] ^= mal(x, f)
    return rest[-n:]


def qr_code(text):
    """-> Zeilen aus True (dunkel) und False"""
    roh = text.encode("utf-8")
    v = next((i for i, n in enumerate(_DATEN) if len(roh) + 2 <= n), None)
    if v is None:
        raise ValueError("zu lang")
    platz, n = _DATEN[v], 21 + 4 * v
    bits = "0100" + f"{len(roh):08b}" + "".join(f"{b:08b}" for b in roh) + "0000"
    daten = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    daten += [(0xEC, 0x11)[i % 2] for i in range(platz - len(daten))]
    strom = "".join(f"{b:08b}" for b in daten + _korrektur(daten, _KORREKTUR[v])) + "0" * 7
    m = [[None] * n for _ in range(n)]
    for y0, x0 in ((0, 0), (0, n - 7), (n - 7, 0)):          # die drei Ecken mit Rand
        for y in range(-1, 8):
            for x in range(-1, 8):
                if 0 <= y0 + y < n and 0 <= x0 + x < n:
                    m[y0 + y][x0 + x] = max(abs(y - 3), abs(x - 3)) in (0, 1, 3)
    if v:                                                      # das kleine Quadrat unten rechts
        for y in range(-2, 3):
            for x in range(-2, 3):
                m[n - 7 + y][n - 7 + x] = max(abs(y), abs(x)) != 1
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = i % 2 == 0
    form = [(8, i) for i in (0, 1, 2, 3, 4, 5, 7, 8)] + [(i, 8) for i in (7, 5, 4, 3, 2, 1, 0)]
    form2 = [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]
    for y, x in form + form2:
        m[y][x] = False
    m[n - 8][8] = True
    felder, x, hoch = [], n - 1, True
    while x > 0:
        if x == 6:
            x -= 1
        for y in range(n - 1, -1, -1) if hoch else range(n):
            felder += [(y, s) for s in (x, x - 1) if m[y][s] is None]
        x, hoch = x - 2, not hoch
    bestes = None
    for maske, regel in enumerate((lambda y, x: (y + x) % 2, lambda y, x: y % 2, lambda y, x: x % 3, lambda y, x: (y + x) % 3, lambda y, x: (y // 2 + x // 3) % 2,
                                   lambda y, x: y * x % 2 + y * x % 3, lambda y, x: (y * x % 2 + y * x % 3) % 2, lambda y, x: ((y + x) % 2 + y * x % 3) % 2)):
        k = [z[:] for z in m]
        for (y, x), b in zip(felder, strom):
            k[y][x] = (b == "1") != (regel(y, x) == 0)
        d = rest = 0b01000 | maske                             # 01 = Korrektur L
        for _ in range(10):
            rest = rest << 1 ^ (0x537 if rest & 512 else 0)
        f = (d << 10 | rest) ^ 0x5412
        for orte in (form, form2):
            for i, (y, x) in enumerate(orte):
                k[y][x] = bool(f >> 14 - i & 1)
        s = _strafe(k)
        if bestes is None or s < bestes[0]:
            bestes = s, k
    return bestes[1]


def _strafe(m):
    n, s = len(m), 0
    for z in [*m, *zip(*m)]:
        t = "".join("1" if x else "0" for x in z)
        s += sum(len(a[0]) - 2 for a in re.finditer(r"0{5,}|1{5,}", t))
        s += 40 * sum(t.startswith(p, i) for i in range(n - 10) for p in ("10111010000", "00001011101"))
    s += 3 * sum(m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1] for y in range(n - 1) for x in range(n - 1))
    return s + 10 * int(abs(sum(map(sum, m)) * 20 / n / n - 10))


def qr_zeichnen(m, leerzeichen=False, rand=2):
    """Schwarz auf Weiss mit festen Farben, sonst waere der Code im dunklen Terminal verkehrt herum"""
    breit = len(m) + 2 * rand
    leer = [[False] * breit]
    z = leer * rand + [[False] * rand + list(r) + [False] * rand for r in m] + leer * rand
    if leerzeichen:
        return "\n".join("".join(("\033[40m" if an else "\033[107m") + "  " for an in r) + "\033[0m" for r in z)
    z += leer * (len(z) % 2)
    zeichen = {(False, False): " ", (True, False): "▀", (False, True): "▄", (True, True): "█"}
    return "\n".join("\033[30;107m" + "".join(zeichen[a, b] for a, b in zip(z[i], z[i + 1])) + "\033[0m" for i in range(0, len(z), 2))
