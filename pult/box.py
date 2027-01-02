"""Raspberry-Pi-Image: Hotspot, WLAN und Weboberflaeche zum Einrichten ohne Terminal.   digihub-pult --box

Laeuft als root neben dem eigentlichen Dienst (digihub-pult) und spricht mit dem NetworkManager ueber nmcli. Der Hotspot geht an,
wenn noch nichts eingerichtet ist, wenn es kein Netz gibt oder wenn der Pi dreimal kurz hintereinander neu gestartet wurde.
Im dritten Fall (Rettung) gilt am Hotspot wieder das Startpasswort, und es laesst sich ein neues Passwort setzen."""

import glob
import gzip
import hmac
import http.server
import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import zlib

from pult import PULT_VERSION, ansicht, anzeige, bericht, einrichten, konfig, update, web

ORDNER = os.environ.get("DIGIHUB_BOX_ORDNER", "/var/lib/digihub-box")
STARTS = os.path.join(ORDNER, "starts")                    # zaehlt linux/box/starts.sh ganz frueh beim Hochfahren
STARTS_JETZT = os.environ.get("DIGIHUB_BOX_STARTS", "/run/digihub-starts")
STAND = os.environ.get("DIGIHUB_BOX_STAND", "/run/digihub-pult/stand.json")
UPDATE_LOG = "/run/digihub-update.log"
SSH_AB_WERK = "/usr/local/lib/digihub-box/ssh"             # nur im fertigen Image: SSH geht an, sobald es ein eigenes Passwort gibt
SSH_REGELN = "/etc/ssh/sshd_config.d/10-digihub.conf"
BENUTZER = "digihub"
SCHIRM, SCHIRM_EINBAU = "digihub-schirm", "digihub-schirm-einbau"
STARTPASSWORT = "digihub-setup"
HOTSPOT_IP, HOTSPOT_NETZ = web.HOTSPOT_IP, ipaddress.ip_network("10.42.0.0/24")
HOTSPOT, WLAN, WLAN_NEU = "digihub-hotspot", "digihub-wlan", "digihub-wlan-neu"
RECHNER = "digihub-midi.local"
GRUSS_S = 5.0              # so oft wird der Text fuer Terminal und Monitor geprueft

RETTUNG_AB = 3             # so viele kurze Starts hintereinander
LANG_GENUG_S = 60.0        # danach zaehlt ein Start nicht mehr als kurz
OHNE_NETZ_S = 60.0         # so lange ohne Netz, dann kommt der Hotspot
NEUER_VERSUCH_S = 300.0    # so oft versucht der Hotspot ohne Teilnehmer wieder das eingerichtete WLAN
TAKT_S = 5.0
SITZUNG_S = 12 * 3600
MAX_BODY = 65536
MAX_FIRMWARE, MAX_ENTPACKT = 100_000_000, 400_000_000
PROGRAMM = "DigiHub-Tracker-Remote-Midi-Tool"
START = secrets.token_hex(4)                               # daran sieht die Seite, dass das Programm neu gestartet ist
ZERTIFIKAT_TAGE = 820      # laenger lehnen Apple-Geraete ohne Ausweg ab
LAENDER = ("DE", "AT", "CH", "BE", "CZ", "DK", "ES", "FR", "GB", "IT", "LU", "NL", "PL", "SE", "US")


def zerlegen(zeile):
    """Zeile von nmcli -t: Felder mit : getrennt, im Text steht \\: und \\\\"""
    return [re.sub(r"\\(.)", r"\1", f) for f in re.findall(r"(?:^|:)((?:\\.|[^:\\])*)", zeile)]


def ausfuehren(*a, zeit=30):
    """-> (Rueckgabe, Ausgabe)"""
    try:
        r = subprocess.run(a, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=zeit,
                           env={**einrichten.umgebung(), "LC_ALL": "C.UTF-8"})
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def eingerichtet():
    c = konfig.laden()
    return bool(c["ip"] and c["schluessel"])


def passwort_pruefen(neu):
    if not 8 <= len(neu) <= 63 or not all(32 <= ord(c) < 127 for c in neu):          # gilt auch fuer den Hotspot (WPA2)
        raise Fehler("passwort_form")
    if neu == STARTPASSWORT:
        raise Fehler("passwort_start")


def passwort_im_terminal(fragen, lauf=ausfuehren):
    """sudo digihub-midi --reset-password: neues Passwort fuer Seite und Hotspot. Es wird gleich gesetzt statt nur geloescht,
    sonst koennte bis dahin jeder im Netz eines waehlen. -> Fehlertext oder """""
    neu = fragen("New password for the setup page and the hotspot (8 to 63 characters, not shown while typing): ")
    try:
        passwort_pruefen(neu)
    except Fehler as exc:
        return "Please choose a password other than the start password." if str(exc) == "passwort_start" else "Please use 8 to 63 plain characters, no umlauts."
    if fragen("Repeat: ") != neu:
        return "The passwords are different."
    # erst anhalten: die laufende Weboberflaeche hat das alte Passwort noch im Speicher und koennte es zurueckschreiben
    lauf("systemctl", "stop", "digihub-box")
    try:
        Ablage().setzen(passwort=neu, ssh_neu=True)        # die Weboberflaeche gibt es beim Start auch SSH
        lauf("nmcli", "con", "down", HOTSPOT)              # laeuft er gerade, dann noch mit dem alten Passwort
        if os.path.exists(STARTS_JETZT):
            os.remove(STARTS_JETZT)                        # sonst gaelte nach drei kurzen Starts weiter das Startpasswort
    except OSError as exc:
        return f"The password could not be saved ({exc})."
    finally:
        code = lauf("systemctl", "start", "digihub-box")[0]
    return "The password is saved, but the setup page did not start. Please restart the Raspberry Pi." if code else ""


