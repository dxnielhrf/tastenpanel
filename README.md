![Pinnwand mit ESP32-Board, Taste 1 für Lock-in, Taste 2 für Calls und einem Buzzer](bilder/titel.svg)

# Tastenpanel

Ein Druck auf Taste 1, und iPhone, MacBook und Mac Mini sind still. Taste 2 macht dasselbe und räumt am MacBook für einen Anruf auf. Der zweite Druck stellt alles zurück.

| Taste | Erster Druck | Zweiter Druck |
|---|---|---|
| 1&nbsp;Lock&#8209;in | Fokus `Lock-in` auf allen Geräten, iPhone lautlos, ausgewählte Apps gesperrt | alles zurück |
| 2&nbsp;Calls | wie Lock-in, dazu am MacBook Outlook, Slack und WhatsApp zu, Teams und Meetily auf | Fokus aus, genau die geschlossenen Programme wieder auf, Teams und Meetily zu, falls das Panel sie geöffnet hat |

Läuft Lock-in, während Calls endet, bleibt der Fokus an. Browser, Claude und Tailscale fasst das Panel nie an. Die Aufnahme in Meetily vor dem zweiten Druck stoppen, sonst wird sie nicht fertiggestellt.

## Verkabelung

![Verkabelungsplan: Taste 1 an D32 und GND, Taste 2 an D33 und GND, Buzzer über einen Widerstand an D18 und GND](bilder/verkabelung.svg)

Board vorher vom Strom trennen.

| Bauteil | Anschluss 1 | Anschluss 2 |
|---|---|---|
| Taste 1 | D32 | GND |
| Taste 2 | D33 | GND |
| passiver Buzzer | über 100 bis 220 Ω an D18 | GND |

- Bei den Tastern zwei schräg gegenüberliegende Beine nehmen, dann stimmt es in jeder Einbaulage.
- Widerstände für die Taster sind nicht nötig, der ESP32 bringt sie mit. Ab etwa 50 cm Kabel je Taste 10 kΩ zwischen Signal und 3V3 ergänzen, sonst kann ein Störimpuls als Druck zählen.
- D25, D26 und D27 sind schon als Taste 3, 4 und 5 vorbereitet.
- Die Reihenfolge der Pins ist nicht bei jedem Board gleich. Es zählt der Aufdruck auf der Platine.

**Bauteile**

- ESP32-Board mit 30 Pins und USB-C
- 2 Drucktaster mit vier Beinen
- 1 passiver Buzzer. Von unten sieht man bei ihm meist die offene grüne Platine, aktive Buzzer sind dort schwarz vergossen
- 1 Widerstand, 100 bis 220 Ω
- Steckkabel
- USB-Netzteil mit Kabel von USB-A auf USB-C, denn manche Boards bekommen über C auf C keinen Strom

## So hängt es zusammen

![Ablauf: Taste, ESP32, über WLAN zum Mac Mini, von dort Fokus an iPhone und MacBook und bei Taste 2 die Programme am MacBook](bilder/ablauf.svg)

Taste → ESP32 → WLAN → Mac Mini (`service/server.py`, Port 8377) → Fokus per Kurzbefehl, Apple gleicht ihn mit iPhone und MacBook ab. Für Calls schickt der Mini den Auftrag zusätzlich über Tailscale an denselben Dienst auf dem MacBook.

## Töne

![Die vier Töne nach Dauer und Tonhöhe: Klick, zwei aufwärts, zwei abwärts, ein langer tiefer](bilder/toene.svg)

| Ton | Bedeutung |
|---|---|
| kurzer Klick | Druck erkannt |
| zwei Töne aufwärts | eingeschaltet |
| zwei Töne abwärts | ausgeschaltet |
| ein langer tiefer Ton | Fehler, siehe Fehlersuche |

Bis zum Ergebnis vergehen ein paar Sekunden. Ist der Mini nicht erreichbar, kommt der Fehlerton erst nach bis zu 40 Sekunden. Weitere Drücke werden in dieser Zeit ignoriert.

## Einrichtung

**iPhone**
1. Fokus `Lock-in` anlegen: keine Personen und Apps, „Wiederholte Anrufe“ an, Lautlosmodus im Fokus an, „Geräteübergreifend teilen“ an.
2. In Foqos ein Profil `Lock-in` mit den gesperrten Apps anlegen. Strategie „Manual“, Hard Mode und „Require Foqos to Stop“ aus.
3. Kurzbefehl `iPhone sperren`: Auslöser „Wenn Lock-in eingeschaltet wird“, Aktion „Start Foqos Profile“.
4. Kurzbefehl `iPhone freigeben`: Auslöser „Wenn Lock-in ausgeschaltet wird“, Aktion „Stop Foqos Profile“.

**Mac Mini**
1. Drei Kurzbefehle anlegen: Fokus `Lock-in` ein bis ausgeschaltet, Fokus `Lock-in` aus, Aktuellen Fokus abrufen. In der Konfiguration stehen sie unter `focus` als `on`, `off` und `status`, mit Namen oder besser mit der Kennung aus `shortcuts list --show-identifiers`. Die Kennung bleibt gleich, auch wenn die App den Kurzbefehl umbenennt.
2. `service/config.mini.example.json` nach `service/config.mini.json` kopieren und bei `key` einen langen Zufallswert und bei `macbook` die Tailscale-Adresse des MacBooks eintragen. Der Schlüssel gehört auch in die Konfiguration des MacBooks und als `panel_key` in `firmware/secrets.yaml`.
3. Dienst einrichten:

```bash
service/install.sh service/config.mini.json
```

4. Den Namen des Mini mit `scutil --get LocalHostName` anzeigen. Er gehört mit der Endung `.local` als `mini_host` in `firmware/secrets.yaml`. Eine feste IP-Adresse ist nicht nötig.

**MacBook**

`mac.py`, `panel.py`, `server.py`, `install.sh` und `config.macbook.json` liegen in `~/tastenpanel`. In der Konfiguration stehen bei `bind` die Tailscale-Adresse des MacBooks und bei `key` derselbe Wert wie am Mini. Einrichten:

```bash
~/tastenpanel/install.sh ~/tastenpanel/config.macbook.json
```

macOS fragt je Programm einmal, ob Python es steuern darf, bei Teams und Meetily erst beim ersten Ausschalten. Jede Frage erlauben. Solange die Frage offen ist, bleibt das Programm offen, obwohl der Erfolgston kommt. Danach Calls einmal aus- und wieder einschalten.

**ESP32**

`firmware/secrets.example.yaml` nach `firmware/secrets.yaml` kopieren und ausfüllen. Einen `ota_key` erzeugt `openssl rand -base64 32`. Dann per USB, den Anschluss zeigt `ls /dev/cu.*`:

```bash
firmware/esphome.sh run tastenpanel.yaml --device <USB-Anschluss>
```

Spätere Änderungen gehen über WLAN. Dazu statt des Anschlusses die IP-Adresse des Boards aus dem Router angeben. Ohne `--no-logs` endet der Befehl nach dem Hochladen mit einer Fehlermeldung.

```bash
firmware/esphome.sh run tastenpanel.yaml --no-logs --device <IP-Adresse des Boards>
```

## Neuen Modus hinzufügen

Beispiel: Taste 3 (D25) schließt am MacBook Outlook und Slack und schaltet den Fokus ein. Die Firmware bleibt unverändert.

1. In `service/config.mini.json` bei `buttons` `"3": "schreiben"` ergänzen und bei `modes` `"schreiben": {"focus": true, "remote": true}`.
2. Am MacBook in `~/tastenpanel/config.macbook.json` bei `modes` ergänzen: `"schreiben": {"quit": ["com.microsoft.Outlook", "com.tinyspeck.slackmacgap"]}`.
3. Auf beiden Macs `install.sh` mit der jeweiligen Konfiguration noch einmal ausführen.

`quit` schließt Programme und öffnet sie beim zweiten Druck wieder. `open` öffnet Programme und schließt sie beim zweiten Druck.

Soll ein Modus nur den Fokus schalten, `"remote": true` weglassen, dann entfällt Schritt 2. Die Kennung eines Programms zeigt `osascript -e 'id of app "Slack"'`.

## Fehlersuche

Zuerst ins Protokoll auf dem Mini sehen, jeder Druck steht dort mit seinem Ergebnis. Über einem `error` steht die Ursache:

```bash
tail -f ~/Library/Logs/tastenpanel.log
```

| Zeichen | Ursache |
|---|---|
| kein Eintrag im Protokoll | Der ESP32 erreicht den Mini nicht: WLAN, `mini_host` in `firmware/secrets.yaml` oder die macOS-Firewall des Mini prüfen |
| `401` | `panel_key` in `firmware/secrets.yaml` und `key` in der Konfiguration sind verschieden |
| `404` | Die Taste steht nicht unter `buttons` |
| `timed out`, `Connection refused` oder `No route to host` | MacBook schläft, ist zu oder Tailscale ist aus. Aufwecken und noch einmal drücken |
| `MacBook antwortet mit 401` | `key` in den Konfigurationen von Mini und MacBook ist verschieden |
| `MacBook antwortet mit 404` | Der Modus fehlt in `config.macbook.json` |
| `Kurzbefehl …` | Der Kurzbefehl fehlt, Name oder Kennung weicht ab, oder er braucht länger als 5 Sekunden |
| `error` bei Calls ohne Ursache darüber | Ein Programm ließ sich nicht steuern. Das Protokoll am MacBook nennt es unter `failed`. Am MacBook unter Systemeinstellungen > Datenschutz & Sicherheit > Automation Python erlauben |
| nach Calls fehlt ein Programm | Es war beim zweiten Druck noch am Schließen. Von Hand öffnen |
| Ausschalten dauert 5 Sekunden länger, am Mini blitzt ein Fenster auf | Der Status-Kurzbefehl öffnet bei eingeschaltetem Fokus ein Fenster und wartet auf eine Antwort. Einmal im Terminal starten und das Fenster beantworten, wenn möglich dauerhaft |
| Instagram bleibt gesperrt | Foqos öffnen und dort beenden, dann den Kurzbefehl `iPhone freigeben` prüfen |

Das MacBook führt ein eigenes Protokoll unter demselben Pfad.

Tests laufen ohne Eingriff in echte Programme:

```bash
/usr/bin/python3 -m unittest discover -s tests
```

## Dienst entfernen

Auf jedem Mac:

```bash
launchctl bootout gui/$UID/local.tastenpanel; rm ~/Library/LaunchAgents/local.tastenpanel.plist
```
