# Schnittstelle zwischen DigiHub-Tracker-Remote-Midi-Tool und DigiHub Tracker

Das Pult fragt, der Tracker antwortet. Alle Anfragen sind `POST` mit JSON auf dem Port der API-Steuerung. Der Schlüssel steht im Header `X-Pult-Key`, nie in der Adresse. Der Raum ergibt sich im Tracker nur aus dem Schlüssel.

Tasten haben die Nummern 0 bis 63, zeilenweise von oben links.

## POST /pult/status (jede Sekunde)

Anfrage: `{"apc": true, "device": "APC mini mk2", "rev": "<geladene Belegung>", "version": "1.0.0"}`

Antwort: `{"rev": "<aktuelle Belegung>", "lamps": "<64 Zeichen>", "name": "...", "room": "...", "room_ok": true, "running": false}`

`lamps` hat ein Zeichen je Taste: `.` aus, `d` schwach (verfügbar), `b` hell (aktiv), `h` blinkt (gehalten). Ist `rev` anders als die geladene, holt das Pult sofort die Belegung.

## POST /pult/belegung

Anfrage: `{}`. Antwort: `{"rev": "...", "keys": {"0": {"fn": "start", "color": "green"}}}`

- `fn`: `start stop scene hold release`. Welche Szene oder Zone gemeint ist, weiß nur der Tracker.
- `color`: `green red orange yellow blue cyan purple pink white`

## POST /pult/befehl

Anfrage: `{"key": 0, "rev": "...", "held": false}`. Antwort: `{"ok": true, "ignored": false, "running": true}`

- `held` ist `true`, wenn die Taste 1 Sekunde gehalten wurde. Stopp ohne `held` lehnt der Tracker ab.
- `ignored: true`: Doppeldruck-Schutz des Trackers hat gegriffen.
- Das Pult wiederholt einen Befehl nie.

## Fehler

Antwort: `{"error": "Klartext"}`

| Status | Bedeutung | Pult |
|---|---|---|
| 401 | Schlüssel falsch oder Pult gesperrt | lila, 1 Minute Pause |
| 409 | `rev` ist veraltet, nichts wurde geschaltet | Taste blinkt kurz rot, Belegung wird neu geladen |
| 400, 404 | Befehl nicht möglich | Taste blinkt kurz rot |
| 503 | Modul oder API-Steuerung aus | rot, versucht es weiter |

## pult.json

`{"ip": "192.168.1.10", "port": 8100, "schluessel": "...", "name": "Regie Saal"}`
