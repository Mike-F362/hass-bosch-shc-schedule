# Bosch SHC Heizpläne

*[English version](README.md)*

Eine Custom-Integration für Home Assistant, um die **Heizpläne** (Wochenpläne)
eines Bosch Smart Home Controllers (SHC) **zu lesen, zu ändern und zu
aktivieren**. Die Bosch-App zeigt nur die Zeiten des aktiven Plans; diese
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
der Wochenpläne, zwei [Aktionen](#aktionen) und eine automatische
[Sicherung vor jedem Schreiben](#sicherungen).

## Voraussetzungen

- Home Assistant 2026.6.0 oder neuer.
- Ein Bosch Smart Home Controller im lokalen Netz.
- Die Integration **Bosch SHC** (`bosch_shc`), eingerichtet und funktionierend.
  Diese Integration übernimmt Host und Client-Zertifikat aus deren Eintrag und
  folgt ihm, wenn sie sich ändern.

  Der Einrichtungsdialog bietet auch an, Host, Zertifikat und Schlüssel von Hand
  einzugeben. Das Zertifikat muss beim Controller bereits registriert sein.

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
werden nicht gezeigt. Ein Thermometer-Knopf in der Kachel eines Raums öffnet
den Detaildialog seines Thermostats (die Klima-Entität der Integration
`bosch_shc`); dort lassen sich Solltemperatur und Betriebsart direkt ändern.

`extra_climates` ergänzt für jede aufgeführte Klima-Entität, die nicht vom
Bosch-Controller geregelt wird, eine schlichte Kachel – etwa ein Thermostat
eines anderen Herstellers, dessen Zeitplan im Gerät oder in dessen eigener App
liegt. Die Kachel zeigt Ist- und Solltemperatur und die Betriebsart aus Home
Assistant sowie einen Hinweis, dass der Zeitplan woanders liegt; Tippen öffnet
den Detaildialog der Entität. Wochenbalken und Editor gibt es dort nicht. Eine
nicht verfügbare Entität wird als solche angezeigt.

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

Beide Aktionen sind **nur für Administratoren**. Den Raum wählt man über eine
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
wird die neueste Sicherung des Raums verwendet.

```yaml
action: bosch_shc_schedule.restore_backup
data:
  room_id: hz_1
  file: hz_1_20260101T120000000000Z.json   # optional
```

Geschrieben werden nur Pläne, die von der Sicherung abweichen. `System`-Pläne
und inzwischen gelöschte Pläne werden übersprungen, der aktive Plan bleibt. Der
aktuelle Stand wird vorher gesichert, sodass sich auch das Zurückspielen
rückgängig machen lässt.

## Sicherungen

Vor jedem Schreiben (Ändern, Aktivieren, Zurückspielen) werden die Pläne des
Raums unter `/config/bosch_shc_schedule/backups/<room_id>_<UTC-Zeit>.json`
gespeichert. Je Raum bleiben die neuesten 50 erhalten. Schlägt die Sicherung
fehl, wird nichts geschrieben.

## Grenzen

- `System`-Pläne sind **nur lesbar** (aktivieren geht).
- Pläne können noch **nicht angelegt oder gelöscht** werden; diese Anfragen sind
  ungetestet.
- Für einen Plan gilt:
  - jeder Tag hat einen ersten Schaltpunkt um `00:00`,
  - Uhrzeiten liegen im 15-Minuten-Raster,
  - Temperaturen von 5–30 °C in Schritten von 0,5.
- Die Schnittstelle des Controllers ist nicht dokumentiert. Die Integration
  sendet `api-version: 3.2` und wurde mit der Controller-Firmware 10.37 getestet.
- Bei mehreren Controllern mit gleichen Raum-IDs sprechen Karte und `room_id`
  den zuerst geladenen an.

## Entwicklung

Tests ohne Home Assistant (jedes Betriebssystem; benötigt `pytest` und
`aiohttp`):

```bash
pytest tests
```

Die Home-Assistant-Tests brauchen Linux (oder WSL) und eine eigene virtuelle
Umgebung:

```bash
python3.14 -m venv ~/venvs/bosch-shc-schedule-ha
~/venvs/bosch-shc-schedule-ha/bin/pip install -r requirements-test-ha.txt
~/venvs/bosch-shc-schedule-ha/bin/python -m pytest -c tests_integration/pytest.ini --rootdir=. tests_integration
```

Tests der Karte (Node.js, ohne Abhängigkeiten):

```bash
node --test custom_components/bosch_shc_schedule/frontend/dev/
```

Lint: `ruff check .` und `ruff format --check .`

## Acknowledgements

Developed with the assistance of Claude (Anthropic).

## Lizenz

[MIT](LICENSE). Dieses Projekt steht in keiner Verbindung zu Bosch.
