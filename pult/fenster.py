"""Kleines Programmfenster (pywebview) fuer Windows und Mac: Adresse, API-Port, Schluessel, MIDI-Pult, Verbinden, Status, Autostart.

Windows: Schliessen legt das Fenster in den Infobereich neben der Uhr, das Pult laeuft weiter. Beenden geht dort oder mit dem Knopf im Fenster.
Mac: Minimieren legt es ins Dock, das Pult laeuft weiter. Schliessen beendet das Programm."""

import ctypes
import locale
import logging
import os
import subprocess
import sys
import threading
import time

from pult import PULT_VERSION, ansicht, bericht, konfig, mac, update, usb

RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "DigiHubPult"
WARTET = threading.Event()


def ressource(name):
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), name)


def deutsch():
    """Die Wahl im Fenster, sonst die Sprache des Systems"""
    return konfig.sprache() == "de" if konfig.sprache() else system_deutsch()


def system_deutsch():
    if konfig.MAC:
        return mac.deutsch()
    try:
        return ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x07
    except AttributeError:
        return (locale.getlocale()[0] or "de").lower().startswith(("de", "german"))


# ---------------------------------------------------------------- Mit Windows starten
def autostart_befehl():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimiert'
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{exe}" "{os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "digihub_pult.py")}" --minimiert'


def autostart_an():
    if konfig.MAC:
        return mac.autostart_an()
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, RUN_NAME)[0] == autostart_befehl()
    except OSError:
        return False


def autostart_setzen(an):
    if konfig.MAC:
        return mac.autostart_setzen(an)
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if an:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, autostart_befehl())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


# ---------------------------------------------------------------- Nur einmal starten
def schon_offen(zeigen=True):
    """Laeuft das Programm schon? Dann dort das Fenster zeigen und True melden."""
    if konfig.MAC:
        if konfig.einzeln():
            return False
        if zeigen:
            mac.fenster_zeigen_lassen()
        return True
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateEventW.restype = ctypes.c_void_p
    k32.SetEvent.argtypes = k32.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k32.CreateEventW(None, False, False, "Local\\DigiHubPultZeigen")
    if ctypes.get_last_error() == 183:                      # gibt es schon
        if zeigen:
            k32.SetEvent(h)
        k32.CloseHandle(h)
        return True
    schon_offen.griff = h                                   # offen halten, solange das Programm laeuft
    return False


def auf_ende_warten(sekunden=30):
    """Nach einem Update: warten, bis die alte Version beendet ist"""
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenEventW.restype, k32.CloseHandle.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        h = k32.OpenEventW(0x100000, False, "Local\\DigiHubPultZeigen")
        if not h:
            return
        k32.CloseHandle(h)
        time.sleep(0.2)


def _auf_zweiten_start_warten(zeigen):
    k32 = ctypes.WinDLL("kernel32")
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    while not WARTET.is_set():
        if k32.WaitForSingleObject(schon_offen.griff, 1000) == 0:
            zeigen()


# ---------------------------------------------------------------- Raum-Ansicht im Vollbild
def _js(w, code):
    try:
        return w.evaluate_js(code)
    except Exception as exc:                                          # pywebview hat eigene Fehlerklassen
        raise RuntimeError(str(exc)) from None


class RaumFenster:
    """Zweites Fenster fuer die Tablet-Seite des Trackers. Es bekommt keine Bruecke: Die fremde Seite darf im Programm nichts aufrufen."""

    def __init__(self, laden, geschlossen):
        self._laden, self._geschlossen = laden, geschlossen
        self._sperre, self._w, self.ansicht = threading.Lock(), None, None

    @staticmethod
    def schirme():
        import webview
        return [f"{s.width} × {s.height}" for s in webview.screens]

    @staticmethod
    def _schirm(wahl):
        """Ohne Wahl der zweite Bildschirm, damit das Programmfenster frei bleibt. Ein abgesteckter zaehlt wie keine Wahl."""
        import webview
        alle = webview.screens
        return alle[wahl if wahl is not None and wahl < len(alle) else min(1, len(alle) - 1)] if alle else None

    def oeffnen(self, schirm):
        import webview
        with self._sperre:
            if self._w:
                return
            w = webview.create_window("DigiHub Tracker", html=ansicht.hinweis("start", self._laden()["deutsch"]), screen=self._schirm(schirm), fullscreen=True, background_color="#0E1218")
            a = ansicht.Ansicht(type("Seite", (), {"seite": staticmethod(w.load_url), "html": staticmethod(w.load_html), "js": staticmethod(lambda code: _js(w, code))}),
                                self._laden, zu=lambda: self._zu(w))
            self._w, self.ansicht = w, a
        w.events.closed += lambda: self._zu(w, False)
        threading.Thread(target=a.laufen, daemon=True).start()

    def _zu(self, w, zerstoeren=True):
        """Escape oder Alt+F4: gilt auch fuer den naechsten Start"""
        with self._sperre:
            if self._w is not w:
                return
            self._w = None
            self.ansicht.ende.set()
        self._geschlossen()
        if zerstoeren:
            w.destroy()

    def schliessen(self):
        """Aus dem Programm heraus, ohne die Wahl zu aendern"""
        with self._sperre:
            w, self._w = self._w, None
            if not w:
                return
            self.ansicht.ende.set()
        w.destroy()


