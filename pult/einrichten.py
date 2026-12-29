"""Gefuehrte Einrichtung im Terminal (Linux, Raspberry Pi), auch ueber SSH. Dialoge wie bei raspi-config, mit whiptail.

Aufruf durch linux/install.sh:  digihub-pult --setup (Schritt fuer Schritt)  oder  digihub-pult --menu (spaeter aendern)"""

import locale
import os
import shutil
import subprocess
import sys

from pult import PULT_VERSION, kern, konfig

DIENST, BENUTZER, GRUPPE = "digihub-pult", "digihub-pult", "audio"
TITEL = "DigiHub-Tracker-Remote-Midi-Tool"

DE = {
    "ok": "Weiter", "zurueck": "Abbrechen", "ja": "Ja", "nein": "Nein", "s": "Schritt {} von 4: ",
    "ip": "IP-Adresse", "ip2": "Welche IP-Adresse hat der PC mit dem DigiHub Tracker?\nBeispiel: 192.168.1.10",
    "port": "API-Port", "port2": "Welchen Port hat die API-Steuerung? Er steht im Tracker unter Web & API, meist ist es 8100.",
    "key": "Schlüssel", "key2": "Bitte den Schlüssel einfügen. Der Tracker zeigt ihn, wenn du unter Remote MIDI ein neues Pult anlegst.\nDie Eingabe wird verdeckt.",
    "key3": "\nLeer lassen: Der gespeicherte Schlüssel bleibt.",
    "midi": "MIDI-Pult", "midi2": "Welches MIDI-Pult soll benutzt werden?", "auto": "Automatisch erkennen", "fremd": "{} (nicht unterstützt)",
    "keins": "\nGerade ist kein bekanntes Pult angeschlossen. Du kannst es auch später einstecken.",
    "f_ip": "Das ist keine gültige Adresse.", "f_port": "Der Port muss eine Zahl von 1 bis 65535 sein.", "f_key": "Ohne Schlüssel geht es nicht.",
    "test": "Verbindung wird geprüft ...", "gut": "Verbindung klappt.\n\nPult: {}\nRaum: {}",
    "abgelehnt": "Der Tracker antwortet, lehnt aber den Schlüssel ab.\nIst er vollständig, und ist das Pult im Tracker nicht gesperrt?",
    "weg": "Der Tracker antwortet nicht richtig:\n{}\n\nStimmen IP und Port? Läuft der Tracker, und ist die API-Steuerung an?",
    "nochmal": "\n\nEingaben ändern? Bei Nein wird trotzdem gespeichert, und das Programm versucht es weiter.",
    "fertig": "Fertig. Das Pult läuft jetzt als Dienst und startet nach jedem Hochfahren von selbst.\n\nSpäter ändern: sudo digihub-midi",
    "laeuft_nicht": "Gespeichert, aber der Dienst läuft nicht. Mehr dazu:\njournalctl -u digihub-pult -n 30",
    "menue": "Was möchtest du tun?", "m1": "Verbindung und MIDI-Pult einrichten", "m2": "Status ansehen", "m3": "Autostart ausschalten", "m3b": "Autostart einschalten",
    "m4": "Nach Update suchen und einspielen", "m5": "Profil wechseln (jetzt Profil {})", "p": "Profil {}: {}", "p2": "Welches Profil soll benutzt werden? Jedes hat eine eigene Adresse und einen eigenen Schlüssel.", "spr": "Automatisch, wie das System", "p_leer": "noch nicht eingerichtet", "ende": "Beenden", "an": "an", "aus": "aus",
    "status": "Version: {}\nDienst: {}\nAutostart: {}\nProfil: {}\nTracker: {}\nMIDI-Pult: {}\n\nProtokoll ansehen: journalctl -u digihub-pult -f",
    "d_an": "läuft", "d_aus": "läuft nicht", "s_gut": "verbunden, Raum {}", "s_abgelehnt": "Schlüssel abgelehnt", "s_weg": "nicht erreichbar", "s_kein": "keins gefunden",
}
EN = {
    "ok": "Next", "zurueck": "Cancel", "ja": "Yes", "nein": "No", "s": "Step {} of 4: ",
    "ip": "IP address", "ip2": "What is the IP address of the PC running the DigiHub Tracker?\nExample: 192.168.1.10",
    "port": "API port", "port2": "Which port does the API control use? The tracker shows it under Web & API, usually it is 8100.",
    "key": "Key", "key2": "Please paste the key. The tracker shows it when you create a new desk under Remote MIDI.\nYour input is hidden.",
    "key3": "\nLeave empty to keep the saved key.",
    "midi": "MIDI desk", "midi2": "Which MIDI desk should be used?", "auto": "Detect automatically", "fremd": "{} (not supported)",
    "keins": "\nNo known desk is connected right now. You can also plug it in later.",
    "f_ip": "This is not a valid address.", "f_port": "The port must be a number from 1 to 65535.", "f_key": "A key is required.",
    "test": "Checking the connection ...", "gut": "The connection works.\n\nDesk: {}\nRoom: {}",
    "abgelehnt": "The tracker answers but rejects the key.\nIs it complete, and is the desk not blocked in the tracker?",
    "weg": "The tracker doesn't answer correctly:\n{}\n\nAre IP and port correct? Is the tracker running, and is the API control on?",
    "nochmal": "\n\nChange your input? If you choose No, it is saved anyway and the program keeps trying.",
    "fertig": "Done. The desk now runs as a service and starts by itself after every boot.\n\nTo change it later: sudo digihub-midi",
    "laeuft_nicht": "Saved, but the service is not running. More about it:\njournalctl -u digihub-pult -n 30",
    "menue": "What would you like to do?", "m1": "Set up connection and MIDI desk", "m2": "Show status", "m3": "Turn autostart off", "m3b": "Turn autostart on",
    "m4": "Check for an update and install it", "m5": "Switch profile (now profile {})", "p": "Profile {}: {}", "p2": "Which profile should be used? Each has its own address and key.", "spr": "Automatic, same as the system", "p_leer": "not set up yet", "ende": "Quit", "an": "on", "aus": "off",
    "status": "Version: {}\nService: {}\nAutostart: {}\nProfile: {}\nTracker: {}\nMIDI desk: {}\n\nView the log: journalctl -u digihub-pult -f",
    "d_an": "running", "d_aus": "not running", "s_gut": "connected, room {}", "s_abgelehnt": "key rejected", "s_weg": "not reachable", "s_kein": "none found",
}


