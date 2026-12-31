"""DigiHub-Tracker-Remote-Midi-Tool: verbindet ein MIDI-Pult mit dem DigiHub Tracker.

Windows:       DigiHub-Tracker-Remote-Midi-Tool.exe (Fenster, laeuft neben der Uhr weiter);  --minimized startet ohne Fenster
Mac:           DigiHub-Tracker-Remote-Midi-Tool.app (Fenster, laeuft minimiert im Dock weiter)
Linux, Raspberry Pi:  digihub-pult --service (ohne Fenster, siehe linux/install.sh)
Einrichten ohne Fenster:  --setup (Linux, gefuehrt),  --import pult.json   oder   --ip 192.168.1.10 --port 8100 (Schluessel wird abgefragt)"""

import argparse
import logging
import logging.handlers
import os
import signal
import sys
import threading

from pult import PULT_VERSION, konfig
from pult.kern import Pult

FENSTER = konfig.WINDOWS or konfig.MAC


def protokoll(datei):
    ziele = [logging.StreamHandler()] if sys.stderr else []
    if datei:
        os.makedirs(konfig.ordner(), exist_ok=True)
        ziele.append(logging.handlers.RotatingFileHandler(os.path.join(konfig.ordner(), "pult.log"), maxBytes=2_000_000, backupCount=1, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=ziele)
    for fremd in ("PIL", "pywebview", "comtypes", "asyncio"):          # im Debug-Modus nur das eigene Programm
        logging.getLogger(fremd).setLevel(logging.INFO)
    konfig.debug_anwenden()
    logging.info("Version %s", PULT_VERSION)


def midi_oeffnen():
    from pult.midi import Midi
    from pult.streamdeck import Geraete, OhneMidi, suchen
    try:
        return Geraete(Midi())
    except Exception as exc:                                # rtmidi hat eigene Fehlerklassen
        if suchen():                                        # ein Stream Deck braucht kein MIDI
            return Geraete(OhneMidi())
        sys.exit(f"MIDI is not available on this device ({exc}).")


def main():
    p = argparse.ArgumentParser(prog="digihub_pult", description="DigiHub-Tracker-Remote-Midi-Tool")
    p.add_argument("--version", action="version", version=PULT_VERSION)
    p.add_argument("--service", "--dienst", dest="dienst", action="store_true", help="run without a window (Linux, Raspberry Pi)")
    p.add_argument("--minimized", "--minimiert", dest="minimiert", action="store_true", help="Windows, Mac: start without opening the window")
    p.add_argument("--import", dest="datei", metavar="PULT.JSON", help="import the access data from the tracker")
    p.add_argument("--ip")
    p.add_argument("--port", type=int, default=8100)
    p.add_argument("--profile", type=int, choices=konfig.PROFILE, help="use this profile, also after a restart; with --import or --ip: save the access data there")
    p.add_argument("--devices", "--geraete", dest="geraete", action="store_true", help="list MIDI devices")
    p.add_argument("--after-update", dest="nach_update", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--setup", action="store_true", help="Linux: set up step by step in the terminal")
    p.add_argument("--box", action="store_true", help=argparse.SUPPRESS)          # Weboberflaeche im Raspberry-Pi-Image
    p.add_argument("--screen", action="store_true", help=argparse.SUPPRESS)       # Raum-Ansicht am HDMI-Anschluss, laeuft in cage
    p.add_argument("--reset-password", dest="neues_passwort", action="store_true", help="Raspberry Pi image: new password for the setup page and the hotspot")
    p.add_argument("--web-port", dest="web_port", action="store_true", help="Raspberry Pi image: change the port of the setup page")
    p.add_argument("--web-info", dest="web_info", nargs="?", const="zeigen", choices=("zeigen", "fragen"), help=argparse.SUPPRESS)          # QR-Code und Adresse; fragen: am Ende von install.sh
    p.add_argument("--debug", choices=("on", "off"), help="detailed log, applies at once and stays on until it is turned off")
    p.add_argument("--report", action="store_true", help="print a debug report without keys, PINs and passwords")
    p.add_argument("--menu", action="store_true", help="Linux: change settings, status, autostart")
    a = p.parse_args()
    if a.debug:
        if FENSTER:
            konfig.debug_setzen(a.debug == "on")
        else:
            from pult import einrichten
            einrichten.debug_setzen(a.debug == "on")
        print(f"Debug mode {a.debug}.")
        return
    if a.report:
        from pult import bericht
        if not FENSTER:
            from pult import box
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(bericht.erstellen(bericht.protokolle()) if FENSTER else box.bericht_text())
        return
    if a.setup or a.menu:
        if FENSTER:
            sys.exit("Only for Linux. Please use the window.")
        from pult import einrichten
        sys.exit(einrichten.starten(lambda: midi_oeffnen().geraete(), menue=a.menu))
    if a.web_port or a.web_info:
        from pult import einrichten
        if FENSTER or not os.path.isdir(einrichten.BOX):
            sys.exit("Only for the Raspberry Pi image. There is no setup page elsewhere.")
        sys.exit(einrichten.web_zeigen(a.web_info == "fragen") if a.web_info else einrichten.web_port_aendern())
    if a.neues_passwort:
        if FENSTER or not os.path.isdir("/usr/local/lib/digihub-box"):
            sys.exit("Only for the Raspberry Pi image. There is no password elsewhere.")
        import getpass
        from pult import box
        try:
            fehler = box.passwort_im_terminal(getpass.getpass)
        except (EOFError, KeyboardInterrupt):
            fehler = "Cancelled."
        if fehler:
            sys.exit(fehler + " Nothing was changed." if "saved" not in fehler else fehler)
        print("Done. The new password applies to the setup page and the hotspot, all other settings are kept.")
        return
    if a.screen:
        if FENSTER:
            sys.exit("Only for the Raspberry Pi image.")
        from pult import ansicht
        protokoll(False)
        sys.exit(ansicht.am_hdmi())
    if a.box:
        if FENSTER:
            sys.exit("Only for the Raspberry Pi image.")
        from pult import box
        protokoll(False)
        box.starten()
        return
    if a.profile and not (a.datei or a.ip):
        konfig.profil_waehlen(a.profile)
        print(f"Profile {a.profile} selected. Restart the program if it is running.")
        return
    if a.datei or a.ip:
        import getpass
        try:
            d = konfig.import_datei(a.datei) if a.datei else {"ip": a.ip, "port": a.port, "schluessel": getpass.getpass("Key: ").strip()}
            konfig.speichern(d["ip"], d["port"], konfig.laden()["midi"], d["schluessel"], a.profile)
            if a.profile:
                konfig.profil_waehlen(a.profile)
        except ValueError:
            sys.exit("This is not a valid pult.json or address.")
        print("Saved." + (" Please delete pult.json now, it contains the key in plain text." if a.datei else ""))
        return
    if a.geraete:
        for name, ok in midi_oeffnen().geraete():
            print(name if ok else f"{name} (not supported)")
        return
    if a.dienst or not FENSTER:
        if not konfig.einzeln():
            sys.exit("DigiHub-Tracker-Remote-Midi-Tool is already running.")
        protokoll(False)                                    # der Dienst schreibt ins Journal
        pult, halt = Pult(midi_oeffnen(), deutsch=konfig.deutsch_ohne_fenster()), threading.Event()
        for s in (signal.SIGINT, signal.SIGTERM):
            signal.signal(s, lambda *_: halt.set())
        pult.start()
        ablage, stand = os.environ.get("RUNTIME_DIRECTORY"), None
        while not halt.wait(1.0):
            pult.deutsch = konfig.deutsch_ohne_fenster()    # geaenderte Sprache gilt ohne Neustart
            konfig.debug_anwenden()
            if ablage:                                      # fuer die Weboberflaeche im Raspberry-Pi-Image
                from pult import box
                try:
                    stand = box.stand_schreiben(pult, ablage, stand)
                except OSError as exc:
                    logging.warning("Status: %s", exc)
                    ablage = None
        pult.stop()
        return
    from pult import fenster
    if a.nach_update:
        fenster.auf_ende_warten()
    if fenster.schon_offen(zeigen=not a.minimiert):
        return
    protokoll(True)
    pult = Pult(midi_oeffnen(), deutsch=fenster.deutsch())
    pult.start()
    try:
        fenster.zeigen(pult, a.minimiert, a.nach_update)
    finally:
        pult.stop()


if __name__ == "__main__":
    main()