# ---------------------------------------------------------------- Fenster
class Bruecke:
    """Was die Seite im Fenster aufrufen darf. Der Schluessel geht nie an die Seite zurueck."""

    def __init__(self, pult):
        self._pult, self._fenster, self._updater, self._nach_update = pult, None, None, False
        self._beenden = self._menue_neu = None
        self._importiert = None                                       # (Datei, Inhalt), bis die Loeschfrage beantwortet ist
        self._pin, self._ansicht = konfig.pin(), konfig.ansicht()
        self._raum = RaumFenster(self._ansicht_laden, self._ansicht_zu)

    # Raum-Ansicht
    def _ansicht_laden(self):
        c = self._pult.cfg
        return {"profil": c["profil"], "ip": c["ip"], "port": c["port"], "pin": self._pin, "bedienen": self._ansicht["bedienen"], "skala": self._ansicht["skala"], "deutsch": self._pult.deutsch,
                "abgelehnt": ansicht.abgelehnt(self._pult.stand())}

    def _ansicht_zu(self):
        self._ansicht["an"] = False
        self._ansicht_merken()

    def _ansicht_merken(self):
        try:
            konfig.ansicht_setzen(**self._ansicht)
        except OSError as exc:
            logging.error("Saving: %s", exc)
            return False
        return True

    def _ansicht_stand(self):
        a = self._raum.ansicht
        return {**self._ansicht, "hat_pin": bool(self._pin), "zustand": (ansicht.abgelehnt(self._pult.stand()) or a.zustand) if a and self._ansicht["an"] else "", "raum": a.raum if a else ""}

    def ansicht(self, neu=None):
        """neu: "pin", "schirm", "bedienen", "an", was fehlt, bleibt. -> Stand mit den Bildschirmen"""
        neu, fehler = neu or {}, ""
        if neu.get("pin"):
            try:
                konfig.pin_speichern(neu["pin"], self._pult.cfg["profil"])
                self._pin = str(neu["pin"]).strip()
            except ValueError as exc:
                fehler = str(exc)
            except OSError as exc:
                logging.error("Saving: %s", exc)
                fehler = "speichern"
        if "schirm" in neu:
            self._ansicht["schirm"] = neu["schirm"] if type(neu["schirm"]) is int else None
        if "bedienen" in neu:
            self._ansicht["bedienen"] = neu["bedienen"] is True
        if neu.get("skala") in konfig.SKALA:
            self._ansicht["skala"] = neu["skala"]
        if "an" in neu and not fehler:
            self._ansicht["an"] = neu["an"] is True
            if neu["an"] and not self._pin:
                self._ansicht["an"], fehler = False, "pin_fehlt"
        if neu and not self._ansicht_merken():
            fehler = fehler or "speichern"
        if "schirm" in neu or not self._ansicht["an"]:
            self._raum.schliessen()                                   # auf dem neuen Bildschirm geht es gleich wieder auf
        if self._ansicht["an"]:
            self._raum.oeffnen(self._ansicht["schirm"])
        return {**self._ansicht_stand(), "schirme": self._raum.schirme(), **({"fehler": fehler} if fehler else {})}

    def start(self):
        c = self._pult.cfg
        return {**self._zugang(), "midi": c["midi"], "autostart": autostart_an(),
                "de": deutsch(), "sprache": konfig.sprache(), "version": PULT_VERSION, "nach_update": self._nach_update, "mac": konfig.MAC, "debug": konfig.debug(), "skalen": konfig.SKALA}

    def _zugang(self):
        c = self._pult.cfg
        return {"profil": c["profil"], "titel": konfig.titel(), "ip": c["ip"], "port": c["port"], "hat_schluessel": bool(c["schluessel"])}

    def profil(self, n):
        """Anderes Profil: sofort vom alten Raum trennen und mit dem neuen verbinden"""
        if n != self._pult.cfg["profil"]:
            try:
                konfig.profil_waehlen(n)
            except (OSError, ValueError) as exc:
                logging.error("Saving: %s", exc)
                return {"fehler": "speichern", **self._zugang()}
            self._importiert = None
            neu, pin = konfig.laden(), konfig.pin()
            self._pult.einstellen(neu)
            self._pin = pin
        return {"ok": True, **self._zugang()}

    def sprache(self, wahl):
        try:
            konfig.sprache_setzen(wahl=wahl)
        except (OSError, ValueError) as exc:
            logging.error("Saving: %s", exc)
            return {"fehler": "speichern", "de": deutsch(), "sprache": konfig.sprache()}
        self._sprache_anwenden()
        return {"ok": True, "de": deutsch(), "sprache": konfig.sprache()}

    def _sprache_anwenden(self):
        """Fuer das Display am Pult, den Tracker und das Menue neben der Uhr"""
        de = deutsch()
        if de != self._pult.deutsch:
            self._pult.deutsch = de
            if self._menue_neu:
                self._menue_neu()

    def stand(self):
        self._sprache_anwenden()                                      # auch wenn das System im Betrieb umgestellt wird
        p = self._pult
        try:
            with p.sperre:
                geraete = p.midi.geraete()
        except Exception as exc:
            logging.warning("MIDI list: %s", exc)
            geraete = []
        return {**p.stand(), "geraete": geraete, "profil": p.cfg["profil"], "titel": konfig.titel(), "de": p.deutsch, "update": self._updater.stand(), "ansicht": self._ansicht_stand()}

    def verbinden(self, ip, port, schluessel, midi):
        key, profil = str(schluessel or "").strip() or self._pult.cfg["schluessel"], self._pult.cfg["profil"]
        try:
            ip, port = konfig.pruefen(ip, port)
            if not key:
                raise ValueError("schluessel")
            konfig.speichern(ip, port, str(midi or ""), key, profil)
        except ValueError as exc:
            return {"fehler": str(exc)}
        except OSError as exc:
            logging.error("Saving: %s", exc)
            return {"fehler": "speichern"}
        self._pin = konfig.pin(profil)                                # bei anderer Adresse ist sie weg
        self._pult.einstellen({"profil": profil, "ip": ip, "port": port, "midi": str(midi or ""), "schluessel": key})
        return {"ok": True, **self._zugang()}

    def importieren(self, midi):
        """pult.json aus dem Tracker auswaehlen, uebernehmen und gleich verbinden"""
        import webview
        self._importiert = None
        wahl = self._fenster.create_file_dialog(webview.FileDialog.OPEN, file_types=("JSON (*.json)",))
        if not wahl:
            return {"abbruch": True}
        pfad = wahl if isinstance(wahl, str) else wahl[0]
        try:
            d = konfig.import_datei(pfad)
        except ValueError as exc:
            return {"fehler": str(exc)}
        r = self.verbinden(d["ip"], d["port"], d["schluessel"], midi)
        if r.get("ok"):
            self._importiert = pfad, d
            r.update(self._zugang())
        return r

    def import_loeschen(self):
        """Nur nach Zustimmung im Fenster, und nur, wenn es noch dieselben Zugangsdaten sind"""
        merk, self._importiert = self._importiert, None
        try:
            if not merk or konfig.import_datei(merk[0]) != merk[1]:
                return {"fehler": "loeschen"}
            os.remove(merk[0])
        except (OSError, ValueError) as exc:
            logging.warning("Access data file not deleted: %s", exc)
            return {"fehler": "loeschen"}
        return {"ok": True}

    def autostart(self, an):
        if an and konfig.MAC and not mac.fester_ort():
            return {"fehler": "autostart_ort", "autostart": autostart_an()}
        try:
            autostart_setzen(bool(an))
        except OSError as exc:
            logging.error("Autostart: %s", exc)
            return {"fehler": "autostart", "autostart": autostart_an()}
        return {"ok": True, "autostart": autostart_an()}

    def update(self):
        """Der Knopf: erst suchen, und wenn es etwas Neues gibt, einspielen"""
        u = self._updater
        if konfig.MAC and u.neu:                                      # die Mac-App tauscht man selbst aus
            subprocess.Popen(["open", update.SEITE])
            return
        threading.Thread(target=u.einspielen if u.neu and u.kann else u.suche, daemon=True).start()

    def neu_laden(self):
        self._pult.neu_laden()
        return {"ok": True}

    # Debug-Modus
    def debug(self, an):
        try:
            konfig.debug_setzen(an)
        except OSError as exc:
            logging.error("Saving: %s", exc)
            return {"fehler": "speichern", "debug": konfig.debug()}
        konfig.debug_anwenden()
        return {"ok": True, "debug": konfig.debug()}

    def bericht(self):
        """Fehlerbericht als Textdatei speichern, wohin, fragt das System"""
        import webview
        wahl = self._fenster.create_file_dialog(webview.FileDialog.SAVE, save_filename=bericht.dateiname())
        if not wahl:
            return {"abbruch": True}
        try:
            with open(wahl if isinstance(wahl, str) else wahl[0], "w", encoding="utf-8") as f:
                f.write(bericht.erstellen(bericht.protokolle(), stand={**self._pult.stand(), "view": self._ansicht_stand()}))
        except OSError as exc:
            logging.error("Report: %s", exc)
            return {"fehler": "bericht"}
        return {"ok": True}

    def beenden(self):
        """Der Knopf: ganz beenden, auf Windows also nicht nur neben die Uhr legen"""
        logging.info("Quit from the window")
        threading.Timer(0.1, self._beenden).start()                   # erst antworten, dann das Fenster schliessen
        return {"ok": True}

    def usb_reset(self):
        self._pult.midi_freigeben(True)
        try:
            fehler = usb.zuruecksetzen(self._pult.geraet_zuletzt)
        finally:
            self._pult.midi_freigeben(False)                          # verbindet sich danach von selbst neu
        return {"fehler": fehler} if fehler else {"ok": True}


