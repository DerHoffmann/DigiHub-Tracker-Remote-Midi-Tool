"""Nur im Bau auf GitHub (tests/bild_probe.sh) und in WSL: das echte bild.py mit echtem WebKit gegen einen nachgestellten Live-Strom.
Gelesen wird er wie auf der Tablet-Seite des Trackers mit fetch(). -> "STROM OK" """
import http.server
import json
import subprocess
import sys
import threading
import time

SEITE = b"""<!doctype html><script>window.menge = 0; (async () => { try { const r = await fetch("/api/preview?room=Saal"), rd = r.body.getReader();
for (;;) { const {value, done} = await rd.read(); if (done) return; window.menge += value.length; } } catch (e) { window.fehler = String(e); } })();</script>"""


class A(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(200)
        if self.path.startswith("/?"):
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            return self.wfile.write(SEITE)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=dhframe")
        self.end_headers()
        try:
            for _ in range(300):
                self.wfile.write(b"--dhframe\r\nContent-Type: image/jpeg\r\nContent-Length: 20000\r\n\r\n" + b"x" * 20000 + b"\r\n")
                self.wfile.flush()
                time.sleep(0.1)
        except OSError:
            pass


t = http.server.ThreadingHTTPServer(("127.0.0.1", 0), A)
threading.Thread(target=t.serve_forever, daemon=True).start()
p = subprocess.Popen([sys.executable, *(sys.argv[1:] or ["/usr/local/lib/digihub-box/bild.py"]), "de"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def senden(tu, wert):
    p.stdin.write(json.dumps({"tu": tu, "wert": wert}) + "\n")
    p.stdin.flush()


senden("vorab", "window.vorab = 1")
senden("skala", 1.5)
senden("werte", True)
senden("seite", f"http://127.0.0.1:{t.server_port}/?desk=x&room=Saal#tablet")
d = {}
for _ in range(20):
    time.sleep(1)
    senden("js", "JSON.stringify({menge: window.menge, fehler: window.fehler, vorab: window.vorab, zoom: devicePixelRatio})")
    zeile = json.loads(p.stdout.readline())
    d = json.loads(zeile.get("wert") or "{}")
    if d.get("menge", 0) > 200_000 or d.get("fehler"):
        break
print(d, flush=True)
print("STROM OK" if d.get("menge", 0) > 200_000 and d.get("vorab") == 1 and d.get("zoom") == 1.5 else "STROM FEHLT", flush=True)
p.stdin.close()
p.wait(10)