# ---------------------------------------------------------------- Einstellungen der Box
class Ablage:
    """Passwort und Land. Das Passwort steht im Klartext in einer Datei nur fuer root, denn der Hotspot (WPA2) braucht es so."""

    def __init__(self):
        try:
            with open(os.path.join(ORDNER, "box.json"), encoding="utf-8") as f:
                self.d = json.load(f)
        except (OSError, ValueError):
            self.d = {}
        if not isinstance(self.d, dict):
            self.d = {}

    @property
    def hat_passwort(self):
        return bool(self.d.get("passwort"))

    @property
    def land(self):
        return self.d.get("land") if self.d.get("land") in LAENDER else "DE"

    @property
    def display(self):
        return self.d.get("display") if self.d.get("display") in anzeige.TYPEN else "auto"

    @property
    def ssh(self):
        """Soll SSH an sein? Auf Geraeten, die nur ein Update bekommen haben, erst nach dem Einschalten auf der Seite"""
        return self.d["ssh"] is True if "ssh" in self.d else os.path.exists(SSH_AB_WERK)

    def setzen(self, **neu):
        self.d.update(neu)
        konfig.datei_schreiben(os.path.join(ORDNER, "box.json"), self.d)

    def passwort_stimmt(self, passwort):
        return self.hat_passwort and hmac.compare_digest(passwort.encode("utf-8"), self.d["passwort"].encode("utf-8"))


