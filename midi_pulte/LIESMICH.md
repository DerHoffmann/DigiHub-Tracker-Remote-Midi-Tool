# MIDI-Pulte

Hier liegt je MIDI-Pult eine Datei. Das Programm findet neue Dateien in diesem Ordner von selbst, danach nur `build.bat` und `build_linux.sh` neu ausführen.

## Geräte

Die Seite „Regiepulte“ im Tracker zeigt immer 8x8 Tasten. Hat ein Gerät weniger, gelten nur die Felder aus der Spalte „Felder auf der Seite“, gezählt von oben links. **Lege Start und Stopp auf eines dieser Felder**, sonst sind sie am Pult nicht erreichbar.

| Datei | Gerät | Benutzte Tasten | Felder auf der Seite | Lampen |
|---|---|---|---|---|
| `apc_mini_mk2.py` | Akai APC mini mk2 | 8x8-Feld | alle | Farben, schwach und hell |
| `launchpad_x.py` | Novation Launchpad X | 8x8-Feld | alle | Farben, schwach und hell |
| `apc40_mk2.py` | Akai APC40 mkII | Clip-Feld 8x5 | Reihe 1 bis 5 | Farben, schwach und hell |
| `apc_key25_mk2.py` | Akai APC Key 25 mk2 | Feld 8x5 | Reihe 1 bis 5 | Farben, schwach und hell |
| `apc40.py` | Akai APC40 | Clip-Feld 8x5 | Reihe 1 bis 5 | Grün, Rot, Gelb, nur an und aus |
| `launch_control_xl3.py` | Novation Launch Control XL 3 | zwei Reihen unter den Fadern | Reihe 1 und 2 | Farben, schwach und hell |
| `launch_control_xl.py` | Novation Launch Control XL | zwei Reihen unter den Fadern | Reihe 1 und 2 | Rot, Gelb, Grün, schwach und hell |
| `launch_control.py` | Novation Launch Control | 8 Pads | Reihe 1 | Rot, Gelb, Grün, schwach und hell |
| `nanokontrol2.py` | Korg nanoKONTROL2 | S, M, R, Transport | Reihe 1 bis 3, Reihe 4 Feld 1 bis 5 | einfarbig, nur an und aus |
| `x_touch_compact.py` | Behringer X-Touch Compact | drei Reihen oben, eine unten, Transport | Reihe 1 bis 4, Reihe 5 Feld 1 bis 6 | einfarbig, nur an und aus |
| `x_touch_mini.py` | Behringer X-Touch Mini | zwei Tastenreihen | Reihe 1 und 2 | einfarbig, nur an und aus |
| `traktor_x1.py` | NI Traktor Kontrol X1 (erste Ausgabe) | FX bis PLAY/SYNC | Reihe 1 bis 5, je Feld 1 bis 4 | einfarbig, nur an und aus |
| `midi_fighter_twister.py` | DJ TechTools Midi Fighter Twister | 16 Druckregler | Reihe 1 bis 4, je Feld 1 bis 4 | Farben, schwach und hell |
| `faderfox_uc4.py` | Faderfox UC4 | 8 grüne Tasten | Reihe 1 | einfarbig, nur an und aus |
| `faderfox_ec4.py` | Faderfox EC4 | 16 Druckregler | Reihe 1 bis 4, je Feld 1 bis 4 | keine, nur ein Stern im Display |

**Lampen nur an und aus:** Verfügbare Tasten bleiben dunkel, nur aktive leuchten. Bei einfarbigen Lampen sehen „keine Verbindung“ und „Schlüssel abgelehnt“ gleich aus, der Unterschied steht im Programmfenster.

Drehregler und Fader werden nicht benutzt. Das **Faderfox PC4** hat nur Drehregler und keine Tasten, deshalb gibt es dafür kein Profil.

## Am Gerät einstellen

Alle Profile gehen von der Werkseinstellung aus. Zusätzlich nötig:

- **Korg nanoKONTROL2:** im KORG KONTROL Editor `Control Mode` auf `CC`, `LED Mode` auf `External` und Kanal 1 stellen, dann auf das Gerät schreiben.
- **Traktor Kontrol X1:** nur Windows. Der Controller Editor von Native Instruments muss laufen, am Gerät mit SHIFT + HOTCUE in den MIDI-Modus schalten.
- **Faderfox EC4 und UC4:** Setup 1 und Gruppe 1 wählen.
- **Midi Fighter Twister:** Bank 1, neuere Firmware für schwache und helle Lampen.

## Was geprüft ist

Am echten Gerät geprüft ist nur das APC mini mk2: Tasten, Farben, schwach und hell, Blinken und Stopp mit 1 Sekunde Halten. Der Tracker war dabei nachgestellt. Alle anderen Profile sind nach den Unterlagen geschrieben und nur nachgestellt getestet. Diese Angaben stehen nicht in den Unterlagen der Hersteller und stammen aus anderen Quellen:

- Launch Control und Launch Control XL: Notennummern der Tasten
- nanoKONTROL2: Nummern der Tasten
- Midi Fighter Twister: Werte für die Helligkeit
- X-Touch Mini und Compact: globaler Kanal 1 ab Werk
- Namen der MIDI-Anschlüsse

## Neues Pult hinzufügen

Eine ähnliche Datei kopieren und anpassen. Dateien mit `_` am Anfang sind keine Pulte.

- `NAME`: Anzeigename
- `TASTEN`: `{(Status, Nummer): Feld}`. Status ist `0x90` bis `0x9F` für Noten, `0xB0` bis `0xBF` für Control Change, jeweils plus Kanal. Felder sind 0 bis 63, zeilenweise von oben links.
- `passt(port)`: gehört dieser MIDI-Anschluss zum Gerät?
- `taste(nachricht)`: → `(Feld, gedrückt)` oder `None`
- `lampe(n, farbe, art)`: → Liste von MIDI-Nachrichten, leer für Felder, die das Gerät nicht hat. `art` ist `aus`, `schwach`, `hell` oder `blinkt`. Farben: `green red orange yellow blue cyan purple pink white`
- `START`, `ENDE` (freiwillig): Nachrichten beim Verbinden und Trennen
- `SELBST_BLINKEN = True` (freiwillig): Das Gerät kann nicht blinken, das Programm übernimmt es.

Danach das Gerät in `tests/test_pult.py` bei `GERAETE` eintragen.
