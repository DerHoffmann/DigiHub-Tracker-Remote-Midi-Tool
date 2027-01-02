"""Raum-Ansicht: die Tablet-Seite des Trackers im Vollbild auf einem Bildschirm, angemeldet mit der PIN des Raum-Bedieners.

Der Tracker sperrt nach 3 falschen PINs die Anmeldung fuer alle. Deshalb wird eine abgelehnte PIN nie von selbst wiederholt,
erst wenn sie geaendert oder die Ansicht neu eingeschaltet wurde. Die PIN fuer Techniker wird nicht angenommen: Sonst stuende
am Bildschirm der volle Zugang offen."""

import email.utils
import http.client
import json
import logging
import os
import re
import subprocess
import threading
import time
import urllib.parse

from pult import konfig

WEB_PORT = 8099            # Vorgabe des Trackers fuer die Weboberflaeche; die API kann auf einem eigenen Port laufen
KENNT = b"<title>DigiHub Tracker</title>"
PRUEFEN_S, WARTEN_S, GESPERRT_S = 5.0, 5.0, 65.0
AUSFALL = 3                # so viele Pruefungen nacheinander duerfen fehlschlagen, vorher bleibt das Bild stehen
FEST = ("leer", "pin_fehlt", "pin_falsch", "pin_rolle")          # hier hilft nur eine neue Eingabe

# Die Uhr der Seite geht nach dem Tracker-PC, ein Raspberry Pi ohne Internet hat keine richtige. Sie laeuft unabhaengig von der Uhr des Geraets weiter:
# Holt sich der Pi nach dem Start die Zeit aus dem Internet, springt seine Uhr. Die Seite haelt danach Abfragen, die sie alle paar Sekunden macht
# (vMix, Bild), sonst fuer schon erledigt und zeigt bis zum Neustart den alten Stand.
UHR = """(soll => { const D = window.__dhDate || Date;
  if (!window.__dhDate) { window.__dhDate = D; window.__dhBasis = D.now() - performance.now(); const da = () => Math.round(window.__dhBasis + performance.now());
    window.Date = new Proxy(D, {construct: (t, a) => a.length ? new t(...a) : new t(da()), get: (t, k) => k === "now" ? da : t[k]}); }
  const ab = soll - Date.now(); if (Math.abs(ab) > 3000) { window.__dhBasis += ab; if (ab < 0) try { S.airT = 0; } catch (e) {} } })(%d);"""

# Laeuft in der Seite des Trackers. Nur ansehen: keine Maus, keine Tasten. Escape merkt sich den Wunsch zu schliessen.
WAECHTER = """(() => { const nur = %s, skala = %s;
  if (window.__dhSkala !== skala) { window.__dhSkala = skala; let z = document.getElementById("dh-skala"); if (!z) { z = document.createElement("style"); z.id = "dh-skala"; document.head.append(z); }
    z.textContent = skala === 1 ? "" : `html{zoom:${skala}} body.tablet #view{height:${100 / skala}dvh!important}`; }
  if (window.__dh !== nur) { window.__dh = nur;
  if (!window.__dhTasten) { window.__dhTasten = true; window.addEventListener("keydown", e => { if (e.key === "Escape") window.__dhEnde = true; if (window.__dh) { e.preventDefault(); e.stopImmediatePropagation(); } }, true); }
  let s = document.getElementById("dh-nur"); if (!s) { s = document.createElement("style"); s.id = "dh-nur"; document.head.append(s); }
  s.textContent = "#tb-x,#tb-full{display:none!important}" + (nur ? "*{pointer-events:none!important;cursor:none!important}" : ""); }
  return !!window.__dhEnde; })()"""