class Abbruch(Exception):
    """Abbrechen oder Esc gedrueckt"""


def umgebung():
    """Fremde Programme brauchen die Bibliotheken des Systems, nicht die aus dem Programmpaket"""
    e = dict(os.environ)
    alt = e.pop("LD_LIBRARY_PATH_ORIG", None)
    if getattr(sys, "frozen", False):
        e.pop("LD_LIBRARY_PATH", None)
        if alt:
            e["LD_LIBRARY_PATH"] = alt
    if e.get("TERM", "dumb") in ("", "dumb"):
        e["TERM"] = "linux"
    return e


def texte():
    return DE if konfig.deutsch_ohne_fenster() else EN


class Dialog:
    def __init__(self, t):
        self.t = t

    def _los(self, *a, titel=""):
        """-> (Rueckgabe, Eingabe). whiptail zeichnet auf stdout und gibt die Eingabe auf stderr aus."""
        with open("/dev/tty") as ein, open("/dev/tty", "w") as aus:            # geht auch, wenn das Script aus einer Pipe kommt
            r = subprocess.run(["whiptail", "--backtitle", f"{TITEL} {PULT_VERSION}", "--title", titel or TITEL, "--ok-button", self.t["ok"],
                                "--cancel-button", self.t["zurueck"], "--yes-button", self.t["ja"], "--no-button", self.t["nein"], *a],
                               stdin=ein, stdout=aus, stderr=subprocess.PIPE, env=umgebung())
        return r.returncode, r.stderr.decode("utf-8", "replace").strip()

    def _eingabe(self, *a, titel):
        code, wert = self._los(*a, titel=titel)
        if code:
            raise Abbruch
        return wert

    def eingabe(self, titel, text, wert=""):
        return self._eingabe("--inputbox", text, "13", "70", "--", wert, titel=titel)

    def geheim(self, titel, text):
        return self._eingabe("--passwordbox", text, "13", "70", titel=titel)

    def auswahl(self, titel, text, punkte, vorwahl=""):
        """punkte: [(Kennung, Text)]"""
        a = [x for p in punkte for x in p]
        return self._eingabe("--notags", *(("--default-item", vorwahl) if vorwahl else ()), "--menu", text, "18", "70", "8", "--", *a, titel=titel)

    def frage(self, titel, text):
        code, _ = self._los("--yesno", text, "16", "70", titel=titel)
        if code not in (0, 1):
            raise Abbruch
        return code == 0

    def hinweis(self, titel, text):
        self._los("--msgbox", text, "14", "70", titel=titel)

    def warten(self, text):
        print(text, flush=True)


