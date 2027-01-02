"""Vollbild-Browser fuer die Raum-Ansicht am HDMI-Anschluss. Laeuft in cage, gesteuert vom Programm (pult/ansicht.py) ueber stdin und stdout:
je Zeile {"tu": "seite" | "vorab" | "html" | "skala" | "guete" | "werte" | "js", "wert": ...}; nur auf "js" folgt eine Zeile {"wert": true | false | Text} oder {"fehler": "..."}
Meldungen fuer das Protokoll gehen nach stderr, immer ohne den Teil der Adresse hinter dem ? (darin steht die Sitzung)."""
import ctypes
import json
import os
import socket
import socketserver
import sys
import tempfile
import threading
import time
import urllib.parse

import werte

# Zaehlt, was von den Live-Bildern wirklich angezeigt wird. -> [Anzahl, Breite, Hoehe]
GEZEIGT = """(() => { if (!window.__dhZahl) { window.__dhZahl = [0, 0, 0]; document.addEventListener("load", e => { const b = e.target;
  if (b.tagName === "IMG" && b.closest("#tr-pic")) window.__dhZahl = [window.__dhZahl[0] + 1, b.naturalWidth, b.naturalHeight]; }, true); } return JSON.stringify(window.__dhZahl); })()"""


def melden(text):
    print("Browser: " + text, file=sys.stderr, flush=True)


class Vermittler(socketserver.ThreadingTCPServer):
    """Steht zwischen Browser und Tracker. WebKit nimmt Live-Bilder (multipart/x-mixed-replace) nur in einem <img> an und bricht sie sonst
    mit "Load failed" ab; die Seite des Trackers liest sie aber selbst. Deshalb heisst die Antwort hier einfach Datenstrom, der Inhalt bleibt gleich.
    Fuer den Browser ist das ein Proxy: Adresse, Anmeldung und Regeln der Seite aendern sich nicht. Er fuehrt nur zum eingestellten Tracker."""
    daemon_threads, allow_reuse_address, ziel = True, True, ""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Weg)
        self.strom, self.guete, self.gezeigt = werte.Strom(), werte.Guete(), lambda: {}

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
        felder = [f for f in zeilen[1:] if f.split(":")[0].strip().lower() not in ("connection", "proxy-connection", "keep-alive", "proxy-authorization")]

        def verbinden(zeit=10):
            z = socket.create_connection((u.hostname, u.port or 80), timeout=zeit)
            z.settimeout(60)
            frage = u.query + (f"&height={self.server.guete.hoehe}" if u.path == "/api/preview" else "")          # gewuenschte Groesse, ein aelterer Tracker beachtet das nicht
            z.sendall("\r\n".join([f"{art} {u.path or '/'}{'?' + frage if frage else ''} HTTP/1.1", *felder, "Connection: close", "", ""]).encode("latin-1") + rest)
            return z
        try:
            z = verbinden()
        except OSError as exc:
            melden(f"{u.path}: {exc}")
            return s.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        with z:
            offen = next((int(f.split(":")[1]) for f in felder if f.lower().startswith("content-length:")), 0) - len(rest)
            while offen > 0:
                teil = s.recv(min(65536, offen))
                if not teil:
                    return
                z.sendall(teil)
                offen -= len(teil)
            self.zurueck(z, s, u.path, verbinden)

    def andere_groesse(self, verbinden):
        """Der Browser merkt davon nichts: Sein Strom geht mit den Bildern der neuen Verbindung weiter. -> (Verbindung, Anfang, Hoehe) oder None"""
        z = None
        try:
            z = verbinden(4)
            z.settimeout(5)
            zeilen, teil = self.kopf(z)
            hoehe = self.hoehe(zeilen)
            if " 200 " in zeilen[0] + " " and hoehe:
                z.settimeout(60)
                return z, teil, hoehe
            melden(f"other size: {zeilen[0]}")
        except OSError as exc:
            melden(f"other size: {exc}")
        if z:
            z.close()
        return None

    @staticmethod
    def hoehe(zeilen):
        """Ein Tracker, der mehrere Groessen kann, nennt hier die gelieferte"""
        return next((int(f.split(":")[1]) for f in zeilen[1:] if f.lower().startswith("x-dh-height:") and f.split(":")[1].strip().isdigit()), None)

    def zurueck(self, z, s, pfad, verbinden):
        zeilen, teil = self.kopf(z)
        bild, trenn, neu = False, b"", []
        for f in zeilen[1:]:
            name = f.split(":")[0].strip().lower()
            if name in ("connection", "keep-alive"):
                continue
            if name == "content-type" and "multipart/x-mixed-replace" in f.lower():
                trenn = b"--" + f.partition("boundary=")[2].split(";")[0].strip(' "').encode("latin-1") + b"\r\n"
                bild, f = True, "Content-Type: application/octet-stream"
            neu.append(f)
        if bild or " 200 " not in zeilen[0] + " ":
            melden(f"{pfad}: {zeilen[0]}")
        s.sendall("\r\n".join([zeilen[0], *neu, "Connection: close", "", ""]).encode("latin-1"))
        menge, beginn, strom, schon = 0, time.monotonic(), self.server.strom, b""
        guete, erste, versuch = self.server.guete, z, 0.0
        if bild:
            strom.neu()
            gewuenscht = guete.hoehe
            guete.begonnen(self.hoehe(zeilen), time.monotonic())
        try:
            while True:
                if teil:
                    da = time.monotonic()
                    if bild:
                        strom.stueck(teil, da)
                    menge += len(teil)
                    if schon:                                                             # dieser Anfang ist schon beim Browser
                        n = min(len(schon), len(teil))
                        if teil[:n] != schon[:n]:
                            raise ConnectionError("unexpected separator")
                        teil, schon = teil[n:], schon[n:]
                    s.sendall(teil)
                    if bild and strom.fertig():
                        # WebKit gibt der Seite das letzte Stueck erst, wenn das naechste kommt: jedes Bild kaeme ein Bild zu spaet. Deshalb geht
                        # die Trennzeile, mit der das naechste Bild beginnt, gleich hinterher
                        time.sleep(0.004)
                        s.sendall(trenn)
                        schon = trenn
                        guete.pruefen(strom.stand(da), self.server.gezeigt().get("gezeigt"), da)
                        if guete.hoehe != gewuenscht and guete.ist is not None and da >= versuch:
                            neue = self.andere_groesse(verbinden)
                            if neue:
                                melden(f"{pfad}: {gewuenscht}p -> {guete.hoehe}p")
                                z.close()
                                z, teil, gewuenscht = neue[0], neue[1], guete.hoehe
                                strom.neu()
                                guete.begonnen(neue[2], time.monotonic())
                                continue
                            versuch = time.monotonic() + 30
                    if bild:
                        strom.gewartet(time.monotonic() - da)
                teil = z.recv(65536)
                if not teil:
                    break
        finally:
            if z is not erste:
                z.close()
            if bild:
                melden(f"{pfad}: ended after {time.monotonic() - beginn:.0f} s, {menge // 1000} kB")


