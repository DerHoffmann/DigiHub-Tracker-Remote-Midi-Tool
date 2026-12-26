"""DigiHub-Tracker-Remote-Midi-Tool: verbindet ein MIDI-Pult mit dem DigiHub Tracker.

Windows:       DigiHub-Tracker-Remote-Midi-Tool.exe (Fenster, laeuft neben der Uhr weiter);  --minimiert startet ohne Fenster
Linux, Raspberry Pi:  digihub-pult --dienst (ohne Fenster, siehe linux/install.sh)
Einrichten ohne Fenster:  --import pult.json   oder   --ip 192.168.1.10 --port 8100 (Schluessel wird abgefragt)"""

import argparse
import logging
import logging.handlers
import os
import signal
import sys
import threading

from pult import PULT_VERSION, konfig
from pult.kern import Pult


def protokoll(datei):
    ziele = [logging.StreamHandler()] if sys.stderr else []
    if datei:
        os.makedirs(konfig.ordner(), exist_ok=True)
        ziele.append(logging.handlers.RotatingFileHandler(os.path.join(konfig.ordner(), "pult.log"), maxBytes=500_000, backupCount=1, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=ziele)


def midi_oeffnen():
    from pult.midi import Midi
    try:
        return Midi()
    except Exception as exc:                                # rtmidi hat eigene Fehlerklassen
        sys.exit(f"MIDI ist auf diesem Geraet nicht verfuegbar ({exc}).")


def main():
    p = argparse.ArgumentParser(prog="digihub_pult", description="DigiHub-Tracker-Remote-Midi-Tool")
    p.add_argument("--version", action="version", version=PULT_VERSION)
    p.add_argument("--dienst", action="store_true", help="ohne Fenster laufen (Linux, Raspberry Pi)")
    p.add_argument("--minimiert", action="store_true", help="Windows: nur neben der Uhr starten")
    p.add_argument("--import", dest="datei", metavar="PULT.JSON", help="Zugangsdaten aus dem Tracker uebernehmen")
    p.add_argument("--ip")
    p.add_argument("--port", type=int, default=8100)
    p.add_argument("--geraete", action="store_true", help="MIDI-Geraete anzeigen")
    a = p.parse_args()
    if a.datei or a.ip:
        import getpass
        try:
            d = konfig.import_datei(a.datei) if a.datei else {"ip": a.ip, "port": a.port, "schluessel": getpass.getpass("Schluessel: ").strip()}
            konfig.speichern(d["ip"], d["port"], konfig.laden()["midi"], d["schluessel"])
        except ValueError:
            sys.exit("Das ist keine gueltige pult.json oder Adresse.")
        print("Gespeichert." + (" Bitte die pult.json jetzt loeschen, der Schluessel steht lesbar darin." if a.datei else ""))
        return
    if a.geraete:
        for name, ok in midi_oeffnen().geraete():
            print(name if ok else f"{name} (nicht unterstuetzt)")
        return
    if a.dienst or not konfig.WINDOWS:
        if not konfig.einzeln():
            sys.exit("DigiHub-Tracker-Remote-Midi-Tool laeuft schon.")
        protokoll(False)                                    # der Dienst schreibt ins Journal
        pult, halt = Pult(midi_oeffnen()), threading.Event()
        for s in (signal.SIGINT, signal.SIGTERM):
            signal.signal(s, lambda *_: halt.set())
        pult.start()
        while not halt.wait(1.0):
            pass
        pult.stop()
        return
    from pult import fenster
    if fenster.schon_offen(zeigen=not a.minimiert):
        return
    protokoll(True)
    pult = Pult(midi_oeffnen())
    pult.start()
    try:
        fenster.zeigen(pult, a.minimiert)
    finally:
        pult.stop()


if __name__ == "__main__":
    main()