def zeigen(pult, minimiert=False, nach_update=False):
    """Oeffnet das Fenster und kehrt erst beim Beenden zurueck."""
    import webview
    ende, gemeldet = {"ja": False}, threading.Event()
    b = Bruecke(pult)
    with open(ressource("fenster.html"), encoding="utf-8") as f:
        seite = f.read()
    w = webview.create_window("DigiHub-Tracker-Remote-Midi-Tool", html=seite, js_api=b, width=460, height=900, min_size=(400, 560), hidden=minimiert,
                              minimized=minimiert and konfig.MAC, background_color="#0E1218")
    b._fenster = w

    def oeffnen(*_):
        w.show()
        w.restore()

    def zweiter_start():
        oeffnen()
        try:
            w.evaluate_js("laeuftSchon()")
        except Exception:                                             # Seite ist noch nicht fertig geladen
            pass

    def beenden(*_):
        ende["ja"] = True
        b._raum.schliessen()
        w.destroy()

    def neue_version(version):
        if konfig.MAC:
            mac.neue_version_zeigen()
            return
        try:
            icon.notify(f"Version {version} ist da. Zum Aktualisieren das Fenster öffnen." if pult.deutsch else f"Version {version} is available. Open the window to update.")
        except Exception as exc:
            logging.warning("Notification: %s", exc)

    b._updater, b._nach_update, b._beenden = update.Updater(neue_version, beenden), nach_update, beenden
    if nach_update:
        logging.info("Updated to %s", PULT_VERSION)
        update.nach_dem_update()

    def raum_wieder_auf():                                            # war beim letzten Mal an
        if b._ansicht["an"]:
            b._raum.oeffnen(b._ansicht["schirm"])

    w.events.closed += b._raum.schliessen                             # sonst haelt das zweite Fenster das Programm am Leben
    if konfig.MAC:
        def aufraeumen():
            ende["ja"] = True
            b._updater.ende.set()
            pult.stop()                                               # Lampen aus; danach beendet macOS das Programm

        mac.verbinden(oeffnen, zweiter_start, aufraeumen)
        b._updater.start()
        webview.start(raum_wieder_auf)                                # endet, wenn das Fenster geschlossen wird
        b._updater.ende.set()
        return

    def in_den_hintergrund():
        w.hide()
        if gemeldet.is_set():                                         # nur beim ersten Schliessen, sonst nervt es
            return
        gemeldet.set()
        try:
            icon.notify("Das Programm läuft im Hintergrund weiter, das MIDI-Pult bleibt verbunden. Öffnen oder beenden: Symbol neben der Uhr." if pult.deutsch else
                        "The program keeps running in the background, the MIDI desk stays connected. To open or quit it, use the icon next to the clock.")
            logging.info("Background notification shown")
        except Exception as exc:                                      # ohne Hinweis geht es auch
            logging.warning("Notification: %s", exc)

    def schliessen():
        if ende["ja"]:
            return True
        threading.Thread(target=in_den_hintergrund, daemon=True).start()          # nicht aus dem Fenster-Ereignis heraus
        return False
    w.events.closing += schliessen
    from PIL import Image
    import pystray
    icon = pystray.Icon("DigiHubPult", Image.open(ressource("pult.ico")), "DigiHub-Tracker-Remote-Midi-Tool", pystray.Menu(
        pystray.MenuItem(lambda _: "Öffnen" if pult.deutsch else "Open", oeffnen, default=True), pystray.MenuItem(lambda _: "Beenden" if pult.deutsch else "Quit", beenden)))
    b._menue_neu = icon.update_menu
    threading.Thread(target=icon.run, daemon=True).start()
    threading.Thread(target=_auf_zweiten_start_warten, args=(zweiter_start,), daemon=True).start()
    b._updater.start()
    try:
        webview.start(raum_wieder_auf)
    finally:
        b._updater.ende.set()
        WARTET.set()
        icon.stop()