EGL_NONE, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT = 0x3038, 0x3040, 4
OHNE = os.path.join(tempfile.gettempdir(), "digihub-ohne-grafik")          # bis zum naechsten Start des Geraets, siehe abgestuerzt()


def mit_es2(werte_):
    """Liste fuer eglChooseConfig (Paare, am Ende EGL_NONE), ergaenzt um die Angabe, die GTK 3 vergisst"""
    paare = list(werte_)
    return paare if EGL_RENDERABLE_TYPE in paare[::2] else [EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, *paare]


def grafikchip():
    """GTK 3 fragt unter Wayland nach Bildformaten, ohne zu sagen, wofuer. Das heisst dann OpenGL ES 1, und das gibt es auf dem Pi nicht mehr: GTK findet
    nichts, und WebKit zeichnet alles mit dem Prozessor. Behoben in GTK (Commit 386e7cb0), aber noch in keiner Version; siehe raspberrypi/trixie-feedback 132.
    Muss vor GTK laufen. libepoxy ruft EGL ueber einen Zeiger auf, den wir auf unsere Funktion stellen. GDK_GL: Ein Pi 3 kann nur OpenGL ES 2."""
    if os.path.exists(OHNE):
        return melden("drawing without the graphics chip, the page had stopped with it")
    os.environ.setdefault("GDK_GL", "gles")
    art = ctypes.CFUNCTYPE(ctypes.c_uint, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int))
    try:
        echt = art(("eglChooseConfig", ctypes.CDLL("libEGL.so.1")))
        zeiger = ctypes.c_void_p.in_dll(ctypes.CDLL("libepoxy.so.0"), "epoxy_eglChooseConfig")
    except (OSError, AttributeError, ValueError) as exc:
        return melden(f"graphics chip: {exc}")

    def waehlen(anzeige, liste, aus, platz, anzahl):
        alt = []
        while liste and liste[len(alt)] != EGL_NONE:
            alt += [liste[len(alt)], liste[len(alt) + 1]]
        neu = [*mit_es2(alt), EGL_NONE]
        return echt(anzeige, (ctypes.c_int * len(neu))(*neu), aus, platz, anzahl)
    grafikchip.halten = art(waehlen)                                                      # sonst raeumt Python die Funktion weg
    zeiger.value = ctypes.cast(grafikchip.halten, ctypes.c_void_p).value


