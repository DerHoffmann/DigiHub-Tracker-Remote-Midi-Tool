"""Alles, was es nur auf dem Mac braucht: Schluesselbund, Autostart, Symbol in der Menueleiste.

Der Hauptfaden gehoert dem Fenster (pywebview). Was die Oberflaeche anfasst, laeuft deshalb ueber AppHelper.callAfter."""

import os
import plistlib
import sys

DIENST = "DigiHub-Tracker-Remote-Midi-Tool"
KENNUNG = "io.github.derhoffmann.digihub-midi"            # wie in build_mac.sh
AGENT = os.path.expanduser(f"~/Library/LaunchAgents/{KENNUNG}.plist")
ZEIGEN = KENNUNG + ".zeigen"


# ---------------------------------------------------------------- Schluesselbund
def _eintrag(konto):
    import Security as S
    return {S.kSecClass: S.kSecClassGenericPassword, S.kSecAttrService: DIENST, S.kSecAttrAccount: konto}


def schluessel_speichern(konto, schluessel):
    import Security as S
    from Foundation import NSData
    roh = schluessel.encode("utf-8")
    wert = {S.kSecValueData: NSData.dataWithBytes_length_(roh, len(roh))}
    status = S.SecItemUpdate(_eintrag(konto), wert)
    if status == S.errSecItemNotFound:
        status = S.SecItemAdd({**_eintrag(konto), **wert}, None)[0]
    if status:
        raise OSError(f"Keychain error {status}")


def schluessel_lesen(konto):
    """-> Schluessel oder "", wenn er fehlt oder der Zugriff abgelehnt wurde"""
    import Security as S
    status, daten = S.SecItemCopyMatching({**_eintrag(konto), S.kSecReturnData: True}, None)
    return "" if status or daten is None else bytes(daten).decode("utf-8")


# ---------------------------------------------------------------- Beim Anmelden starten
def autostart_befehl():
    if getattr(sys, "frozen", False):
        return [sys.executable, "--minimized"]
    return [sys.executable, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "digihub_pult.py"), "--minimized"]


def fester_ort():
    """False, solange das Programm noch im Download (dmg) liegt: Der Pfad gilt nach dem naechsten Anmelden nicht mehr"""
    return not sys.executable.startswith("/Volumes/") and "/AppTranslocation/" not in sys.executable


def autostart_an():
    try:
        with open(AGENT, "rb") as f:
            return plistlib.load(f).get("ProgramArguments") == autostart_befehl()
    except (OSError, ValueError, AttributeError):
        return False


def autostart_setzen(an):
    if an:
        os.makedirs(os.path.dirname(AGENT), exist_ok=True)
        with open(AGENT, "wb") as f:
            plistlib.dump({"Label": KENNUNG, "ProgramArguments": autostart_befehl(), "RunAtLoad": True, "AssociatedBundleIdentifiers": [KENNUNG],
                           "LimitLoadToSessionType": "Aqua"}, f)
    elif os.path.exists(AGENT):
        os.remove(AGENT)


# ---------------------------------------------------------------- Sprache, zweiter Start
def deutsch():
    from Foundation import NSLocale
    return str((NSLocale.preferredLanguages() or ["en"])[0]).lower().startswith("de")


def fenster_zeigen_lassen():
    """Das Programm laeuft schon: Dort soll das Fenster aufgehen"""
    from Foundation import NSDistributedNotificationCenter
    NSDistributedNotificationCenter.defaultCenter().postNotificationName_object_userInfo_deliverImmediately_(ZEIGEN, None, None, True)


# ---------------------------------------------------------------- Menueleiste
def symbol(de, oeffnen, zweiter_start, aufraeumen):
    """Legt das Symbol an, sobald das Fenster laeuft, und gibt es zurueck.

    aufraeumen laeuft vor jedem Beenden, auch bei Cmd+Q und beim Abmelden."""
    import AppKit
    import Foundation
    from PyObjCTools import AppHelper
    app = AppKit.NSApplication.sharedApplication()

    class Symbol(AppKit.NSObject):
        # ------------------------------ Fragen des Systems an das Programm
        def applicationShouldTerminate_(self, _app):
            aufraeumen()
            return AppKit.NSTerminateNow

        def applicationShouldHandleReopen_hasVisibleWindows_(self, _app, _sichtbar):
            oeffnen()
            return False

        def applicationSupportsSecureRestorableState_(self, _app):
            return True

        # ------------------------------ Menue
        def oeffnen_(self, _von):
            oeffnen()

        def zweiterStart_(self, _von):
            zweiter_start()

        def anlegen(self):
            app.setDelegate_(self)
            self.menue = AppKit.NSMenu.alloc().init()
            for text, aktion, ziel in (("Öffnen" if de else "Open", "oeffnen:", self), ("Beenden" if de else "Quit", "terminate:", app)):
                self.menue.addItemWithTitle_action_keyEquivalent_(text, aktion, "").setTarget_(ziel)
            self.eintrag = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(AppKit.NSVariableStatusItemLength)
            self.eintrag.button().setImage_(AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_("square.grid.3x3.fill", DIENST))
            self.eintrag.button().setToolTip_(DIENST)
            self.eintrag.setMenu_(self.menue)
            Foundation.NSDistributedNotificationCenter.defaultCenter().addObserver_selector_name_object_(self, "zweiterStart:", ZEIGEN, None)
            # sonst bremst macOS (App Nap) das Programm, sobald das Fenster zu ist, und Tasten kaemen verspaetet an
            self.wach = Foundation.NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
                Foundation.NSActivityUserInitiatedAllowingIdleSystemSleep | Foundation.NSActivityLatencyCritical, "MIDI")

        def neueVersion_(self, text):
            self.menue.itemAtIndex_(0).setTitle_(text)

    s = Symbol.alloc().init()
    AppHelper.callAfter(s.anlegen)
    return s


def im_dock(ja):
    """Das Programm steht nur im Dock, solange das Fenster offen ist"""
    import AppKit
    from PyObjCTools import AppHelper
    AppHelper.callAfter(AppKit.NSApplication.sharedApplication().setActivationPolicy_,
                        AppKit.NSApplicationActivationPolicyRegular if ja else AppKit.NSApplicationActivationPolicyAccessory)


def auf_hauptfaden(fn, *args):
    from PyObjCTools import AppHelper
    AppHelper.callAfter(fn, *args)
