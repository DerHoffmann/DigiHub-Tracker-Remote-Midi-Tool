"""Vollbild-Browser fuer die Raum-Ansicht am HDMI-Anschluss. Laeuft in cage, gesteuert vom Programm (pult/ansicht.py) ueber stdin und stdout:
je Zeile {"tu": "seite" | "html" | "js", "wert": ...}; nur auf "js" folgt eine Zeile {"wert": true | false | Text} oder {"fehler": "..."}"""
import json
import sys
import threading

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GLib, Gtk, WebKit2  # noqa: E402

netz = WebKit2.WebContext.new_ephemeral()                                             # nichts auf die Karte schreiben
netz.set_preferred_languages(["de-DE" if sys.argv[1:] == ["de"] else "en-GB"])
sicht = WebKit2.WebView.new_with_context(netz)
sicht.set_background_color(Gdk.RGBA(0.055, 0.071, 0.094, 1))
sicht.connect("context-menu", lambda *_: True)
sicht.connect("web-process-terminated", lambda *_: Gtk.main_quit())                   # systemd startet neu
sicht.connect("load-failed", lambda *_: True)                                         # keine Fehlerseite, das Programm zeigt den Hinweis
w = Gtk.Window()
w.set_decorated(False)
w.fullscreen()
w.add(sicht)
w.connect("destroy", Gtk.main_quit)
w.show_all()


def antwort(**d):
    print(json.dumps(d), flush=True)


def fertig(s, ergebnis):
    try:
        wert = s.evaluate_javascript_finish(ergebnis)
        antwort(wert=wert.to_string() if wert.is_string() else wert.to_boolean())
    except GLib.Error as exc:
        antwort(fehler=exc.message)


def tun(d):
    if d["tu"] == "seite":
        sicht.load_uri(d["wert"])
    elif d["tu"] == "html":
        sicht.load_html(d["wert"], None)
    else:
        sicht.evaluate_javascript(d["wert"], -1, None, None, None, fertig)
    return False


def lesen():
    for zeile in sys.stdin:
        GLib.idle_add(tun, json.loads(zeile))
    GLib.idle_add(Gtk.main_quit)


threading.Thread(target=lesen, daemon=True).start()
Gtk.main()