# Waehlt das Bild ueber die Knoepfe der Tablet-Seite, das schaltet nichts live. Wo man dort selbst umschalten darf, gilt die Wahl nur, bis jemand drueckt.
# Antwort: alle Kameras mit Bild als JSON, "" solange die Seite keine Knoepfe hat
BILDWAHL = """(() => { const will = %s, nur = %s, alle = [...document.querySelectorAll("#tr-cams button[data-cam]")]; if (!alle.length) return "";
  const ziel = alle.find(b => b.dataset.cam === will) || alle.find(b => !b.dataset.cam);
  if (ziel && !ziel.classList.contains("on") && (nur || window.__dhBild !== will)) ziel.click();
  window.__dhBild = will; return JSON.stringify(alle.map(b => b.dataset.cam).filter(Boolean)); })()"""

# Nur im Debug-Modus: was die Seite gerade zeigt
LAGE = """(() => { const t = s => (document.querySelector(s) || {}).textContent || "", b = document.querySelector("#tr-pic img") || {}; let a = {}; try { a = Object.values(S.air || {})[0] || {}; } catch (e) {}
  return JSON.stringify({message: t("#tr-msg"), shows: t("#tr-cap"), picture: [b.naturalWidth || 0, b.naturalHeight || 0], vmix: a.vmix, output: a.out, why: a.out_why, tags: t("#tb-air"), alerts: t("#tr-msgs"), window: [innerWidth, innerHeight], clock: new Date().toISOString()}); })()"""

DE = {"start": ("Verbinde …", ""), "leer": ("Noch nicht eingerichtet", "Bitte zuerst im Remote Midi Tool die Verbindung zum Tracker eintragen."),
      "schluessel": ("Schlüssel unbekannt", "Der Tracker kennt den Schlüssel dieses Pults nicht. Bitte im Tracker unter Remote MIDI die Zugangsdaten neu holen und im Remote Midi Tool eintragen."),
      "pult_gesperrt": ("Pult gesperrt", "Dieses Pult wurde im Tracker gesperrt. Nach dem Freigeben geht es innerhalb einer Minute von selbst weiter."),
      "pin_fehlt": ("PIN fehlt", "Bitte im Remote Midi Tool die PIN für den Raum-Bediener eintragen. Sie wird im Tracker beim Raum festgelegt."),
      "pin_falsch": ("PIN stimmt nicht", "Der Tracker lehnt die PIN ab. Bitte im Remote Midi Tool neu eintragen."),
      "pin_rolle": ("Falsche PIN-Art", "Bitte die PIN für den Raum-Bediener nehmen, nicht die für Techniker oder alle Räume."),
      "gesperrt": ("Anmeldung gesperrt", "Im Tracker wurde zu oft eine falsche PIN eingegeben. Es geht gleich von selbst weiter."),
      "getrennt": ("Keine Verbindung zum Tracker", "Verbindet sich von selbst neu."),
      "web_aus": ("Weboberfläche nicht gefunden", "Bitte im Tracker die Weboberfläche einschalten. Es geht dann von selbst weiter.")}
EN = {"start": ("Connecting …", ""), "leer": ("Not set up yet", "Please enter the connection to the tracker in the Remote Midi Tool first."),
      "schluessel": ("Unknown key", "The tracker does not know the key of this desk. Please get the access data again in the tracker under Remote MIDI and enter it in the Remote Midi Tool."),
      "pult_gesperrt": ("Desk blocked", "This desk was blocked in the tracker. After it is allowed again, it continues by itself within a minute."),
      "pin_fehlt": ("PIN missing", "Please enter the PIN of the room operator in the Remote Midi Tool. It is set for the room in the tracker."),
      "pin_falsch": ("Wrong PIN", "The tracker rejects the PIN. Please enter it again in the Remote Midi Tool."),
      "pin_rolle": ("Wrong kind of PIN", "Please use the PIN of the room operator, not the one for technicians or all rooms."),
      "gesperrt": ("Sign-in locked", "A wrong PIN was entered too often in the tracker. It continues by itself shortly."),
      "getrennt": ("No connection to the tracker", "Reconnects by itself."),
      "web_aus": ("Web interface not found", "Please turn on the web interface in the tracker. It then continues by itself.")}


def abgelehnt(stand):
    """Stand vom Pult -> Hinweis fuer den Bildschirm, wenn der Tracker das Pult ablehnt, sonst "" """
    if stand.get("zustand") != "abgelehnt":
        return ""
    return "pult_gesperrt" if "gesperrt" in str(stand.get("meldung")).lower() else "schluessel"


