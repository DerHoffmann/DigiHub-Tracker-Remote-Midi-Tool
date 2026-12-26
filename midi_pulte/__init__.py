"""Alle MIDI-Pulte, die das Programm kennt: eine Datei je Geraet, neue Dateien werden automatisch gefunden (siehe LIESMICH.md)."""

import importlib
import pkgutil

PULTE = tuple(importlib.import_module(f"{__name__}.{m.name}") for m in pkgutil.iter_modules(__path__) if not m.name.startswith("_"))


def profil_fuer(port):
    """Passendes Pult zu einem MIDI-Anschluss oder None"""
    return next((p for p in PULTE if p.passt(port)), None)
