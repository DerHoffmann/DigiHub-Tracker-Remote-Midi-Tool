# DigiHub-Tracker-Remote-Midi-Tool

Eigenständige Software: verbindet ein MIDI-Pult im Raum mit dem DigiHub Tracker. Was die Tasten machen, wird zentral im Tracker eingestellt. Am besten passt das Akai APC mini mk2, 14 weitere Geräte stehen in [midi_pulte/LIESMICH.md](midi_pulte/LIESMICH.md).

**Voraussetzung:** Der Tracker braucht den Zugang `/pult/...` aus [SCHNITTSTELLE.md](SCHNITTSTELLE.md). Ohne ihn meldet das Programm „Keine Verbindung“.

## Windows

`DigiHub-Tracker-Remote-Midi-Tool_Setup_<Version>.exe` ausführen (keine Administratorrechte nötig) oder `DigiHub-Tracker-Remote-Midi-Tool.exe` direkt starten.

1. Im Tracker ein Pult anlegen und `pult.json` herunterladen.
2. Im Fenster **pult.json öffnen** wählen. Oder IP-Adresse, API-Port und Schlüssel eintragen und **Verbinden** drücken.
3. Bei Bedarf das MIDI-Pult auswählen und **Mit Windows starten** einschalten.
4. `pult.json` löschen, der Schlüssel steht lesbar darin.

**Wenn etwas hängt:**

- **Belegung neu laden** holt die Belegung noch einmal und setzt alle Lampen neu. Nach einer Änderung im Tracker ist das nicht nötig, sie kommt in etwa einer Sekunde von selbst an.
- **USB zurücksetzen** startet das MIDI-Pult neu, wie aus- und wieder einstecken. Windows fragt dafür nach Administratorrechten.

Das Programm läuft nur einmal. Ein zweiter Start zeigt das vorhandene Fenster und meldet „DigiHub-Tracker-Remote-Midi-Tool läuft schon“.

Schließen legt das Fenster neben die Uhr. Beenden: Rechtsklick auf das Symbol. Einstellungen und Protokoll liegen in `%LOCALAPPDATA%\DigiHubPult` (bis Version 1.1.0 hieß das Programm „DigiHub Pult“), der Schlüssel ist dort verschlüsselt.

## Raspberry Pi und Linux

Läuft ohne Fenster als Dienst. Pakete:

- Raspberry Pi mit 64-Bit-System: `..._linux_aarch64.tar.gz`
- Linux-PC: `..._linux_x86_64.tar.gz`
- alles andere, zum Beispiel ein 32-Bit-System: `..._linux_quelltext.tar.gz`

```
tar xzf DigiHub-Tracker-Remote-Midi-Tool_1.2.0_linux_quelltext.tar.gz
cd DigiHub-Tracker-Remote-Midi-Tool_1.2.0
sudo sh install.sh pult.json
```

- Aktualisieren: neues Paket entpacken, `sudo sh install.sh`
- Entfernen: `sudo sh install.sh --entfernen`
- Neu verbinden: `sudo systemctl restart digihub-pult`
- Protokoll: `journalctl -u digihub-pult -f`

Der Schlüssel liegt unter Linux unverschlüsselt in einer Datei, die nur der Dienst lesen darf.

## Was die Lampen zeigen

| Lampe | Bedeutung |
|---|---|
| schwach | verfügbar |
| hell | aktiv |
| Zone blinkt | wird gehalten |
| alles blinkt rot | keine Verbindung, Tastendrücke verfallen |
| alles blinkt lila | Schlüssel abgelehnt oder Pult gesperrt, neuer Versuch jede Minute |
| eine Taste blinkt kurz rot | Befehl nicht ausgeführt |
| dunkel | nicht belegt, oder Szene/Zone gibt es nicht mehr |

Pulte ohne dimmbare Lampen lassen verfügbare Tasten dunkel. Stopp muss 1 Sekunde gehalten werden.

## Bauen

| Befehl | Ergebnis |
|---|---|
| `build.bat` | `dist\DigiHub-Tracker-Remote-Midi-Tool.exe` und `dist\DigiHub-Tracker-Remote-Midi-Tool_Setup_<Version>.exe` (Python 3.12, Inno Setup 6) |
| `bash build_linux.sh` | zwei Pakete in `dist-linux/` |
| `python tests/test_pult.py` | Tests, ohne MIDI-Gerät und ohne Tracker |

Die Version steht in `pult/__init__.py`.

GitHub baut bei jedem Push von selbst, die Pakete liegen unter **Actions** beim jeweiligen Lauf. Für ein Release die Version erhöhen und einen passenden Tag pushen, zum Beispiel `v1.1.0`. GitHub legt dann einen Entwurf mit allen Paketen an, der erst nach dem Klick auf **Publish release** öffentlich ist.

## Ordner

- `midi_pulte/`: alle MIDI-Pulte, eine Datei je Gerät. Neue Geräte: [midi_pulte/LIESMICH.md](midi_pulte/LIESMICH.md)
- `pult/`: Kern, MIDI, Einstellungen, Windows-Fenster
- `linux/`: Installer und Dienst
