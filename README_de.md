# Bosch SHC Heizpläne

*[English version](README.md)*

Eine **inoffizielle** Custom-Integration für Home Assistant, um die **Heizpläne**
(Wochenpläne) eines Bosch Smart Home Controllers (SHC) **zu lesen, zu ändern und
zu aktivieren**. Die Bosch-App zeigt nur die Zeiten des aktiven Plans; diese
Integration zeigt und bearbeitet alle.

Sie spricht lokal mit dem Controller und läuft neben der Home-Assistant-
Integration [Bosch SHC](https://www.home-assistant.io/integrations/bosch_shc/).

> Die verwendete Schnittstelle des Controllers ist nicht dokumentiert. Nutzung
> auf eigene Gefahr.

## Funktionen

Für jeden Raum mit Heizplänen:

| Entität | Zweck |
|---|---|
| `select.hz_<n>_heating_schedule` | Zeigt den aktiven Plan; die Auswahl eines anderen aktiviert ihn. Reihenfolge: benannte Pläne von A–Z, dann unbenannte (`Plan <id>`), zuletzt `System`. |
| `sensor.hz_<n>_heating_next_change` | Zeitpunkt des nächsten Temperaturwechsels, mit den Attributen `next_temperature` und `active_schedule`. Unbekannt, solange der Controller keinen meldet (z. B. bei offenem Fenster). |

`hz_<n>` ist die Raum-ID des Controllers. Die Entity-IDs bleiben also gleich,
wenn ein Raum in der Bosch-App umbenannt wird. Die Pläne werden alle 5 Minuten
gelesen, die Raumliste stündlich.

Dazu kommen eine [Dashboard-Karte](#dashboard-karte) zum Ansehen und Bearbeiten
der Wochenpläne, drei [Aktionen](#aktionen) und eine automatische
[Sicherung vor jeder Änderung](#sicherungen).

## Voraussetzungen

- Home Assistant 2026.10.4 oder neuer.
- Ein Bosch Smart Home Controller im lokalen Netz.
- Die Integration **Bosch SHC** (`bosch_shc`), eingerichtet und funktionierend.
  Diese Integration übernimmt Host und Client-Zertifikat aus deren Eintrag und
  folgt ihm, wenn sie sich ändern.

  Der Einrichtungsdialog bietet auch an, Host, Zertifikat und Schlüssel von Hand
  einzugeben. Das Zertifikat muss beim Controller bereits registriert sein.

  Das Zertifikat des Controllers wird immer gegen die öffentliche Root-CA von
  Bosch („Smart Home Controller Productive Root CA“) geprüft. Sie stammt aus
  `boschshcpy`, wenn `bosch_shc` installiert ist, sonst aus einer Kopie, die
  diese Integration mitbringt. Der Hostname wird nicht geprüft: Das Zertifikat
  des Controllers nennt seine Adresse nicht, daher wird jeder Controller mit
  einem Zertifikat von Bosch angenommen (wie bei `bosch_shc`). Ein
  passwortgeschützter Client-Schlüssel wird nicht unterstützt.

## Installation

### HACS (benutzerdefiniertes Repository)

1. HACS → ⋮ → *Benutzerdefinierte Repositories*.
2. `https://github.com/Mike-F362/hass-bosch-shc-schedule` hinzufügen, Kategorie
   *Integration*. HACS kann nur öffentliche Repositories lesen.
3. **Bosch SHC Schedules** herunterladen und Home Assistant neu starten.

### Manuell

Den Ordner `custom_components/bosch_shc_schedule` in den Ordner
`custom_components` der Home-Assistant-Konfiguration kopieren und neu starten.

### Einrichtung

*Einstellungen → Geräte & Dienste → Integration hinzufügen → Bosch SHC
Heizpläne*, dann *Aus der Integration Bosch SHC* wählen.

Um die Verbindung später zu ändern – etwa nachdem der Controller eine neue
Adresse oder ein neues Client-Zertifikat bekommen hat –, im Menü des Eintrags
(⋮) *Neu konfigurieren* wählen. Dort lässt sich auch zwischen *Aus der
Integration Bosch SHC* und der manuellen Einrichtung wechseln. Es muss derselbe
Controller sein; für einen anderen Controller einen neuen Eintrag anlegen.

## Dashboard-Karte

Die Integration liefert die Karte selbst aus; eine Dashboard-Ressource muss
nicht eingetragen werden.

```yaml
type: custom:bosch-schedule-card
layout: overview    # optional: single (Standard) oder overview
room: hz_1          # optional, single: anfangs gewählter Raum
title: Heizpläne    # optional: Standard ist "Heizpläne"
min_tile_width: 360 # optional, overview: Mindestbreite einer Kachel in px (240–1200)
extra_climates:     # optional, overview: Thermostate außerhalb des Controllers
  - climate.hobbyraum
  - entity: climate.dachboden
    name: Dachboden                # optional: Standard ist der Bereich, sonst der Anzeigename
    note: Zeitplan im Router       # optional: ersetzt den Standardhinweis
```

`layout: single` zeigt einen Raum mit Raumauswahl. `layout: overview` zeigt
jeden Raum mit Heizplänen als eigene Kachel (aktiver Plan, nächster Wechsel,
Ist- und Solltemperatur, Wochenbalken); die Kacheln verteilen sich auf so
viele Spalten, wie Platz ist. **Bearbeiten** öffnet den Editor unter den
Wochenbalken der Kachel; die Kachel behält ihre Breite. Offen ist immer nur
eine Kachel, und ungespeicherte Änderungen werden bestätigt, bevor eine andere
Kachel aufgeht oder die Kachel schließt. Räume des Controllers ohne Heizplan
werden nicht gezeigt.

Ein Thermometer-Knopf in der Kachel eines Raums öffnet den Detaildialog seines
Thermostats; dort lassen sich Solltemperatur und Betriebsart direkt ändern. Er
braucht eine aktivierte Klima-Entität, die `bosch_shc` für den Raum angelegt
hat: Die `bosch_shc`-Variante aus HACS legt je Raum eine an, die mit Home
Assistant ausgelieferte Integration seit 2026.11. Ohne sie erscheint der Knopf
nicht.

`extra_climates` ergänzt für jede aufgeführte Klima-Entität, die nicht vom
Bosch-Controller geregelt wird, eine schlichte Kachel – etwa ein Thermostat
eines anderen Herstellers, dessen Zeitplan im Gerät oder in dessen eigener App
liegt. Die Kachel zeigt Ist- und Solltemperatur und die Betriebsart aus Home
Assistant sowie einen Hinweis, dass der Zeitplan woanders liegt; Tippen öffnet
den Detaildialog der Entität. Wochenbalken und Editor gibt es dort nicht. Eine
nicht verfügbare Entität wird als solche angezeigt.

Die Karte hält sich selbst aktuell: Sie lädt neu, wenn sich der Zustand einer
Entität dieser Integration ändert, alle fünf Minuten, solange sie sichtbar ist,
und nach einem Ladefehler. Ungespeicherte Änderungen bleiben erhalten. Wurde ein
Plan anderswo geändert (zum Beispiel in der Bosch-App), während er in der Karte
bearbeitet wurde, bietet das Speichern **Neu laden** (eigene Änderungen
verwerfen) und **Trotzdem speichern** (die andere Änderung überschreiben) an,
jeweils mit Rückfrage.

Die Karte hat eine Raumauswahl, eine Karte genügt also für alle Räume. Sie
eignet sich gut als einzige Karte einer Ansicht:

```yaml
title: Heizpläne
path: heizplaene
type: panel
cards:
  - type: custom:bosch-schedule-card
    layout: overview
```

Ansehen darf jeder. Bearbeiten und Aktivieren erfordert Administratorrechte.

## Aktionen

Alle Aktionen sind **nur für Administratoren**. Den Raum wählt man über eine
seiner Entitäten (als Ziel) oder über `room_id`.

### `bosch_shc_schedule.set_switch_points`

Ersetzt die Schaltpunkte eines oder mehrerer Tage eines Plans. Die übrigen Tage
bleiben unverändert.

```yaml
action: bosch_shc_schedule.set_switch_points
target:
  entity_id: select.hz_1_heating_schedule
data:
  schedule: Workday          # Name wie in der Auswahl-Entität
  days: [monday, tuesday]
  switch_points:
    - time: "00:00"
      temperature: 17
    - time: "06:30"
      temperature: 21
    - time: "22:00"
      temperature: 17
```

### `bosch_shc_schedule.restore_backup`

Schreibt die Pläne genau eines Raums aus einer Sicherung zurück. Ohne `file`
wird die neueste Sicherung verwendet, die sich vom jetzigen Stand unterscheidet;
unlesbare Dateien werden übersprungen.

```yaml
action: bosch_shc_schedule.restore_backup
data:
  room_id: hz_1
  file: hz_1_20260101T120000000000Z.json   # optional
response_variable: restored                  # optional
```

Geschrieben werden nur Pläne, die von der Sicherung abweichen. `System`-Pläne,
inzwischen gelöschte Pläne und gesicherte Pläne, die eine Regel verletzen (siehe
[Grenzen](#grenzen)), werden übersprungen, die übrigen geschrieben; der aktive
Plan bleibt. Würde sich nichts ändern, endet die Aktion mit einem Fehler. Der
aktuelle Stand wird vorher gesichert, sodass sich auch das Zurückspielen
rückgängig machen lässt. Mit `response_variable` liefert die Aktion die Datei
und die zurückgespielten und übersprungenen Pläne samt Grund.

Bricht das Schreiben mittendrin ab (etwa weil der Controller den zweiten Plan
ablehnt), nennt die Fehlermeldung, was schon geschrieben ist. Zurückgenommen wird
nichts. Dasselbe gilt für `set_switch_points` mit mehreren Räumen.

### `bosch_shc_schedule.list_backups`

Liefert die Sicherungen der gewählten Räume, ohne Ziel aller Räume, die neueste
zuerst: Dateiname, Zeit, Anlass (`update`, `restore` oder `activate` bei
Sicherungen früherer Versionen), Plan und ob das Zurückspielen gegenüber dem
zuletzt gelesenen Stand etwas ändern würde.

```yaml
action: bosch_shc_schedule.list_backups
data:
  room_id: hz_1
response_variable: backups
```

## Sicherungen

Vor jeder Änderung eines Plans (Ändern, Zurückspielen) werden die Pläne des
Raums unter
`/config/bosch_shc_schedule/backups/<controller>/<room_id>_<UTC-Zeit>.json`
gespeichert; `<controller>` ist die Kennung des Controllers (seine MAC-Adresse).
Je Raum bleiben die neuesten 50 erhalten. Schlägt die Sicherung fehl, wird
nichts geschrieben. Aktivieren legt keine Sicherung an: Das Zurückspielen ändert
den aktiven Plan nie.

Sicherungen früherer Versionen lagen direkt in `backups/`. Bei genau einem
Eintrag werden sie beim ersten Start in den Ordner des Controllers verschoben.
Bei mehreren Einträgen bleiben sie liegen (eine Warnung im Log sagt das); zum
Zurückspielen von Hand in den Ordner ihres Controllers verschieben.

## Grenzen

- `System`-Pläne sind **nur lesbar** (aktivieren geht).
- Pläne können noch **nicht angelegt oder gelöscht** werden; diese Anfragen sind
  ungetestet.
- Für einen Plan gilt:
  - jeder Tag hat einen ersten Schaltpunkt um `00:00`,
  - Uhrzeiten liegen im 5-Minuten-Raster (wie die Bosch-App sie speichert),
  - Temperaturen von 5–30 °C in Schritten von 0,5.
- Die Schnittstelle des Controllers ist nicht dokumentiert. Die Integration
  sendet `api-version: 3.2` und wurde mit der Controller-Firmware 10.37 getestet.
- Bei mehreren Controllern mit gleichen Raum-IDs sprechen Karte und `room_id`
  den zuerst geladenen an: Die Karte zeigt die Räume beider, kann Pläne aber nur
  beim ersten speichern und aktivieren. Die Sicherungen sind je Controller
  getrennt.

## Diagnose

*Einstellungen → Geräte & Dienste → Bosch SHC Heizpläne → ⋮ → Diagnose
herunterladen* hilft bei einem
[Fehlerbericht](https://github.com/Mike-F362/hass-bosch-shc-schedule/issues). Der
Teil dieser Integration enthält die Art der Einrichtung, die Zahl der Räume und
Pläne, die Zahl der Schaltpunkte je Tag und die Art des letzten Fehlers – weder
Host, MAC-Adresse, Zertifikatspfade, Raum- oder Plannamen noch Uhrzeiten oder
Temperaturen.

## Entwicklung

Vor einer Änderung bitte [CONTRIBUTING.md](CONTRIBUTING.md) lesen (Englisch).

Tests ohne Home Assistant (jedes Betriebssystem, Python 3.14):

```bash
pip install -r requirements-test.txt
pytest tests
```

Die Home-Assistant-Tests brauchen Linux (oder WSL) und eine eigene virtuelle
Umgebung:

```bash
python3.14 -m venv ~/venvs/bosch-shc-schedule-ha
~/venvs/bosch-shc-schedule-ha/bin/pip install -r requirements-test-ha.txt
# Noch einmal, mit den Versionen, die Home Assistant für seine Abhängigkeiten festlegt:
~/venvs/bosch-shc-schedule-ha/bin/pip install -r requirements-test-ha.txt -c ~/venvs/bosch-shc-schedule-ha/lib/python3.14/site-packages/homeassistant/package_constraints.txt
~/venvs/bosch-shc-schedule-ha/bin/python -m pytest -c tests_integration/pytest.ini --rootdir=. tests_integration
```

Tests der Karte (Node.js 22 oder neuer, ohne Abhängigkeiten):

```bash
node --test "custom_components/bosch_shc_schedule/frontend/dev/*.test.mjs"
```

Lint: `ruff check .` und `ruff format --check .`

Die Karte führt eine eigene Versionsnummer (`CARD_VERSION` in
`bosch-schedule-card.js`), unabhängig von der der Integration. Die
Browser-Konsole zeigt sie beim Laden der Karte; so lässt sich eine veraltete
Karte im Zwischenspeicher erkennen. Das [Änderungsprotokoll](CHANGELOG.md) nennt
sie bei jeder Änderung der Karte.

## Acknowledgements

Developed with the assistance of Claude (Anthropic).

## Lizenz

[MIT](LICENSE). Dieses Projekt steht in keiner Verbindung zu Bosch.

`bosch_ca_chain.pem` ist die öffentliche Root-CA von Bosch, übernommen aus
`boschshcpy` (BSD-3-Clause); siehe [NOTICE](NOTICE).
