"""Internet fuer den Bau, wenn WSL selbst keins hat (kommt bei networkingMode=Mirrored vor): Die Verbindungen macht Windows auf.

In WSL:  python3 linux/wsl_netz.py <Windows-python.exe> <Befehl ...>     startet einen Proxy auf 127.0.0.1 und darin den Befehl
Den zweiten Teil (--bruecke Rechner Port) startet das Script selbst, unter Windows."""
import os
import re
import socket
import subprocess
import sys
import threading


def bruecke(rechner, port):
    s = socket.create_connection((rechner, int(port)), 20)
    s.settimeout(None)

    def hin():
        while daten := os.read(0, 65536):
            s.sendall(daten)
        s.shutdown(socket.SHUT_WR)
    threading.Thread(target=hin, daemon=True).start()
    while daten := s.recv(65536):
        while daten:
            daten = daten[os.write(1, daten):]
    os._exit(0)


def kunde(c, python):
    kopf = b""
    while b"\r\n\r\n" not in kopf:
        teil = c.recv(65536)
        if not teil:
            return c.close()
        kopf += teil
    art, ziel, rest = kopf.split(b" ", 2)
    if art == b"CONNECT":
        rechner, port = ziel.decode().rsplit(":", 1)
        erstes, antwort = kopf.split(b"\r\n\r\n", 1)[1], b"HTTP/1.1 200 OK\r\n\r\n"
    else:                                                  # GET http://rechner/pfad: eine Anfrage je Verbindung
        m = re.match(rb"http://([^/:]+)(?::(\d+))?(/.*)?$", ziel)
        rechner, port, antwort = m[1].decode(), (m[2] or b"80").decode(), b""
        zeile, felder = rest.split(b"\r\n", 1)
        felder = re.sub(rb"(?im)^(proxy-)?connection:.*\r\n", b"", felder)
        erstes = art + b" " + (m[3] or b"/") + b" " + zeile + b"\r\nConnection: close\r\n" + felder
    skript = subprocess.run(["wslpath", "-w", os.path.abspath(__file__)], capture_output=True, text=True, check=True).stdout.strip()
    p = subprocess.Popen([python, "-I", skript, "--bruecke", rechner, port], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    c.sendall(antwort)

    def hin():
        try:
            daten = erstes or c.recv(65536)
            while daten:
                p.stdin.write(daten)
                p.stdin.flush()
                daten = c.recv(65536)
        except OSError:
            pass
        p.kill()
    threading.Thread(target=hin, daemon=True).start()
    try:
        while daten := os.read(p.stdout.fileno(), 65536):
            c.sendall(daten)
    except OSError:
        pass
    try:
        c.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    c.close()


def main():
    if sys.argv[1] == "--bruecke":
        import msvcrt
        for n in (0, 1):
            msvcrt.setmode(n, os.O_BINARY)
        return bruecke(*sys.argv[2:4])
    s = socket.create_server(("127.0.0.1", 0), backlog=50)

    def annehmen():
        while True:
            threading.Thread(target=kunde, args=(s.accept()[0], sys.argv[1]), daemon=True).start()
    threading.Thread(target=annehmen, daemon=True).start()
    a = "http://127.0.0.1:%d" % s.getsockname()[1]
    sys.exit(subprocess.run(sys.argv[2:], env={**os.environ, "http_proxy": a, "https_proxy": a, "no_proxy": "127.0.0.1,localhost"}).returncode)


if __name__ == "__main__":
    main()
