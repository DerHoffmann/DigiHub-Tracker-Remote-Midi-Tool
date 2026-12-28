"""Startet das fertige Mac-Programm gegen einen nachgestellten Tracker und ein nachgestelltes MIDI-Pult (virtuelle Anschluesse).

python tests/mac_probe.py <Programm.app> <Ordner fuer Bilder und Protokoll>      nur fuer den Bau auf GitHub gedacht"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time

import rtmidi
from AppKit import NSRunningApplication

from test_pult import Tracker, bis                         # zuerst: setzt den Suchpfad
from midi_pulte import apc_mini_mk2 as profil
from pult import mac

APP, ZIEL = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
EXE = os.path.join(APP, "Contents", "MacOS", os.path.basename(APP)[:-4])
ORDNER = os.path.expanduser("~/Library/Application Support/DigiHub-Tracker-Remote-Midi-Tool")
NAME = "APC mini mk2 Control"
AUS, GRUEN, ROT = (profil.lampe(*x)[0][9:-1] for x in ((0, "green", "aus"), (0, "green", "schwach"), (1, "red", "hell")))      # Farbwerte aus dem SysEx
schlecht = []


def pruefe(was, ok):
    print("ok    " if ok else "FEHLER", was, flush=True)
    if not ok:
        schlecht.append(was)


def bild(name):
    subprocess.run(["screencapture", "-x", os.path.join(ZIEL, name + ".png")], timeout=30, check=False)


class Geraet:
    def __init__(self):
        self.sendet, self.hoert, self.led = rtmidi.MidiOut(), rtmidi.MidiIn(), {}
        self.hoert.ignore_types(sysex=False)
        self.hoert.set_callback(self.lampe)
        self.sendet.open_virtual_port(NAME)
        self.hoert.open_virtual_port(NAME)

    def lampe(self, ereignis, _):
        m = list(ereignis[0])
        if m[:5] == [0xF0, 0x47, 0x7F, 0x4F, 0x24]:
            self.led[m[7]] = m[9:-1]

    def druecken(self, note):
        self.sendet.send_message([0x90, note, 127])
        self.sendet.send_message([0x80, note, 0])

    def ausstecken(self):
        for m in (self.sendet, self.hoert):
            m.close_port()
            m.delete()


def laeuft():
    return list(NSRunningApplication.runningApplicationsWithBundleIdentifier_(mac.KENNUNG))


def prozesse():
    return subprocess.run(["pgrep", "-f", EXE], capture_output=True, text=True).stdout.split()


os.makedirs(ZIEL, exist_ok=True)
t = Tracker()
threading.Thread(target=t.serve_forever, daemon=True).start()
geraet = Geraet()
zugang = os.path.join(ZIEL, "pult.json")
with open(zugang, "w", encoding="utf-8") as f:
    json.dump({"ip": "127.0.0.1", "port": t.server_address[1], "schluessel": "geheim"}, f)
subprocess.run([EXE, "--import", zugang], check=True, timeout=60)
with open(os.path.join(ORDNER, "einstellungen.json"), encoding="utf-8") as f:
    pruefe("Schluessel steht nicht in der Datei", "geheim" not in f.read())

try:
    subprocess.run(["open", APP], check=True, timeout=60)
    pruefe("verbunden, Schluessel aus dem Schluesselbund", bis(lambda: t.gemeldet, 60))
    pruefe("Pult erkannt", bis(lambda: t.gemeldet.get("device") == NAME, 10))
    # Lampentest abwarten: Start gruen und schwach, Stopp rot und hell
    pruefe("Lampen", bis(lambda: geraet.led.get(56) == GRUEN and geraet.led.get(57) == ROT, 10))
    geraet.druecken(56)
    pruefe("Taste kommt an", bis(lambda: t.befehle == [(0, "a", False)], 5))
    time.sleep(3)
    bild("1-fenster")

    geraet.ausstecken()
    pruefe("Ausstecken bemerkt", bis(lambda: t.gemeldet.get("device") == "", 10))
    geraet = Geraet()
    pruefe("Einstecken bemerkt", bis(lambda: t.gemeldet.get("device") == NAME, 10))
    pruefe("Lampen nach dem Einstecken", bis(lambda: geraet.led.get(57) == ROT, 10))

    r = subprocess.run([EXE], timeout=60, check=False)
    pruefe("zweiter Start beendet sich", r.returncode == 0 and len(prozesse()) == 1)
    time.sleep(2)
    bild("2-zweiter-start")

    pruefe("beenden angenommen", bool(laeuft()) and laeuft()[0].terminate())
    pruefe("beendet", bis(lambda: not prozesse(), 20))
    pruefe("Lampen aus", bis(lambda: geraet.led.get(56) == AUS and geraet.led.get(57) == AUS, 3))

    # wie beim Anmelden: minimiert, der zweite Start holt es hervor
    for p in prozesse():                                     # haengt es, soll der naechste Teil trotzdem echt sein
        os.kill(int(p), 9)
    time.sleep(1)
    t.gemeldet, starter = {}, subprocess.Popen([EXE, "--minimized"])
    pruefe("Start minimiert verbindet", bis(lambda: t.gemeldet.get("device") == NAME, 60))
    time.sleep(2)
    bild("3-minimiert")
    subprocess.run([EXE], timeout=60, check=False)
    time.sleep(3)
    bild("4-fenster-hervorgeholt")
    pruefe("laeuft minimiert und wieder geoeffnet weiter", starter.poll() is None and t.gemeldet.get("device") == NAME)
    # Fenster schliessen wie mit dem roten Knopf
    r = subprocess.run(["osascript", "-e", f'tell application "System Events" to tell (first process whose bundle identifier is "{mac.KENNUNG}") to click (first button of window 1 whose subrole is "AXCloseButton")'],
                       capture_output=True, text=True, timeout=60)
    print("Schliessen:", r.stdout, r.stderr)
    try:
        pruefe("Schliessen beendet das Programm", starter.wait(20) == 0)
        pruefe("Lampen aus (2)", bis(lambda: geraet.led.get(57) == AUS, 3))
    except subprocess.TimeoutExpired:
        pruefe("Schliessen beendet das Programm", False)
        starter.kill()
finally:
    log = os.path.join(ORDNER, "pult.log")
    if os.path.exists(log):
        shutil.copy(log, ZIEL)
        with open(log, encoding="utf-8") as f:
            print(f.read())
sys.exit(f"Fehler: {schlecht}" if schlecht else 0)
