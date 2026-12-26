"""USB-Geraet unter Windows zuruecksetzen, so als wuerde man es aus- und wieder einstecken.

Windows verlangt dafuer Administratorrechte: Es fragt selbst nach, das Programm laeuft weiter ohne diese Rechte."""

import ctypes
import json
import logging
import re
import subprocess

from midi_pulte import profil_fuer

LISTE = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; ConvertTo-Json -Compress @(Get-PnpDevice -PresentOnly -Class MEDIA -ErrorAction SilentlyContinue | "
         "Where-Object InstanceId -like 'USB\\VID_*' | ForEach-Object { @{name=$_.FriendlyName; id=$_.InstanceId; "
         "eltern=(Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName DEVPKEY_Device_Parent).Data} })")
KENNUNG = re.compile(r"USB\\VID_[0-9A-F]{4}&PID_[0-9A-F]{4}\\[^\"\s\\]+", re.I)


def geraete():
    """[{name, id, eltern}] aller USB-Geraete mit Ton oder MIDI"""
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", LISTE], capture_output=True, timeout=30,
                       stdin=subprocess.DEVNULL, creationflags=0x08000000)          # ohne Konsolenfenster
    d = json.loads(r.stdout.decode("utf-8", "replace") or "[]")
    return d if isinstance(d, list) else [d]


def kennung(liste, zuletzt=""):
    """Kennung des MIDI-Pults oder None. Nur Geraete, die das Programm kennt, bevorzugt das zuletzt benutzte."""
    treffer = []
    for g in liste:
        name = str(g.get("name") or "")
        if not (profil_fuer(name) or profil_fuer(f"MIDIIN2 ({name})")):
            continue
        for k in (g.get("id"), g.get("eltern")):               # bei mehreren Funktionen ist das Geraet selbst der Elternteil
            if KENNUNG.fullmatch(str(k or "")):
                treffer.append((name not in zuletzt, k))
                break
    return min(treffer)[1] if treffer else None


class _Aufruf(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("fMask", ctypes.c_ulong), ("hwnd", ctypes.c_void_p), ("lpVerb", ctypes.c_wchar_p), ("lpFile", ctypes.c_wchar_p),
                ("lpParameters", ctypes.c_wchar_p), ("lpDirectory", ctypes.c_wchar_p), ("nShow", ctypes.c_int), ("hInstApp", ctypes.c_void_p),
                ("lpIDList", ctypes.c_void_p), ("lpClass", ctypes.c_wchar_p), ("hkeyClass", ctypes.c_void_p), ("dwHotKey", ctypes.c_uint32),
                ("hIcon", ctypes.c_void_p), ("hProcess", ctypes.c_void_p)]


def _als_admin(programm, parameter):
    """-> Rueckgabewert des Programms oder None, wenn die Nachfrage abgelehnt wurde"""
    k32, a = ctypes.WinDLL("kernel32"), _Aufruf()
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    a.cbSize, a.fMask, a.lpVerb, a.lpFile, a.lpParameters = ctypes.sizeof(a), 0x40, "runas", programm, parameter
    if not ctypes.WinDLL("shell32").ShellExecuteExW(ctypes.byref(a)) or not a.hProcess:
        return None
    code = ctypes.c_uint32(1)
    k32.WaitForSingleObject(a.hProcess, 30_000)
    k32.GetExitCodeProcess(a.hProcess, ctypes.byref(code))
    k32.CloseHandle(a.hProcess)
    return code.value


def zuruecksetzen(zuletzt=""):
    """-> "" bei Erfolg, sonst "usb_fehlt", "usb_nein" oder "usb_fehler" """
    try:
        k = kennung(geraete(), zuletzt)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        logging.warning("USB-Liste: %s", exc)
        return "usb_fehler"
    if not k:
        return "usb_fehlt"
    code = _als_admin("pnputil.exe", f'/restart-device "{k}"')
    logging.info("USB zurueckgesetzt: %s -> %s", k, code)
    return "" if code == 0 else "usb_nein" if code is None else "usb_fehler"