# ---------------------------------------------------------------- Netzwerk
class Netz:
    def __init__(self, ablage, lauf=ausfuehren):
        self.ablage, self.lauf = ablage, lauf
        self.sperre = threading.RLock()                    # nur einer stellt am WLAN
        self.karte = ""
        self.hotspot, self.hotspot_seit = False, 0.0
        self.hotspot_start = False                         # der Hotspot laeuft gerade mit dem Startpasswort
        self.netz_zuletzt = time.monotonic()
        self.liste, self.taetig, self.fehler = [], "", ""
        self.rettung = self._starts() >= RETTUNG_AB
        self.erster, self.suchlauf = True, 0

    @staticmethod
    def _starts():
        try:
            with open(STARTS_JETZT, encoding="ascii") as f:
                return int(f.read())
        except (OSError, ValueError):
            return 0

    def nm(self, *a, zeit=30):
        return self.lauf("nmcli", *a, zeit=zeit)

    def vorbereiten(self):
        """Raspberry Pi OS sperrt das WLAN, bis ein Land gewaehlt ist"""
        self.lauf("iw", "reg", "set", self.ablage.land)
        self.lauf("rfkill", "unblock", "wifi")
        self.nm("radio", "wifi", "on")
        self.nm("con", "delete", WLAN_NEU)                 # Rest von einem Stromausfall mitten im Verbinden
        if self.nm("con", "down", HOTSPOT, zeit=45)[0] == 0:          # lief noch, weil nur die Seite neu gestartet ist (Update, anderer Port)
            self.netz_zuletzt = time.monotonic() - OHNE_NETZ_S       # ohne anderes Netz kommt er gleich nach der WLAN-Suche wieder

    def geraete(self):
        """{"ethernet": [(Name, verbunden)], "wifi": [...]}"""
        out = {"ethernet": [], "wifi": []}
        for z in self.nm("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "dev")[1].splitlines():
            f = zerlegen(z)
            if len(f) == 4 and f[1] in out:
                out[f[1]].append((f[0], f[2] == "connected", f[3]))
        self.karte = out["wifi"][0][0] if out["wifi"] else ""
        return out

    def adresse(self, geraet):
        z = self.nm("-g", "IP4.ADDRESS", "dev", "show", geraet)[1].split("|")[0].strip().splitlines()
        return z[0].split("/")[0].strip() if z else ""

    def hat_wlan(self):
        return self.nm("-t", "-f", "NAME", "con", "show", WLAN)[0] == 0

    def suchen(self):
        """WLANs der Umgebung. Waehrend der Hotspot laeuft, koennen das viele Pis nicht: Dann bleibt die alte Liste."""
        with self.sperre:
            code, text = self.nm("-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list", "--rescan", "yes", zeit=40)
            eigene, netze = self.ssid(), {}
            for z in text.splitlines() if code == 0 else ():
                f = zerlegen(z)
                if len(f) == 3 and f[0] and f[0] != eigene and f[1].isdigit():
                    if f[0] not in netze or int(f[1]) > netze[f[0]]["signal"]:
                        netze[f[0]] = {"ssid": f[0], "signal": int(f[1]), "art": self.art(f[2])}
            if netze:
                self.liste = sorted(netze.values(), key=lambda n: -n["signal"])[:40]
            return self.liste

    @staticmethod
    def art(sicherheit):
        s = sicherheit.split()
        if "802.1X" in s:
            return "firma"                                 # Anmeldung mit Benutzername, geht hier nicht
        if "WPA3" in s and "WPA2" not in s and "WPA1" not in s:
            return "sae"
        return "psk" if any(x.startswith("WPA") for x in s) else "alt" if "WEP" in s else "offen"

    # ---------------------------------------------------- Hotspot
    def ssid(self):
        try:
            with open(f"/sys/class/net/{self.karte}/address", encoding="ascii") as f:
                return "DigiHub-Midi-" + f.read().strip().replace(":", "")[-4:].upper()
        except OSError:
            return "DigiHub-Midi-Setup"

    def hotspot_an(self, passwort=None):
        with self.sperre:
            if not self.karte and not self.geraete()["wifi"]:
                return False
            if passwort is None:
                passwort = self._hotspot_passwort()
            self.nm("con", "delete", HOTSPOT)
            code, text = self.nm("con", "add", "type", "wifi", "ifname", self.karte, "con-name", HOTSPOT, "autoconnect", "no", "ssid", self.ssid(),
                                 "802-11-wireless.mode", "ap", "802-11-wireless.band", "bg", "802-11-wireless.channel", "6",
                                 "802-11-wireless-security.key-mgmt", "wpa-psk", "802-11-wireless-security.proto", "rsn",
                                 "802-11-wireless-security.pairwise", "ccmp", "802-11-wireless-security.group", "ccmp",
                                 "802-11-wireless-security.pmf", "1", "802-11-wireless-security.psk", passwort,
                                 "ipv4.method", "shared", "ipv4.addresses", HOTSPOT_IP + "/24", "ipv6.method", "disabled")
            if code == 0:
                code, text = self.nm("-w", "30", "con", "up", HOTSPOT, zeit=45)
            self.hotspot, self.hotspot_seit = code == 0, time.monotonic()
            self.hotspot_start = passwort == STARTPASSWORT
            if code:
                logging.warning("Hotspot: %s", text.strip()[-300:])
            else:
                logging.info("Hotspot %s is on%s", self.ssid(), " (rescue)" if self.rettung else "")
            return self.hotspot

    def _hotspot_passwort(self):
        return self.ablage.d["passwort"] if self.ablage.hat_passwort and not self.rettung else STARTPASSWORT

    def hotspot_aus(self):
        with self.sperre:
            self.nm("con", "down", HOTSPOT)
            self.hotspot = False
            self.netz_zuletzt = time.monotonic()
            self.rettung_ende()

    def rettung_ende(self):
        self.rettung = False
        try:
            os.remove(STARTS_JETZT)
        except OSError:
            pass

    def teilnehmer(self):
        return "Station" in self.lauf("iw", "dev", self.karte, "station", "dump")[1]

    # ---------------------------------------------------- WLAN
    def verbinden(self, ssid, passwort, land):
        """Neues WLAN ausprobieren. Klappt es nicht, bleibt das alte Profil, und der Hotspot kommt zurueck."""
        with self.sperre:
            self.taetig, self.fehler = ssid, ""
            hotspot = self.hotspot
            try:
                time.sleep(1.5)                            # die Antwort soll das Handy noch erreichen
                if land != self.ablage.land:
                    self.ablage.setzen(land=land)
                self.lauf("iw", "reg", "set", land)
                bekannt = next((n for n in self.liste if n["ssid"] == ssid), None)
                art = bekannt["art"] if bekannt else "psk" if passwort else "offen"
                a = ["con", "add", "type", "wifi", "ifname", self.karte, "con-name", WLAN_NEU, "autoconnect", "no", "ssid", ssid]
                if not bekannt:
                    a += ["802-11-wireless.hidden", "yes"]
                if passwort:
                    a += ["802-11-wireless-security.key-mgmt", "sae" if art == "sae" else "wpa-psk", "802-11-wireless-security.psk", passwort]
                self.nm("con", "delete", WLAN_NEU)
                code, text = self.nm(*a)
                if code == 0:
                    if hotspot:
                        self.nm("con", "down", HOTSPOT)
                        self.hotspot = False
                    code, text = self.nm("-w", "45", "con", "up", WLAN_NEU, zeit=60)
                if code == 0:
                    self.nm("con", "delete", WLAN)
                    self.nm("con", "modify", WLAN_NEU, "connection.id", WLAN, "connection.autoconnect", "yes")
                    self.netz_zuletzt = time.monotonic()
                    self.rettung_ende()
                    logging.info("Wi-Fi connected")
                    return True
                logging.warning("Wi-Fi: %s", text.strip()[-300:])
                self.fehler = ssid
                self.nm("con", "delete", WLAN_NEU)
                if hotspot:
                    self.hotspot_an()
                elif self.hat_wlan():
                    self.nm("-w", "30", "con", "up", WLAN, zeit=45)
                return False
            finally:
                self.taetig = ""

    def wlan_vergessen(self):
        with self.sperre:
            self.nm("con", "delete", WLAN)

    # ---------------------------------------------------- Ueberwachung
    def schritt(self):
        """Alle paar Sekunden: Braucht es den Hotspot?"""
        with self.sperre:
            g, jetzt = self.geraete(), time.monotonic()
            lan = any(an for _, an, _ in g["ethernet"])
            wlan = any(an and name != HOTSPOT for _, an, name in g["wifi"])
            if self.hotspot and not any(an and name == HOTSPOT for _, an, name in g["wifi"]):
                self.hotspot = False                       # ist von selbst ausgefallen
            if lan or wlan:
                self.netz_zuletzt = jetzt
            if self.hotspot:
                fertig = self.ablage.hat_passwort and eingerichtet()
                if fertig and jetzt - self.hotspot_seit >= NEUER_VERSUCH_S and not self.teilnehmer():
                    if lan:
                        self.hotspot_aus()
                    elif self.hat_wlan():
                        self.hotspot_aus()
                        if self.nm("-w", "45", "con", "up", WLAN, zeit=60)[0]:
                            self.hotspot_an()
                    else:
                        self.hotspot_seit = jetzt
                return
            if not g["wifi"]:
                return
            if self.erster and self.suchlauf < 4:          # solange der Hotspot aus ist, klappt die Suche sicher
                self.suchlauf += 1
                if not self.suchen():                      # kurz nach dem Hochfahren ist die Liste oft noch leer
                    return
            erster, self.erster = self.erster, False
            offen = not (self.ablage.hat_passwort and eingerichtet())
            if erster and (self.rettung or offen and not self.hat_wlan()) or jetzt - self.netz_zuletzt >= OHNE_NETZ_S:
                if not self.hotspot_an():
                    self.netz_zuletzt, self.erster = jetzt, erster          # spaeter nochmal
        return

    def ueberwachen(self):
        beginn, kurz = time.monotonic(), True
        self.vorbereiten()
        while True:
            try:
                self.schritt()
            except Exception:
                logging.exception("Network")
            if kurz and time.monotonic() - beginn >= LANG_GENUG_S:
                kurz = False
                starts_loeschen()
            time.sleep(TAKT_S)

    def stand(self):
        g = self.geraete()
        lan = next((n for n, an, _ in g["ethernet"] if an), "")
        wlan = next((n for n, an, name in g["wifi"] if an and name != HOTSPOT), "")
        name = self.nm("-g", "802-11-wireless.ssid", "con", "show", WLAN)[1].strip() if wlan else ""
        return {"lan": self.adresse(lan) if lan else "", "wlan": self.adresse(wlan) if wlan else "", "wlan_name": name, "wlan_da": bool(g["wifi"]),
                "hotspot": self.ssid() if self.hotspot else "", "taetig": self.taetig, "fehler": self.fehler, "netze": self.liste, "land": self.ablage.land}


def starts_loeschen():
    try:
        os.remove(STARTS)
        os.sync()
    except OSError:
        pass


# ---------------------------------------------------------------- Weboberflaeche
class Fehler(Exception):
    pass


class Box:
    def __init__(self, ablage=None, netz=None):
        self.ablage = ablage or Ablage()
        self.netz = netz or Netz(self.ablage)
        self.sitzungen, self.falsch, self.gesperrt_bis = {}, 0, 0.0
        self.sperre = threading.Lock()
        self.fw_sperre = threading.Lock()
        self.ports = {"http": 80}                          # wo die Seite wirklich laeuft

    # Anmeldung
    def offen(self, ip):
        """Darf ohne Anmeldung ein Passwort gesetzt werden? Beim ersten Mal, und nach der Rettung nur am Hotspot"""
        return not self.ablage.hat_passwort or self.netz.rettung and self.netz.hotspot and ip in HOTSPOT_NETZ

    def neue_sitzung(self):
        with self.sperre:
            jetzt = time.monotonic()
            self.sitzungen = {k: v for k, v in self.sitzungen.items() if v > jetzt}
            k = secrets.token_urlsafe(32)
            self.sitzungen[k] = jetzt + SITZUNG_S
            return k

    def angemeldet(self, keks):
        with self.sperre:
            return self.sitzungen.get(keks, 0) > time.monotonic()

    def anmelden(self, passwort):
        with self.sperre:
            if time.monotonic() < self.gesperrt_bis:
                raise Fehler("warten")
            if not self.ablage.passwort_stimmt(passwort):
                self.falsch += 1
                if self.falsch >= 5:
                    self.falsch, self.gesperrt_bis = 0, time.monotonic() + 30
                raise Fehler("passwort_falsch")
            self.falsch = 0
        return self.neue_sitzung()

    def passwort(self, neu):
        passwort_pruefen(neu)
        self.ablage.setzen(passwort=neu)
        self.netz.rettung_ende()
        with self.sperre:
            self.sitzungen.clear()
        if self.ablage.ssh:
            try:
                self._ssh_an()
            except Fehler:                                 # steht im Protokoll, das Passwort der Seite gilt trotzdem
                pass
        return self.neue_sitzung()

    # SSH: Benutzer digihub, immer mit dem Passwort dieser Seite und nie mit dem Startpasswort
    def _ssh_an(self):
        fehler = kennwort_setzen(BENUTZER, self.ablage.d["passwort"])
        if not fehler:
            try:
                with open(SSH_REGELN, "w", encoding="ascii") as f:
                    f.write("PasswordAuthentication yes\nPermitRootLogin no\n")
            except OSError as exc:
                fehler = str(exc)
        for befehl in () if fehler else (("ssh-keygen", "-A"), ("systemctl", "enable", "ssh"), ("systemctl", "restart", "ssh")):
            code, text = ausfuehren(*befehl)
            fehler = fehler or (text.strip()[-300:] or " ".join(befehl) if code else "")
        if fehler:
            logging.warning("SSH: %s", fehler)
            raise Fehler("ssh")
        self.ablage.setzen(ssh_neu=False)
        logging.info("SSH is on")

    def ssh(self, d):
        if d.get("an") is True:
            if not self.ablage.hat_passwort:
                raise Fehler("ssh")
            self._ssh_an()
        else:
            ausfuehren("systemctl", "disable", "--now", "ssh")
            logging.info("SSH is off")
        self.ablage.setzen(ssh=d.get("an") is True)

    def ssh_abgleichen(self):
        """Beim Start: Das Passwort wurde im Terminal geaendert"""
        if self.ablage.ssh and self.ablage.hat_passwort and self.ablage.d.get("ssh_neu"):
            try:
                self._ssh_an()
            except Fehler:
                pass

    def debug(self, d):
        einrichten.debug_setzen(d.get("an") is True)
        konfig.debug_anwenden()                            # die beiden anderen Dienste sehen selbst jede Sekunde nach

    # Aufgaben
    def stand(self):
        c, pult = konfig.laden(), pult_stand()
        return {"version": PULT_VERSION, "start": START, "ip": c["ip"], "port": c["port"], "midi": c["midi"], "hat_schluessel": bool(c["schluessel"]), "pult": pult, "profil": c["profil"], "titel": konfig.titel(),
                "netz": self.netz.stand(), "laender": LAENDER, "adresse": web.adresse(RECHNER, self.ports["http"]), "update": aktiv("digihub-update"), "display": self.ablage.display, "schirm": self.schirm_stand(),
                "debug": konfig.debug(), "ssh": self.ablage.ssh and self.ablage.hat_passwort, "benutzer": BENUTZER,
                "abschluss": bool(c["schluessel"]) and pult.get("zustand") == "verbunden" and not self.ablage.d.get("fertig")}

    def tracker(self, d):
        alt = konfig.laden()
        if "datei" in d:
            try:
                neu = konfig.import_text(str(d["datei"]))
            except ValueError:
                raise Fehler("datei") from None
        else:
            neu = {"ip": d.get("ip"), "port": d.get("port"), "schluessel": str(d.get("schluessel") or "").strip() or alt["schluessel"]}
        midi = str(d.get("midi", alt["midi"]) or "")[:200]
        try:
            ip, port = konfig.pruefen(neu["ip"], neu["port"])
        except ValueError as exc:
            raise Fehler(str(exc)) from None
        if not neu["schluessel"]:
            raise Fehler("schluessel")
        einrichten.speichern({"ip": ip, "port": port, "midi": midi, "schluessel": neu["schluessel"]})
        einrichten._systemctl("restart", einrichten.DIENST)

    def profil(self, d):
        n = d.get("profil")
        if type(n) is not int or n not in konfig.PROFILE:
            raise Fehler("speichern")
        if n != konfig.laden()["profil"]:
            einrichten.profil_waehlen(n)
            einrichten._systemctl("restart", einrichten.DIENST)          # der neue Lauf kennt nichts mehr vom alten Raum

    def wlan(self, d):
        ssid, pw, land = str(d.get("ssid") or ""), str(d.get("passwort") or ""), d.get("land")
        if not 1 <= len(ssid.encode("utf-8")) <= 32 or ssid.startswith("-"):
            raise Fehler("ssid")
        art = next((n["art"] for n in self.netz.liste if n["ssid"] == ssid), "")
        if art in ("firma", "alt"):
            raise Fehler("wlan_art")
        if (pw or art in ("psk", "sae")) and not (8 <= len(pw) <= 63 or re.fullmatch("[0-9a-fA-F]{64}", pw)):
            raise Fehler("wlan_passwort")
        if self.netz.taetig:
            raise Fehler("taetig")
        self.netz.taetig = ssid
        threading.Thread(target=self.netz.verbinden, args=(ssid, pw, land if land in LAENDER else self.netz.ablage.land), daemon=True).start()

    def sprache(self, d):
        if d.get("wahl") not in ("", "de", "en"):
            raise Fehler("speichern")
        einrichten.sprache_setzen(wahl=d["wahl"], browser="de" if d.get("browser") == "de" else "en")

    def display(self, d):
        if d.get("typ") not in anzeige.TYPEN:
            raise Fehler("speichern")
        self.ablage.setzen(display=d["typ"])

    def schirm_stand(self):
        a = konfig.ansicht()
        d = {"an": a["an"], "bedienen": a["bedienen"], "skala": a["skala"], "skalen": konfig.SKALA, "guete": a["guete"], "gueten": konfig.GUETE, "hat_pin": bool(konfig.pin()), "zustand": "", "raum": "", "bild": konfig.bild(konfig.laden()["profil"]), "bilder": []}
        if not a["an"]:
            return d
        if not schirm_da():
            return {**d, "zustand": "einbau" if aktiv(SCHIRM_EINBAU) else "einbau_fehlt"}
        s = stand_lesen(ansicht.STAND)
        return {**d, "zustand": str(s.get("zustand") or "start"), "raum": str(s.get("raum") or ""), "bilder": [str(b) for b in s.get("bilder") or []]}

    def schirm(self, d):
        """Raum-Ansicht am HDMI-Anschluss. Was fehlt, bleibt, wie es ist"""
        an = d.get("an", konfig.ansicht()["an"]) is True
        if d.get("pin"):
            try:
                konfig.pin_speichern(d["pin"])
            except ValueError as exc:
                raise Fehler(str(exc)) from None
        if an and "an" in d and not konfig.pin():
            raise Fehler("pin_fehlt")
        neu = {"an": an, **({"bedienen": d["bedienen"] is True} if "bedienen" in d else {})}
        if d.get("skala") in konfig.SKALA:
            neu["skala"] = d["skala"]
        if d.get("guete") in konfig.GUETE and type(d["guete"]) is int:
            neu["guete"] = d["guete"]
        if isinstance(d.get("bild"), str) and len(d["bild"]) <= 200:
            neu["bild"] = {**konfig.ansicht()["bild"], str(konfig.laden()["profil"]): d["bild"]}
        einrichten.ansicht_setzen(**neu)
        if "an" not in d:
            return
        if not an:
            ausfuehren("systemctl", "disable", "--now", SCHIRM)
        zone = ZEITZONEN.get(self.ablage.land)
        if an and zone:                                    # die Seite zeigt eine Uhr, das Image steht auf London
            ausfuehren("timedatectl", "set-timezone", "Europe/" + zone)
        if an and schirm_da():
            code, text = ausfuehren("systemctl", "enable", "--now", SCHIRM)
            if code:
                logging.warning("Screen: %s", text)
                raise Fehler("speichern")
        elif an and not aktiv(SCHIRM_EINBAU):
            ausfuehren("systemd-run", f"--unit={SCHIRM_EINBAU}", "--collect", "sh", "/usr/local/lib/digihub-box/schirm.sh", "--start")

    def anzeige(self):
        """Fuer das Display. Das Startpasswort nur, solange der Hotspot es wirklich benutzt"""
        return {**self.netz.stand(), "port": self.ports["http"]}, pult_stand(), self.deutsch(), self.startpasswort()

    def deutsch(self):
        return (konfig.sprache() or self.ablage.d.get("sprache", "de")) == "de"

    def startpasswort(self):
        return STARTPASSWORT if self.netz.hotspot_start else ""

    def gruss(self):
        """Adresse und QR-Code fuer die Anmeldung am Monitor (issue) und im Terminal (motd)"""
        qr, zeilen = web.begruessung(self.netz.stand(), self.ports, self.deutsch(), self.startpasswort())
        web.ablegen("motd", web.bild(qr, zeilen))
        if web.ablegen("issue", web.bild(qr, zeilen, monitor=True)):
            ausfuehren("agetty", "--reload")               # zeichnet neu, solange sich dort niemand anmeldet

    def gruessen(self):
        while True:
            try:
                self.gruss()
            except Exception:                              # nur Anzeige, darf die Seite nie stoeren
                logging.exception("Welcome text")
            time.sleep(GRUSS_S)

    def neustart(self):
        if eingerichtet() and not self.ablage.d.get("fertig"):
            self.ablage.setzen(fertig=True)                # der eine Neustart nach dem Einrichten
        starts_loeschen()                                  # soll nicht als kurzer Start zaehlen
        threading.Timer(1.0, lambda: ausfuehren("systemctl", "reboot")).start()

    def fertig(self):
        """Hotspot ausschalten: nur wenn es ein anderes Netz gibt, sonst sperrt man sich aus"""
        s = self.netz.stand()
        if not s["lan"]:
            raise Fehler("kein_lan")
        threading.Timer(1.5, self.netz.hotspot_aus).start()

    def update_suchen(self):
        try:
            anfrage = urllib.request.Request(update.API, headers={"User-Agent": "DigiHub-Tracker-Remote-Midi-Tool"})
            with urllib.request.urlopen(anfrage, timeout=15) as r:
                neu = str(json.loads(r.read(2_000_000)).get("tag_name"))
        except (OSError, ValueError, AttributeError):
            raise Fehler("github") from None
        n = update.nummer(neu)
        return neu.lstrip("v") if n and n > update.nummer(PULT_VERSION) else ""

    def update(self):
        """Als eigener Dienst: Das Script startet auch diese Weboberflaeche neu"""
        code, text = ausfuehren("systemd-run", "--unit=digihub-update", "--collect", f"--property=StandardOutput=file:{UPDATE_LOG}",
                                "--property=StandardError=inherit", "sh", "/opt/digihub-pult/install.sh", "--update")
        if code:
            logging.warning("Update: %s", text)
            raise Fehler("update")

    def firmware(self, quelle, laenge):
        """Update-Datei von der Seite pruefen und installieren, ohne Internet. Bis alles geprueft ist, aendert sich nichts. -> Version"""
        if not self.fw_sperre.acquire(blocking=False):
            raise Fehler("taetig")
        if aktiv("digihub-update"):                        # der Ordner gehoert gerade der laufenden Installation
            self.fw_sperre.release()
            raise Fehler("taetig")
        ziel = os.path.join(ORDNER, "firmware")
        try:
            shutil.rmtree(ziel, ignore_errors=True)
            os.makedirs(ziel, mode=0o700)
            if shutil.disk_usage(ziel).free < laenge * 6:
                raise Fehler("fw_platz")
            datei = os.path.join(ziel, "datei")
            with open(datei, "wb") as f:
                rest = laenge
                while rest:
                    try:
                        teil = quelle.read(min(rest, 262144))
                    except OSError:
                        teil = b""
                    if not teil:
                        raise Fehler("fw_kaputt")
                    f.write(teil)
                    rest -= len(teil)
            paket = os.path.join(ziel, "paket")
            firmware_auspacken(datei, paket)
            os.remove(datei)
            programm = os.path.join(paket, PROGRAMM)
            if os.path.exists(programm):
                os.chmod(programm, 0o755)
                code, text = ausfuehren(programm, "--version", zeit=60)
            else:                                          # Quellpaket: nur wo die Bibliotheken schon da sind
                code, text = ausfuehren("/usr/bin/python3", "-B", "-c", "import sys, rtmidi, PIL; sys.path.insert(0, sys.argv[1]); import pult; print(pult.PULT_VERSION)", paket, zeit=60)
            version = re.search(r"\d+(\.\d+)+", text)
            if code or not version:
                logging.warning("Firmware: %s", text[-500:])
                raise Fehler("fw_geraet")
            code, text = ausfuehren("systemd-run", "--unit=digihub-update", "--collect", f"--property=StandardOutput=file:{UPDATE_LOG}", "--property=StandardError=inherit",
                                    "sh", "-c", 'sh "$0/paket/install.sh"; c=$?; rm -rf "$0"; exit $c', ziel)
            if code:
                logging.warning("Firmware: %s", text)
                raise Fehler("update")
            logging.info("Firmware: installing %s", version[0])
            return version[0]
        except BaseException:
            shutil.rmtree(ziel, ignore_errors=True)
            raise
        finally:
            self.fw_sperre.release()


def kennwort_setzen(benutzer, passwort):
    """Anmeldung am Geraet. Das Passwort geht ueber stdin, sonst stuende es kurz in der Liste der Programme. -> Fehlertext"""
    try:
        r = subprocess.run(["chpasswd"], input=f"{benutzer}:{passwort}\n".encode(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30, env=einrichten.umgebung())
        return (r.stdout.decode("utf-8", "replace").strip() or "chpasswd") if r.returncode else ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)


def bericht_text():
    """Fehlerbericht mit den Protokollen aller Dienste"""
    teile = [("Room view", json.dumps(stand_lesen(ansicht.STAND), ensure_ascii=False)), *bericht.linux(ausfuehren)]
    if os.path.exists(UPDATE_LOG):
        teile.append(("Last update", bericht.ende(UPDATE_LOG, 50_000)))
    try:
        eigenes = Ablage().d.get("passwort")
    except Exception:
        eigenes = ""
    return bericht.erstellen(teile, [eigenes], pult_stand())


def firmware_auspacken(datei, ziel):
    """Das Paket vom Bau (tar.gz mit einem Ordner). Nur Dateien und Ordner, nichts ausserhalb von ziel"""
    with open(datei, "rb") as f:
        anfang = f.read(6)
    if anfang == b"\xfd7zXZ\0":
        raise Fehler("fw_img")
    if anfang[:2] != b"\x1f\x8b":
        raise Fehler("fw_fremd")
    summe = 0
    try:
        with tarfile.open(datei, "r:gz") as t:
            for m in t:
                teile = m.name.split("/")[1:]
                if not m.name.startswith(PROGRAMM + "_") or not (m.isfile() or m.isdir()) or any(x in ("", ".", "..") for x in teile):
                    raise Fehler("fw_fremd")
                weg = os.path.join(ziel, *teile)
                if m.isdir():
                    os.makedirs(weg, exist_ok=True)
                    continue
                summe += m.size
                if summe > MAX_ENTPACKT or not teile:
                    raise Fehler("fw_fremd")
                os.makedirs(os.path.dirname(weg), exist_ok=True)
                with t.extractfile(m) as aus, open(weg, "wb") as ein:
                    shutil.copyfileobj(aus, ein)
    except (tarfile.TarError, EOFError, zlib.error, gzip.BadGzipFile):
        raise Fehler("fw_kaputt") from None
    da = [os.path.isfile(os.path.join(ziel, *x.split("/"))) for x in ("install.sh", "digihub-pult.service", "box/einbau.sh")]
    if not all(da) or not any(os.path.isfile(os.path.join(ziel, x)) for x in (PROGRAMM, "digihub_pult.py")):
        raise Fehler("fw_fremd")


ZEITZONEN = {"DE": "Berlin", "AT": "Vienna", "CH": "Zurich", "BE": "Brussels", "CZ": "Prague", "DK": "Copenhagen", "ES": "Madrid", "FR": "Paris", "GB": "London",
             "IT": "Rome", "LU": "Luxembourg", "NL": "Amsterdam", "PL": "Warsaw", "SE": "Stockholm"}


def schirm_da():
    """Sind die Pakete fuer die Raum-Ansicht da? In aelteren Images fehlen sie"""
    return os.path.exists("/usr/bin/cage") and bool(glob.glob("/usr/lib/*/girepository-1.0/WebKit2-4.1.typelib"))


def pult_stand():
    return stand_lesen(STAND)


def stand_lesen(datei):
    try:
        with open(datei, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def aktiv(dienst):
    return ausfuehren("systemctl", "is-active", "-q", dienst)[0] == 0


def eigener_name(name):
    try:
        return bool(ipaddress.ip_address(name))
    except ValueError:
        return name.lower() == "localhost" or re.fullmatch(r"digihub-midi(-\d+)?(\.[a-z0-9.-]+)?", name.lower()) is not None


class Anfrage(http.server.BaseHTTPRequestHandler):
    server_version, sys_version, timeout = "DigiHub", "", 15

    def log_message(self, *_):
        pass

    def antwort(self, status, roh=b"", art="application/json", **kopf):
        self.send_response(status)
        for k, v in {"Content-Type": art + "; charset=utf-8", "Content-Length": str(len(roh)), "Cache-Control": "no-store", "X-Frame-Options": "DENY",
                     "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", **kopf}.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(roh)

    def json(self, d, **kopf):
        self.antwort(200, json.dumps(d).encode(), **kopf)

    def client(self):
        """Adresse, oder None fuer alles ausserhalb des eigenen Netzes"""
        ip = ipaddress.ip_address(self.client_address[0])
        return ip if ip.is_private or ip.is_link_local else None

    def host_ok(self):
        """Nur eigene Namen: sonst koennte eine fremde Seite ueber ihren Namen (DNS-Rebinding) hier zugreifen"""
        return eigener_name(re.sub(r":\d+$", "", self.headers.get("Host") or ""))

    def do_GET(self):
        ip = self.client()
        if ip is None:
            return self.antwort(403)
        if not self.host_ok() or self.path.split("?")[0] not in ("/", "/jsqr.js"):
            # am Hotspot fuehrt jede Adresse hierher, so oeffnet das Handy die Seite von selbst
            return self.antwort(302, Location=web.adresse(HOTSPOT_IP, self.server.box.ports["http"]) + "/") if ip in HOTSPOT_NETZ else self.antwort(404)
        if self.path.startswith("/jsqr.js"):                    # liest den Code aus dem Foto, erst beim Scannen geladen
            with open(ressource("jsqr.js"), "rb") as f:
                return self.antwort(200, f.read(), "text/javascript")
        with open(ressource("box.html"), "rb") as f:
            self.antwort(200, f.read(), "text/html", Content_Security_Policy="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline' 'self'; img-src blob:; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")

    do_HEAD = do_GET

    def do_POST(self):
        box, ip = self.server.box, self.client()
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self.antwort(400)
        if self.path == "/api/firmware":
            return self.firmware(box, ip, n)
        roh = self.rfile.read(n) if 0 < n <= MAX_BODY else b""          # auch vor einem Nein lesen, sonst bricht die Verbindung manchmal vor der Antwort ab
        # der eigene Kopf verhindert, dass eine fremde Seite im selben Browser etwas ausloest
        if ip is None or not self.host_ok() or self.headers.get("X-DigiHub") != "1":
            return self.antwort(403)
        if not 0 <= n <= MAX_BODY:
            return self.antwort(413)
        try:
            d = json.loads(roh or b"{}")
            if not isinstance(d, dict):
                raise ValueError
        except ValueError:
            return self.antwort(400)
        drin = self.drin(box)
        try:
            self.aufgabe(box, ip, d, drin)
        except Fehler as exc:
            self.json({"fehler": str(exc)})
        except OSError as exc:
            logging.error("Box: %s", exc)
            self.json({"fehler": "speichern"})

    def drin(self, box):
        m = re.search(r"(?:^|;\s*)sitzung=([\w-]+)", self.headers.get("Cookie") or "")
        return bool(m) and box.angemeldet(m[1])

    def firmware(self, box, ip, n):
        """Die einzige grosse Anfrage. Erst pruefen, wer fragt, dann lesen"""
        if ip is None or not self.host_ok() or self.headers.get("X-DigiHub") != "1":
            return self.antwort(403)
        if not self.drin(box):
            return self.antwort(401)
        if not 0 < n <= MAX_FIRMWARE:
            return self.antwort(413)
        try:
            self.json({"ok": True, "version": box.firmware(self.rfile, n)})
        except Fehler as exc:
            self.json({"fehler": str(exc)})
        except OSError as exc:
            logging.error("Firmware: %s", exc)
            self.json({"fehler": "speichern"})

    def aufgabe(self, box, ip, d, drin):
        was = self.path
        if was == "/api/start":
            return self.json({"angemeldet": drin, "offen": box.offen(ip), "neu": not box.ablage.hat_passwort, "sprache": konfig.sprache(), "start": START})
        if was in ("/api/anmelden", "/api/passwort"):
            if was == "/api/anmelden":
                k = box.anmelden(str(d.get("passwort") or ""))
            elif drin or box.offen(ip):
                k = box.passwort(str(d.get("passwort") or ""))
                box.ablage.setzen(sprache="de" if d.get("sprache") == "de" else "en")
                einrichten.sprache_setzen(browser="de" if d.get("sprache") == "de" else "en")
            else:
                return self.antwort(401)
            return self.json({"ok": True}, Set_Cookie=f"sitzung={k}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SITZUNG_S}")
        if not drin:
            return self.antwort(401)
        if was == "/api/stand":
            return self.json(box.stand())
        if was == "/api/update_suchen":
            return self.json({"version": box.update_suchen()})
        if was == "/api/bericht":
            return self.json({"name": bericht.dateiname(), "text": bericht_text()})
        if was == "/api/suchen":
            return self.json({"netze": box.netz.suchen()})
        if was in ("/api/tracker", "/api/profil", "/api/wlan", "/api/display", "/api/sprache", "/api/schirm", "/api/ssh", "/api/debug"):
            getattr(box, was[5:])(d)
        elif was in ("/api/neustart", "/api/fertig", "/api/update"):
            getattr(box, was[5:])()
        elif was == "/api/wlan_vergessen":
            box.netz.wlan_vergessen()
        else:
            return self.antwort(404)
        self.json({"ok": True})


def ressource(name):
    return os.path.join(getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__)), name)


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, box, adresse=("0.0.0.0", 80)):
        self.box = box
        super().__init__(adresse, Anfrage)