def main():
    grafikchip()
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
        if messer.chip and grund == WebKit2.WebProcessTerminationReason.CRASHED:          # lieber langsam als gar kein Bild
            open(OHNE, "w").close()
        Gtk.main_quit()

    def nicht_geladen(_sicht, _art, adresse, fehler):                                     # keine Fehlerseite, das Programm zeigt den Hinweis
        melden(f"{adresse.split('?')[0]}: {fehler.message}")
        return True
    sicht.connect("web-process-terminated", abgestuerzt)
    sicht.connect("load-failed", nicht_geladen)
    w = Gtk.Window()
    w.set_decorated(False)
    w.fullscreen()
    flaeche, tafel = Gtk.Overlay(), Gtk.Label(xalign=0, selectable=False)                 # Messwerte im Debug-Modus, liegen ueber der Seite
    flaeche.add(sicht)
    tafel.set_halign(Gtk.Align.START)
    tafel.set_valign(Gtk.Align.END)
    tafel.set_no_show_all(True)
    stil = Gtk.CssProvider()
    stil.load_from_data(b"label { font-family: 'DejaVu Sans Mono', monospace; font-size: %dpx; color: #E6EAF0; background: rgba(0,0,0,.78); padding: 10px 14px; }"
                        % max(11, min(28, (Gdk.Display.get_default().get_monitor(0).get_geometry().height if Gdk.Display.get_default().get_n_monitors() else 1080) // 64)))
    tafel.get_style_context().add_provider(stil, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    flaeche.add_overlay(tafel)
    flaeche.set_overlay_pass_through(tafel, True)
    w.add(flaeche)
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

    def gezaehlt(s, ergebnis):
        try:
            messer.seite(*json.loads(s.evaluate_javascript_finish(ergebnis).to_string()))
        except (GLib.Error, TypeError, ValueError):                                       # Seite laedt gerade
            pass

    def zaehlen():
        if messer.an.is_set() or not vermittler.guete.wahl and vermittler.guete.ist is not None:
            sicht.evaluate_javascript(GEZEIGT, -1, None, None, None, gezaehlt)
        return True

    def zeigen(text, _):
        if messer.an.is_set():
            tafel.set_text(text)
            tafel.show()
        return False

    def gemessen(text, zahlen):                                                           # kommt aus einem eigenen Thread
        nonlocal runde
        runde += 1
        if runde % 10 == 0:                                                               # fuer den Fehlerbericht
            melden("values " + json.dumps({k: round(v, 2) if isinstance(v, float) else v for k, v in zahlen.items()}))
        GLib.idle_add(zeigen, text, zahlen)
    runde = 0
    messer = werte.Messer(vermittler.strom, vermittler.guete, lambda: vermittler.ziel, gemessen, sys.argv[1:] == ["de"])
    try:                                                                                  # dieselbe Probe wie in WebKit
        w.get_window().create_gl_context().realize()
        messer.chip = not os.path.exists(OHNE)
    except GLib.Error as exc:
        messer.chip = False
        melden(f"graphics chip: {exc.message}")
    melden("drawing with the " + ("graphics chip" if messer.chip else "processor"))
    messer.start()
    vermittler.gezeigt = messer.gezeigt
    GLib.timeout_add(1000, zaehlen)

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
        elif tu == "guete":
            vermittler.guete.waehlen(wert)
        elif tu == "werte":
            if wert:
                messer.an.set()
            else:
                messer.an.clear()
                tafel.hide()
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