def hinweis(zustand, deutsch=True, adresse=None):
    """Eigene Seite, solange es nichts zu zeigen gibt"""
    titel, text = (DE if deutsch else EN)[zustand]
    if adresse:
        fuss = f"{'Einrichten' if deutsch else 'Setup'}: {adresse}"
    else:
        fuss = "Esc schließt die Ansicht" if deutsch else "Esc closes the view"
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>*{{box-sizing:border-box;cursor:none}}
body{{margin:0;height:100vh;padding:6vw;background:#0E1218;color:#E6EAF0;font-family:"Segoe UI",system-ui,sans-serif;display:flex;flex-direction:column;justify-content:center}}
h1{{font-size:6vw;line-height:1.1;margin:0 0 2vw}} p{{font-size:2.6vw;line-height:1.35;margin:0;color:#9AA6B5;max-width:32em}} small{{position:fixed;left:6vw;bottom:4vw;font-size:1.8vw;color:#9AA6B5}}</style></head>
<body><h1>{titel}</h1><p>{text}</p><small>{fuss}</small><script>addEventListener("keydown", e => {{ if (e.key === "Escape") window.__dhEnde = true; }})</script></body></html>"""


def frage(ip, port, weg, daten=None, token="", timeout=6, uhr=None):
    """-> (Status, Antwort als Bytes). OSError ohne Verbindung. uhr: Liste, bekommt die Uhrzeit des Trackers"""
    c = http.client.HTTPConnection(ip, port, timeout=timeout)
    try:
        kopf = {"Content-Type": "application/json", **({"X-DH-Token": token} if token else {})}
        c.request("GET" if daten is None else "POST", weg, None if daten is None else json.dumps(daten).encode("utf-8"), kopf)
        r = c.getresponse()
        if uhr is not None and r.getheader("Date"):
            uhr.append(r.getheader("Date"))
        return r.status, r.read(8_000_000)
    except http.client.HTTPException as exc:
        raise OSError(str(exc)) from None
    finally:
        c.close()


def web_port(ip, port):
    """Port der Weboberflaeche. None, wenn der Tracker antwortet, aber keine Seite hat. OSError ohne Tracker."""
    antwort, fehler = False, None
    for p in dict.fromkeys((port, WEB_PORT, port - 1)):
        if not 1 <= p <= 65535:
            continue
        try:
            status, seite = frage(ip, p, "/", timeout=3)
        except OSError as exc:
            fehler = exc
            continue
        antwort = True
        if status == 200 and KENNT in seite[:20000]:          # die PIN geht nur an einen Tracker
            return p
    if not antwort:
        raise fehler or OSError("no answer")
    return None


def anmelden(ip, port, pin, uhr=None):
    """-> (Zustand, Sitzung, Raum)"""
    status, roh = frage(ip, port, "/api/login", {"pin": pin}, uhr=uhr)
    try:
        d = json.loads(roh)
        d = d if isinstance(d, dict) else {}
    except ValueError:
        d = {}
    if status == 429:
        return "gesperrt", "", ""
    if status == 403:
        return "pin_falsch", "", ""
    if status != 200 or not d.get("session"):
        raise OSError(f"HTTP {status}")
    sitzung, raum = str(d["session"]), str(d.get("room_lock") or "")
    if d.get("role") != "room" or not raum:
        try:
            frage(ip, port, "/api/logout", {}, sitzung)
        except OSError:
            pass
        return "pin_rolle", "", ""
    return "laeuft", sitzung, raum


def adresse(ip, port, sitzung, raum):
    return f"http://{ip}:{port}/?" + urllib.parse.urlencode({"desk": sitzung, "room": raum}) + "#tablet"


class Ansicht:
    """Haelt die Ansicht am Laufen. laden() -> {"profil", "ip", "port", "pin", "bedienen", "deutsch"}, dazu "abgelehnt": Hinweis von abgelehnt()
    und "bild": Kamera fuer den Bildschirm, "" = automatisch; ohne "bild" bleibt die Wahl der Seite. "skala": Groesse in Prozent
    fenster braucht seite(url), html(text) und js(code) -> Antwort. js darf OSError oder RuntimeError werfen. Wenn es das kann:
    vorab(code) laeuft vor jeder Seite, skala(faktor) vergroessert wie der Zoom im Browser, guete(hoehe) stellt die Groesse des Live-Bildes ein (0 = automatisch), werte(an) zeigt im Debug-Modus die Messwerte (linux/box/werte.py)."""

    def __init__(self, fenster, laden, zu=None, einrichten=None, melden=lambda zustand, raum, bilder: None):
        """zu: bei Escape, None = laesst sich dort nicht schliessen. einrichten() -> Adressen der Seite zum Einrichten (Raspberry Pi)"""
        self.fenster, self.laden, self.zu, self.einrichten, self.melden = fenster, laden, zu, einrichten, melden
        self.zustand, self.raum, self.bilder = "start", "", []
        self.ende = threading.Event()
        self._gezeigt = self._zugang = self._sitzung = None
        self._naechste = self._pruefen = 0.0
        self._ausfall, self._uhr = 0, None                    # Uhr des Trackers minus time.monotonic() in ms, None = noch unbekannt
        self._skala, self._werte, self._guete = None, False, 0

    def laufen(self, takt=1.0):
        while not self.ende.is_set():
            try:
                if self.schritt():
                    break
            except Exception:                                 # die Ansicht darf das Pult nie stoeren
                logging.exception("Room view")
            self.ende.wait(takt)
        self.abmelden()

    def _setzen(self, zustand, deutsch):
        if zustand != self.zustand:
            logging.info("Room view: %s", zustand)
        self.zustand = zustand
        self._zeigen(zustand, deutsch)

    def _zeigen(self, zustand, deutsch):
        wo = self.einrichten() if self.einrichten else None
        if self._gezeigt != (zustand, deutsch, wo):           # auch wenn sich nur die IP-Adresse aendert
            self.fenster.html(hinweis(zustand, deutsch, wo))
            self._gezeigt = (zustand, deutsch, wo)
            self.melden(zustand, "", [])

    def schritt(self, jetzt=None):
        """Einmal je Sekunde. -> True, wenn jemand die Ansicht mit Escape geschlossen hat"""
        jetzt = time.monotonic() if jetzt is None else jetzt
        c = self.laden()
        zugang = (c["ip"], c["port"], c["pin"])
        if zugang != self._zugang:                            # neu eingetragen oder anderes Profil: sofort weg vom alten Raum
            self.abmelden()
            self._zugang, self._naechste, self._ausfall = zugang, 0.0, 0
            self._setzen("start", c["deutsch"])
        skala = c.get("skala", 100) / 100
        if skala != self._skala and hasattr(self.fenster, "skala"):
            self.fenster.skala(skala)
        self._skala = skala
        if c.get("guete", 0) != self._guete and hasattr(self.fenster, "guete"):
            self._guete = c["guete"]
            self.fenster.guete(self._guete)
        if hasattr(self.fenster, "werte"):
            debug = logging.getLogger().isEnabledFor(logging.DEBUG)
            if debug != self._werte:
                self.fenster.werte(debug)
                self._werte = debug
        abgelehnt = c.get("abgelehnt")
        if abgelehnt and self._sitzung:                       # der Tracker will dieses Pult nicht: auch den Raum nicht mehr zeigen
            self.abmelden()
            self.zustand, self._naechste = "start", 0.0
        if self._gezeigt:
            try:
                if self.fenster.js(self._uhr_js() + WAECHTER % ("false" if c["bedienen"] else "true", 1 if hasattr(self.fenster, "skala") else skala) if self._sitzung else "!!window.__dhEnde") and self.zu:
                    self.zu()
                    return True
            except (OSError, RuntimeError):                   # Seite laedt gerade
                pass
            if self._sitzung and "bild" in c:
                self._bild_waehlen(c["bild"], not c["bedienen"])
            if self._sitzung and jetzt >= self._pruefen and logging.getLogger().isEnabledFor(logging.DEBUG):
                try:
                    logging.debug("Room view shows: %s", self.fenster.js(LAGE))
                except (OSError, RuntimeError) as exc:
                    logging.debug("Room view page: %s", exc)
        if abgelehnt:                                         # self.zustand bleibt, sonst ginge danach eine falsche PIN noch einmal hinaus
            self._zeigen(abgelehnt, c["deutsch"])
        elif self._sitzung:
            if jetzt >= self._pruefen:
                self._pruefen = jetzt + PRUEFEN_S
                self._noch_da(c["deutsch"])
        elif jetzt >= self._naechste and not (self.zustand in FEST and self._naechste):
            self._versuch(c, jetzt)
        elif self.zustand != "laeuft":
            self._setzen(self.zustand, c["deutsch"])          # Sprache kann gewechselt haben
        return False

    def _bild_waehlen(self, bild, nur):
        try:
            bilder = json.loads(self.fenster.js(BILDWAHL % (json.dumps(bild), "true" if nur else "false")))
        except (OSError, RuntimeError, TypeError, ValueError):    # Seite laedt gerade oder hat keine Auswahl
            return
        if isinstance(bilder, list) and bilder != self.bilder:
            self.bilder = bilder
            self.melden("laeuft", self.raum, bilder)

    def _versuch(self, c, jetzt):
        ip, port, pin = c["ip"], c["port"], c["pin"]
        if not ip or not pin:
            self._naechste = jetzt + WARTEN_S
            return self._setzen("pin_fehlt" if ip else "leer", c["deutsch"])
        uhr = []
        try:
            web = web_port(ip, port)
            zustand, sitzung, raum = anmelden(ip, web, pin, uhr) if web else ("web_aus", "", "")
        except OSError as exc:
            logging.debug("Room view: %s", exc)
            zustand, sitzung, raum = "getrennt", "", ""
        self._naechste = jetzt + (GESPERRT_S if zustand == "gesperrt" else WARTEN_S)
        if zustand != "laeuft":
            return self._setzen(zustand, c["deutsch"])
        logging.info("Room view: signed in to room %s", raum)
        self._sitzung, self.raum, self.zustand, self.bilder = (ip, web, sitzung), raum, "laeuft", []
        self._pruefen, self._ausfall, self._gezeigt = jetzt, 0, ("laeuft", raum)
        self._uhr_stellen(uhr)
        if hasattr(self.fenster, "vorab"):                    # die Uhr muss stimmen, bevor die Seite sich Zeiten merkt
            self.fenster.vorab(self._uhr_js())
        self.fenster.seite(adresse(ip, web, sitzung, raum))
        self.melden("laeuft", raum, [])

    def _noch_da(self, deutsch):
        """Die Sitzung endet nach 8 Stunden und bei jedem Neustart des Trackers: dann neu anmelden, die PIN hat ja schon gestimmt"""
        (ip, port, sitzung), uhr = self._sitzung, []
        try:
            status = frage(ip, port, "/api/rooms", token=sitzung, timeout=4, uhr=uhr)[0]
        except OSError:
            self._ausfall += 1
            if self._ausfall >= AUSFALL:
                self._sitzung, self.raum, self._naechste = None, "", 0.0
                self._setzen("getrennt", deutsch)
            return
        self._ausfall = 0
        self._uhr_stellen(uhr)
        if status == 401:
            self._sitzung, self._naechste = None, 0.0

    def _uhr_stellen(self, uhr):
        try:
            neu = round((email.utils.parsedate_to_datetime(uhr[0]).timestamp() + 0.5 - time.monotonic()) * 1000)          # nur auf die Sekunde genau
        except (IndexError, TypeError, ValueError):
            return
        if self._uhr is None or abs(neu - self._uhr) > 2000:
            self._uhr = neu

    def _uhr_js(self):
        return "" if self._uhr is None else UHR % (self._uhr + time.monotonic() * 1000)

    def abmelden(self):
        merk, self._sitzung, self.raum = self._sitzung, None, ""
        if merk:
            try:
                frage(merk[0], merk[1], "/api/logout", {}, merk[2], timeout=2)
            except OSError:
                pass


# ---------------------------------------------------------------- Raspberry Pi: am HDMI-Anschluss
BILD = "/usr/local/lib/digihub-box/bild.py"
STAND = os.environ.get("DIGIHUB_SCHIRM_STAND", "/run/digihub-schirm/stand.json")          # fuer die Seite zum Einrichten


class Leitung:
    """Der Browser ist ein eigenes Programm (linux/box/bild.py), weil WebKit nicht ins fertige Programm passt"""

    def __init__(self, befehl):
        from pult import einrichten
        self._p = subprocess.Popen(befehl, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", env=einrichten.umgebung())

    def _senden(self, tu, wert):
        try:
            self._p.stdin.write(json.dumps({"tu": tu, "wert": wert}) + "\n")
            self._p.stdin.flush()
        except (OSError, ValueError):
            raise SystemExit("The browser has stopped") from None                 # systemd startet beides neu

    def seite(self, url):
        self._senden("seite", url)

    def html(self, text):
        self._senden("html", text)

    def vorab(self, code):
        self._senden("vorab", code)

    def skala(self, faktor):
        self._senden("skala", faktor)

    def guete(self, hoehe):
        self._senden("guete", hoehe)

    def werte(self, an):
        self._senden("werte", an)

    def js(self, code):
        self._senden("js", code)
        zeile = self._p.stdout.readline()
        if not zeile:
            raise SystemExit("The browser has stopped")
        d = json.loads(zeile)
        if "fehler" in d:
            raise RuntimeError(d["fehler"])
        return d["wert"]


class Adressen:
    """Adresse der Seite (name() liefert sie mit Port) und IPv4-Adressen des Pi (Kabel, WLAN, Hotspot) fuer die Hinweisseite. Alle paar Sekunden neu, das Netz kommt oft erst spaeter"""

    def __init__(self, name, lauf):
        self.name, self.lauf, self.text, self._naechste = name, lauf, "", 0.0

    def __call__(self):
        jetzt = time.monotonic()
        if jetzt >= self._naechste:
            self._naechste = jetzt + PRUEFEN_S
            code, text = self.lauf("ip", "-4", "-o", "addr", "show", "scope", "global", zeit=5)
            ips = re.findall(r"\binet ([\d.]+)", text) if code == 0 else []
            self.text = " · ".join((self.name(), *(["IPv4: " + ", ".join(dict.fromkeys(ips))] if ips else [])))
        return self.text


def am_hdmi(befehl=("/usr/bin/python3", BILD)):
    import signal
    from pult import web
    from pult.box import RECHNER, ausfuehren, pult_stand

    def laden():
        """Jedes Mal neu lesen: Profil, PIN und Wahl aendert die Seite zum Einrichten"""
        c, wahl = konfig.laden(), konfig.ansicht()
        konfig.debug_anwenden()
        if konfig.deutsch_ohne_fenster() != deutsch:          # der Browser nimmt die Sprache nur beim Start an, systemd startet neu
            a.ende.set()
        return {**c, "pin": konfig.pin(c["profil"]), "bedienen": wahl["bedienen"], "skala": wahl["skala"], "guete": wahl["guete"], "bild": konfig.bild(c["profil"]), "deutsch": deutsch, "abgelehnt": abgelehnt(pult_stand())}

    def melden(zustand, raum, bilder):
        with open(STAND + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"zustand": zustand, "raum": raum, "bilder": bilder}, f)
        os.replace(STAND + ".tmp", STAND)

    deutsch = konfig.deutsch_ohne_fenster()
    a = Ansicht(Leitung((*befehl, "de" if deutsch else "en")), laden, einrichten=Adressen(lambda: web.adresse(RECHNER, web.ports_jetzt().get("http", 80)), ausfuehren), melden=melden)
    signal.signal(signal.SIGTERM, lambda *_: a.ende.set())
    a.laufen()