class ServerTls(Server):
    """Dieselbe Seite verschluesselt. Das Zertifikat ist selbst erstellt, der Browser warnt deshalb beim ersten Mal"""

    def __init__(self, box, zertifikat, adresse=("0.0.0.0", 443)):
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(*zertifikat)
        self.tls.sni_callback = self._name
        super().__init__(box, adresse)

    @staticmethod
    def _name(_verbindung, name, _tls):
        # am Hotspot fuehrt jeder Name hierher: fremde gleich ablehnen, sonst meldet jede App auf dem Handy ein falsches Zertifikat
        return None if name is None or eigener_name(name) else ssl.ALERT_DESCRIPTION_UNRECOGNIZED_NAME

    def finish_request(self, request, client_address):
        """Laeuft im Thread der Verbindung: Wer nichts schickt, haelt die anderen nicht auf"""
        request.settimeout(Anfrage.timeout)
        try:
            v = self.tls.wrap_socket(request, server_side=True)
        except OSError:                                    # auch ssl.SSLError, z. B. wenn jemand die Warnung abbricht
            return
        with v:
            super().finish_request(v, client_address)

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)


def zertifikat(lauf=ausfuehren):
    """-> (Zertifikat, Schluessel). Jeder Pi erstellt sich beim ersten Start ein eigenes, im Image liegt keines"""
    crt, key = (os.path.join(ORDNER, "https." + e) for e in ("crt", "key"))
    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(crt, key)
        if lauf("openssl", "x509", "-in", crt, "-noout", "-checkend", str(30 * 86400))[0] == 0:
            return crt, key
    except OSError:                                        # fehlt, oder nach einem Stromausfall unvollstaendig
        pass
    code, text = lauf("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-sha256", "-days", str(ZERTIFIKAT_TAGE),
                      "-subj", "/CN=digihub-midi.local/O=DigiHub Midi", "-addext", f"subjectAltName=DNS:digihub-midi.local,DNS:digihub-midi,IP:{HOTSPOT_IP}",
                      "-addext", "extendedKeyUsage=serverAuth", "-keyout", key, "-out", crt)
    if code:
        raise OSError(text.strip()[-300:])
    os.chmod(key, 0o600)
    return crt, key


