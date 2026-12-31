"""Vollbild-Browser fuer die Raum-Ansicht am HDMI-Anschluss. Laeuft in cage, gesteuert vom Programm (pult/ansicht.py) ueber stdin und stdout:
je Zeile {"tu": "seite" | "vorab" | "html" | "skala" | "js", "wert": ...}; nur auf "js" folgt eine Zeile {"wert": true | false | Text} oder {"fehler": "..."}
Meldungen fuer das Protokoll gehen nach stderr, immer ohne den Teil der Adresse hinter dem ? (darin steht die Sitzung)."""
import json
import socket
import socketserver
import sys
import threading
import time
import urllib.parse


def melden(text):
    print("Browser: " + text, file=sys.stderr, flush=True)


class Vermittler(socketserver.ThreadingTCPServer):
    """Steht zwischen Browser und Tracker. WebKit nimmt Live-Bilder (multipart/x-mixed-replace) nur in einem <img> an und bricht sie sonst
    mit "Load failed" ab; die Seite des Trackers liest sie aber selbst. Deshalb heisst die Antwort hier einfach Datenstrom, der Inhalt bleibt gleich.
    Fuer den Browser ist das ein Proxy: Adresse, Anmeldung und Regeln der Seite aendern sich nicht. Er fuehrt nur zum eingestellten Tracker."""
    daemon_threads, allow_reuse_address, ziel = True, True, ""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Weg)

    def handle_error(self, *_):
        exc = sys.exc_info()[1]
        if not isinstance(exc, OSError):
            melden(f"relay: {exc!r}")


class Weg(socketserver.BaseRequestHandler):
    @staticmethod
    def kopf(s):
        """-> (Zeilen bis zur Leerzeile, was danach schon da ist)"""
        roh = b""
        while b"\r\n\r\n" not in roh:
            teil = s.recv(65536)
            if not teil or len(roh) > 262144:
                raise ConnectionError("no header")
            roh += teil
        kopf, _, rest = roh.partition(b"\r\n\r\n")
        return kopf.decode("latin-1").split("\r\n"), rest

    def handle(self):
        s = self.request
        s.settimeout(30)
        zeilen, rest = self.kopf(s)
        art, url, _ = (zeilen[0] + "  ").split(" ", 2)
        u = urllib.parse.urlsplit(url)
        if u.scheme != "http" or not self.server.ziel or u.netloc != self.server.ziel:
            return s.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        try:
            z = socket.create_connection((u.hostname, u.port or 80), timeout=10)
        except OSError as exc:
            melden(f"{u.path}: {exc}")
            return s.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        with z:
            z.settimeout(60)
            felder = [f for f in zeilen[1:] if f.split(":")[0].strip().lower() not in ("connection", "proxy-connection", "keep-alive", "proxy-authorization")]
            z.sendall("\r\n".join([f"{art} {u.path or '/'}{'?' + u.query if u.query else ''} HTTP/1.1", *felder, "Connection: close", "", ""]).encode("latin-1") + rest)
            offen = next((int(f.split(":")[1]) for f in felder if f.lower().startswith("content-length:")), 0) - len(rest)
            while offen > 0:
                teil = s.recv(min(65536, offen))
                if not teil:
                    return
                z.sendall(teil)
                offen -= len(teil)
            self.zurueck(z, s, u.path)

    def zurueck(self, z, s, pfad):
        zeilen, teil = self.kopf(z)
        bild, neu = False, []
        for f in zeilen[1:]:
            name = f.split(":")[0].strip().lower()
            if name in ("connection", "keep-alive"):
                continue
            if name == "content-type" and "multipart/x-mixed-replace" in f.lower():
                bild, f = True, "Content-Type: application/octet-stream"
            neu.append(f)
        if bild or " 200 " not in zeilen[0] + " ":
            melden(f"{pfad}: {zeilen[0]}")
        s.sendall("\r\n".join([zeilen[0], *neu, "Connection: close", "", ""]).encode("latin-1"))
        menge, beginn = 0, time.monotonic()
        try:
            while teil or not menge:
                if teil:
                    s.sendall(teil)
                    menge += len(teil)
                teil = z.recv(65536)
                if not teil:
                    break
        finally:
            if bild:
                melden(f"{pfad}: ended after {time.monotonic() - beginn:.0f} s, {menge // 1000} kB")


def main():
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gdk, GLib, Gtk, WebKit2
    vermittler = Vermittler()
    threading.Thread(target=vermittler.serve_forever, daemon=True).start()
    netz = WebKit2.WebContext.new_ephemeral()                                             # nichts auf die Karte schreiben
    netz.set_preferred_languages(["de-DE" if sys.argv[1:] == ["de"] else "en-GB"])
    netz.get_website_data_manager().set_network_proxy_settings(WebKit2.NetworkProxyMode.CUSTOM,
                                                              WebKit2.NetworkProxySettings.new(f"http://127.0.0.1:{vermittler.server_address[1]}", None))
    sicht = WebKit2.WebView.new_with_context(netz)
    sicht.set_background_color(Gdk.RGBA(0.055, 0.071, 0.094, 1))
    sicht.connect("context-menu", lambda *_: True)

    def abgestuerzt(_, grund):                                                            # systemd startet neu
        melden(f"page stopped: {grund.value_nick}")
        Gtk.main_quit()

    def nicht_geladen(_sicht, _art, adresse, fehler):                                     # keine Fehlerseite, das Programm zeigt den Hinweis
        melden(f"{adresse.split('?')[0]}: {fehler.message}")
        return True
    sicht.connect("web-process-terminated", abgestuerzt)
    sicht.connect("load-failed", nicht_geladen)
    w = Gtk.Window()
    w.set_decorated(False)
    w.fullscreen()
    w.add(sicht)
    w.connect("destroy", Gtk.main_quit)
    w.show_all()
    melden(f"WebKit {WebKit2.get_major_version()}.{WebKit2.get_minor_version()}.{WebKit2.get_micro_version()}")

    def antwort(**d):
        print(json.dumps(d), flush=True)

    def fertig(s, ergebnis):
        try:
            wert = s.evaluate_javascript_finish(ergebnis)
            antwort(wert=wert.to_string() if wert.is_string() else wert.to_boolean())
        except GLib.Error as exc:
            antwort(fehler=exc.message)

    def tun(d):
        tu, wert = d["tu"], d["wert"]
        if tu == "seite":
            vermittler.ziel = urllib.parse.urlsplit(wert).netloc
            sicht.load_uri(wert)
        elif tu == "vorab":                                                               # laeuft in jeder Seite vor deren eigenem Code
            v = sicht.get_user_content_manager()
            v.remove_all_scripts()
            v.add_script(WebKit2.UserScript.new(wert, WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START, None, None))
        elif tu == "html":
            sicht.load_html(wert, None)
        elif tu == "skala":
            sicht.set_zoom_level(wert)
        else:
            sicht.evaluate_javascript(wert, -1, None, None, None, fertig)
        return False

    def lesen():
        for zeile in sys.stdin:
            GLib.idle_add(tun, json.loads(zeile))
        GLib.idle_add(Gtk.main_quit)

    threading.Thread(target=lesen, daemon=True).start()
    Gtk.main()


if __name__ == "__main__":
    main()