def pruefen(cfg, senden=None):
    """-> ("gut", Antwort), ("abgelehnt", {}) oder ("weg", {"grund"})"""
    try:
        return "gut", (senden or kern.anfrage)(cfg, "/pult/status", {"apc": False, "device": "", "rev": "", "version": PULT_VERSION}, 5.0)
    except kern.Abgelehnt:
        return "abgelehnt", {}
    except Exception as exc:
        return "weg", {"grund": str(exc)[:200]}


def _systemctl(*a):
    return subprocess.run(["systemctl", *a], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=umgebung()).returncode == 0


def speichern(cfg):
    konfig.speichern(cfg["ip"], cfg["port"], cfg["midi"], cfg["schluessel"], cfg.get("profil"))
    _dem_dienst_geben()


def profil_waehlen(n):
    konfig.profil_waehlen(n)
    _dem_dienst_geben()


def sprache_setzen(**neu):
    konfig.sprache_setzen(**neu)
    _dem_dienst_geben()


def ansicht_setzen(**neu):
    konfig.ansicht_setzen(**neu)
    _dem_dienst_geben()                                             # auch die PIN, die liegt in den Einstellungen


def _dem_dienst_geben():
    if hasattr(os, "geteuid") and os.geteuid() == 0:                # der Dienst laeuft nicht als root
        try:
            for n in [konfig.ordner()] + [os.path.join(konfig.ordner(), x) for x in os.listdir(konfig.ordner())]:
                shutil.chown(n, BENUTZER, GRUPPE)
        except LookupError:                                         # ohne Installation gibt es den Benutzer nicht
            pass


def fragen(d, t, cfg, geraete):
    """Die vier Schritte. geraete() -> [(Name, unterstuetzt)]"""
    cfg = dict(cfg)
    while True:
        cfg["ip"] = d.eingabe(t["s"].format(1) + t["ip"], t["ip2"], cfg["ip"])
        try:
            konfig.pruefen(cfg["ip"], 1)
            break
        except ValueError:
            d.hinweis(t["ip"], t["f_ip"])
    while True:
        wert = d.eingabe(t["s"].format(2) + t["port"], t["port2"], str(cfg["port"]))
        try:
            cfg["port"] = konfig.pruefen(cfg["ip"], wert)[1]
            break
        except ValueError:
            d.hinweis(t["port"], t["f_port"])
    while True:
        wert = d.geheim(t["s"].format(3) + t["key"], t["key2"] + (t["key3"] if cfg["schluessel"] else ""))
        cfg["schluessel"] = wert or cfg["schluessel"]
        if cfg["schluessel"]:
            break
        d.hinweis(t["key"], t["f_key"])
    try:
        liste = geraete()
    except (Exception, SystemExit):                                 # ohne MIDI-Schnittstelle geht es mit "automatisch" weiter
        liste = []
    namen = [n for n, ok in liste if ok]
    punkte = [("auto", t["auto"])] + [(n, n) for n in dict.fromkeys(namen + ([cfg["midi"]] if cfg["midi"] else []))]
    wahl = d.auswahl(t["s"].format(4) + t["midi"], t["midi2"] + ("" if namen else t["keins"]), punkte, cfg["midi"] or "auto")
    cfg["midi"] = "" if wahl == "auto" else wahl
    return cfg