def https_starten(box):
    """Klappt es nicht, bleibt die Seite ohne https"""
    try:
        zert = zertifikat()
        s, port = web.oeffnen("https", lambda p: ServerTls(box, zert, ("0.0.0.0", p)))
    except OSError as exc:
        return logging.warning("https: %s", exc)
    box.ports = {**box.ports, "https": port}
    ports_ablegen(box)
    logging.info("Web interface on port %d, too", port)
    s.serve_forever()


def ports_ablegen(box):
    try:
        web.ablegen("ports.json", json.dumps(box.ports))
    except OSError as exc:
        logging.warning("Ports: %s", exc)


def stand_schreiben(pult, ordner, alt=None):
    """Im Dienst digihub-pult: Stand fuer die Weboberflaeche ablegen, nur wenn er sich geaendert hat (liegt im Arbeitsspeicher)"""
    try:
        with pult.sperre:
            geraete = pult.midi.geraete()
    except Exception:                                      # rtmidi hat eigene Fehlerklassen
        geraete = []
    neu = {**pult.stand(), "geraete": geraete}
    if neu != alt:
        ziel = os.path.join(ordner, "stand.json")
        with open(ziel + ".tmp", "w", encoding="utf-8") as f:
            json.dump(neu, f)
        os.replace(ziel + ".tmp", ziel)
    return neu


def starten():
    os.makedirs(ORDNER, mode=0o700, exist_ok=True)
    box = Box()
    threading.Thread(target=box.netz.ueberwachen, daemon=True).start()
    threading.Thread(target=anzeige.Anzeige(box.anzeige, lambda: box.ablage.display).laufen, daemon=True).start()
    s, port = web.oeffnen("http", lambda p: Server(box, ("0.0.0.0", p)))
    box.ports = {"http": port}
    ports_ablegen(box)
    threading.Thread(target=https_starten, args=(box,), daemon=True).start()
    threading.Thread(target=box.gruessen, daemon=True).start()
    threading.Thread(target=box.ssh_abgleichen, daemon=True).start()
    logging.info("Web interface on port %d, version %s", port, PULT_VERSION)
    s.serve_forever()
