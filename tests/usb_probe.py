"""Stream Deck am echten USB-Zugang von Linux: Der Kernel bekommt ueber /dev/uhid ein virtuelles Geraet, das fertige Programm muss es finden,
als Benutzer ohne besondere Rechte bemalen und Tasten lesen.   sudo python3 tests/usb_probe.py PROGRAMM   (braucht das Kernelmodul uhid)"""
import http.server
import json
import os
import select
import struct
import subprocess
import sys
import tempfile
import threading
import time

# (Produkt, Tasten, Vorspann der Tastenmeldung, ID der Einstellungen)
GERAETE = {"Mini": (0x63, 6, b"\x01"), "15 Tasten": (0x80, 15, b"\x01\x00\x0f\x00")}
# Meldung 1 = Tasten, 2 = Bilder, dazu Einstellungen 3 und 5 (herstellereigene Seite)
BESCHREIBUNG = bytes.fromhex("050c0901a1010901" "0600ff" "8501" "1500" "26ff00" "7508" "961002" "0901" "8102" "8502" "96ff03" "0902" "9102" "8503" "951f" "0903" "b102" "8505" "9510" "0905" "b102" "850b" "9510" "090b" "b102" "c0")
STAND = {"rev": "a", "lamps": "db" + "." * 78, "name": "Probe", "room": "Raum", "room_ok": True, "running": False, "screen": {"keys": {"0": "Start", "1": "Stopp: gestoppt"}}}
BEFEHLE = []


class Tracker(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/pult/befehl":
            BEFEHLE.append(d["key"])
        elif self.path == "/pult/status":
            Tracker.gemeldet = d
        roh = json.dumps({"rev": "a", "keys": {"0": {"fn": "start", "color": "green"}, "1": {"fn": "stop", "color": "red"}}} if self.path == "/pult/belegung" else STAND).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)


class Virtuell:
    def __init__(self, pid):
        self.fd, self.bilder, self.hell = os.open("/dev/uhid", os.O_RDWR | os.O_CLOEXEC), {}, None
        # UHID_CREATE2: Name, Ort, Seriennummer, Laenge, Bus USB, Hersteller, Produkt, Version, Land, Beschreibung
        self._raus(struct.pack("<I128s64s64sHHIIII", 11, b"Stream Deck Probe", b"probe", b"", len(BESCHREIBUNG), 3, 0x0FD9, pid, 0x100, 0) + BESCHREIBUNG)
        self.ende = False
        self.faden = threading.Thread(target=self._lesen, daemon=True)
        self.faden.start()

    def weg(self):
        """ausstecken"""
        self._raus(struct.pack("<I", 1))                              # UHID_DESTROY
        self.ende = True
        self.faden.join()
        os.close(self.fd)

    def _raus(self, d):
        os.write(self.fd, d)

    def _lesen(self):
        while not self.ende:
            if not select.select([self.fd], [], [], 0.2)[0]:
                continue
            d = os.read(self.fd, 4380)
            art = struct.unpack_from("<I", d)[0]
            if art == 6:                                              # OUTPUT: Daten, Laenge
                n = struct.unpack_from("<H", d, 4 + 4096)[0]
                p = d[4:4 + n]
                k, ende = (p[5] - 1, p[4]) if p[1] == 1 else (p[2], p[3])
                if p[1] and ende:
                    self.bilder[k] = self.bilder.get(k, 0) + 1
            elif art == 9:                                            # GET_REPORT
                self._raus(struct.pack("<IIHH4096s", 10, struct.unpack_from("<I", d, 4)[0], 0, 0, b""))
            elif art == 13:                                           # SET_REPORT
                nr, rnum, _, n = struct.unpack_from("<IBBH", d, 4)
                p = d[12:12 + n]
                if p[0] == 5:
                    self.hell = p[5]
                elif p[:2] == b"\x03\x08":
                    self.hell = p[2]
                self._raus(struct.pack("<IIH", 14, nr, 0))

    def druck(self, k, an, anzahl, vorspann):
        d = vorspann + bytes(an and i == k for i in range(anzahl))
        self._raus(struct.pack("<IH4096s", 12, len(d), d))            # UHID_INPUT2


def bis(fn, zeit=15):
    ende = time.time() + zeit
    while time.time() < ende:
        if fn():
            return True
        time.sleep(0.05)
    return False


def main():
    programm, schlecht = [os.path.abspath(a) if os.path.exists(a) else a for a in sys.argv[1:]], 0
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Tracker)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    for name, (pid, anzahl, vorspann) in GERAETE.items():
        def pruefe(was, ok):
            nonlocal schlecht
            schlecht |= not ok
            print("ok    " if ok else "FEHLER", f"{name}: {was}", flush=True)
        BEFEHLE.clear()
        Tracker.gemeldet = {}
        g = Virtuell(pid)
        time.sleep(2)
        ordner = tempfile.mkdtemp(prefix="dh_usb_")
        env = {**os.environ, "DIGIHUB_PULT_ORDNER": ordner, "HOME": ordner}
        subprocess.run([*programm, "--ip", "127.0.0.1", "--port", str(s.server_address[1])], input=b"geheim\n", env=env, check=True)
        subprocess.run(["chown", "-R", "nobody:audio", ordner], check=True)
        p = subprocess.Popen(["setpriv", "--reuid=nobody", "--regid=audio", "--clear-groups", *programm, "--service"], env=env)
        try:
            pruefe("gefunden, ohne Administratorrechte", bis(lambda: getattr(Tracker, "gemeldet", {}).get("model", "").startswith("Elgato") and Tracker.gemeldet["fields"].count("1") == anzahl))
            pruefe("alle Tasten bemalt", bis(lambda: len(g.bilder) == anzahl))
            pruefe("Helligkeit gesetzt", bis(lambda: g.hell == 100))
            time.sleep(2)
            g.druck(0, True, anzahl, vorspann)
            time.sleep(0.2)
            g.druck(0, False, anzahl, vorspann)
            pruefe("Tastendruck kommt beim Tracker an", bis(lambda: BEFEHLE == [0]))
            g.druck(1, True, anzahl, vorspann)
            time.sleep(0.4)
            g.druck(1, False, anzahl, vorspann)
            time.sleep(1)
            pruefe("kurzer Druck auf Stopp macht nichts", BEFEHLE == [0])
            g.druck(1, True, anzahl, vorspann)
            pruefe("Stopp nach 1 Sekunde", bis(lambda: BEFEHLE == [0, 1]))
        finally:
            p.terminate()
            p.wait(10)
            g.weg()
        time.sleep(1)
    sys.exit(schlecht)


if __name__ == "__main__":
    main()