def einrichten(d, t, geraete, senden=None):
    """Fragt, prueft die Verbindung und speichert erst danach"""
    cfg = konfig.laden()
    while True:
        cfg = fragen(d, t, cfg, geraete)
        d.warten(t["test"])
        art, antwort = pruefen(cfg, senden)
        if art == "gut":
            speichern(cfg)
            d.hinweis(TITEL, t["gut"].format(antwort.get("name") or "-", antwort.get("room") or "-"))
            return
        if not d.frage(TITEL, t[art].format(antwort.get("grund", "")) + t["nochmal"]):
            speichern(cfg)
            return


def profil_fragen(d, t):
    """-> True, wenn jetzt ein anderes Profil gilt"""
    alt = konfig.laden()["profil"]
    wahl = d.auswahl(TITEL, t["p2"], [(str(n), t["p"].format(n, ip or t["p_leer"])) for n, ip in zip(konfig.PROFILE, konfig.titel())], str(alt))
    if int(wahl) == alt:
        return False
    profil_waehlen(int(wahl))
    return True


def status(t, geraete, senden=None):
    cfg = konfig.laden()
    art, antwort = pruefen(cfg, senden) if cfg["ip"] else ("weg", {})
    try:
        namen = ", ".join(n for n, ok in geraete() if ok)
    except (Exception, SystemExit):
        namen = ""
    return t["status"].format(PULT_VERSION, t["d_an"] if _systemctl("is-active", DIENST) else t["d_aus"], t["an"] if _systemctl("is-enabled", DIENST) else t["aus"], cfg["profil"],
                              t["s_" + art].format(antwort.get("room") or "-"), namen or t["s_kein"])


def starten(geraete, menue=False):
    """-> Rueckgabewert des Programms. 10 = das Script soll jetzt ein Update holen"""
    t = texte()
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:                                            # ueber SSH oft: Sprache gewuenscht, aber hier nicht eingerichtet
        os.environ["LC_ALL"] = "C.UTF-8"                            # sonst sind Umlaute und Rahmen kaputt
    d = Dialog(t)
    try:
        if not menue:
            einrichten(d, t, geraete)
            return 0
        while True:
            an = _systemctl("is-enabled", DIENST)
            wahl = d.auswahl(TITEL, t["menue"], [("1", t["m1"]), ("5", t["m5"].format(konfig.laden()["profil"])), ("2", t["m2"]), ("3", t["m3" if an else "m3b"]), ("4", t["m4"]), ("6", "Sprache / Language"), ("0", t["ende"])])
            if wahl in ("1", "5"):
                vorher = konfig.laden()["profil"]
                try:
                    if wahl == "5" and not profil_fragen(d, t):
                        continue
                    if wahl == "1" or not konfig.laden()["ip"]:        # ein leeres Profil gleich einrichten
                        einrichten(d, t, geraete)
                except Abbruch:
                    if wahl == "5" and konfig.laden()["profil"] != vorher:          # gewechselt, aber nicht eingerichtet: trotzdem vom alten Raum weg
                        _systemctl("restart", DIENST)
                    continue
                d.hinweis(TITEL, t["fertig" if _systemctl("enable", DIENST) and _systemctl("restart", DIENST) else "laeuft_nicht"])
            elif wahl == "2":
                d.hinweis(TITEL, status(t, geraete))
            elif wahl == "6":
                s = d.auswahl(TITEL, "Sprache / Language", [("auto", t["spr"]), ("de", "Deutsch"), ("en", "English")], konfig.sprache() or "auto")
                sprache_setzen(wahl="" if s == "auto" else s)
                t = d.t = texte()
            elif wahl == "3":
                _systemctl("disable" if an else "enable", DIENST)
            else:
                return 10 if wahl == "4" else 0
    except Abbruch:
        return 0 if menue else 3
    except OSError as exc:                                          # kein Terminal oder whiptail fehlt
        print(f"The setup needs a terminal and whiptail ({exc}).", file=sys.stderr)
        return 4
