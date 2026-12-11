# Bosch SHC Schedules

*[Deutsche Version](README_de.md)*

A Home Assistant custom integration to **read, change and activate the heating
schedules** (weekly plans) of a Bosch Smart Home Controller (SHC). The Bosch app
only shows the times of the active plan; this integration shows and edits all of
them.

It talks to the controller locally and runs next to the Home Assistant
integration [Bosch SHC](https://www.home-assistant.io/integrations/bosch_shc/).

> The controller API used here is undocumented. Use at your own risk.

## Features

For every room that has heating schedules:

| Entity | Purpose |
|---|---|
| `select.hz_<n>_heating_schedule` | Shows the active plan; selecting another one activates it. Options: named plans A–Z, then unnamed ones (`Plan <id>`), then `System`. |
| `sensor.hz_<n>_heating_next_change` | Time of the next setpoint change, with the attributes `next_temperature` and `active_schedule`. Unknown while the controller announces none (for example with a window open). |

`hz_<n>` is the controller's room ID, so entity IDs stay the same when a room is
renamed in the Bosch app. The schedules are read every 5 minutes, the room list
every hour.

In addition there are a [dashboard card](#dashboard-card) to view and edit the
weekly plans, two [actions](#actions) and an automatic
[backup before every write](#backups).

## Requirements

- Home Assistant 2026.6.0 or newer.
- A Bosch Smart Home Controller on the local network.
- The **Bosch SHC** integration (`bosch_shc`), set up and working. This
  integration takes host and client certificate from its config entry and
  follows it when they change.

  The setup dialog also offers to enter host, certificate and key by hand. The
  certificate must already be registered with the controller.

## Installation

### HACS (custom repository)

1. HACS → ⋮ → *Custom repositories*.
2. Add `https://github.com/Mike-F362/hass-bosch-shc-schedule`, category
   *Integration*. HACS can only read public repositories.
3. Download **Bosch SHC Schedules** and restart Home Assistant.

### Manual

Copy the folder `custom_components/bosch_shc_schedule` into the
`custom_components` folder of your Home Assistant configuration and restart.

### Setup

*Settings → Devices & services → Add integration → Bosch SHC Schedules*, then
choose *From the Bosch SHC integration*.

## Dashboard card

The integration serves the card itself; no dashboard resource has to be added.

```yaml
type: custom:bosch-schedule-card
layout: overview  # optional: single (default) or overview
room: hz_1        # optional, single: room selected at first
title: Heating    # optional: default is "Heating schedules"
min_tile_width: 360  # optional, overview: minimum tile width in px (240-1200)
extra_climates:      # optional, overview: thermostats outside the controller
  - climate.hobby_room
  - entity: climate.attic
    name: Attic                    # optional: default is the area, else the friendly name
    note: Schedule in the router   # optional: replaces the default hint
```

`layout: single` shows one room with a room picker. `layout: overview` shows
every room with heating schedules as a tile of its own (active plan,
current and target temperature, next change, week bars); tiles flow into as
many columns as fit. **Edit** opens the editor below the tile's week bars; the
tile keeps its width. Only one tile is open at a time, and unsaved changes are
confirmed before another tile opens or the tile closes.
Rooms of the controller without heating schedules are not shown.
A thermometer button in a room's tile opens the more-info dialog of the room's
thermostat (the climate entity of the `bosch_shc` integration), so its target
temperature and mode can be changed right there.

`extra_climates` adds a plain tile for each listed climate entity that is not
controlled by the Bosch controller, e.g. a thermostat of another brand whose
schedule lives in the device or its own app. The tile shows current and target
temperature and the mode from Home Assistant and a hint that the schedule is
kept elsewhere; tapping it opens the entity's more-info dialog. It has no week
bars and no editor. An unavailable entity is shown as such.

The card has a room picker, so one card covers all rooms. It works well as the
only card of a view:

```yaml
title: Heating schedules
path: heating-schedules
type: panel
cards:
  - type: custom:bosch-schedule-card
    layout: overview
```

Everyone can view the plans. Editing and activating needs an administrator.

## Actions

Both actions are **admin only**. The room is chosen by one of its entities (as
target) or by `room_id`.

### `bosch_shc_schedule.set_switch_points`

Replaces the switch points of one or more days of a plan. The other days stay as
they are.

```yaml
action: bosch_shc_schedule.set_switch_points
target:
  entity_id: select.hz_1_heating_schedule
data:
  schedule: Workday          # name as shown by the select entity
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

Writes back the plans of exactly one room from a backup. Without `file`, the
newest backup of the room is used.

```yaml
action: bosch_shc_schedule.restore_backup
data:
  room_id: hz_1
  file: hz_1_20260101T120000000000Z.json   # optional
```

Only plans that differ from the backup are written. `System` plans and plans
deleted in the meantime are skipped, and the active plan is not changed. The
current state is backed up first, so a restore can be undone.

## Backups

Before every write (changing, activating, restoring) the room's plans are saved
to `/config/bosch_shc_schedule/backups/<room_id>_<UTC time>.json`. The newest 50
per room are kept. If the backup fails, nothing is written.

## Limits

- `System` plans are **read-only** (they can be activated).
- Plans **cannot be created or deleted** yet; those requests are untested.
- A plan must follow these rules:
  - every day has a first switch point at `00:00`,
  - times are on a 15-minute raster,
  - temperatures are 5–30 °C in steps of 0.5.
- The controller API is undocumented. The integration sends `api-version: 3.2`
  and was tested with controller firmware 10.37.
- With several controllers that use the same room IDs, the card and `room_id`
  address the one loaded first.

## Development

Tests without Home Assistant (any OS; needs `pytest` and `aiohttp`):

```bash
pytest tests
```

Home Assistant tests need Linux (or WSL) and their own virtual environment:

```bash
python3.14 -m venv ~/venvs/bosch-shc-schedule-ha
~/venvs/bosch-shc-schedule-ha/bin/pip install -r requirements-test-ha.txt
~/venvs/bosch-shc-schedule-ha/bin/python -m pytest -c tests_integration/pytest.ini --rootdir=. tests_integration
```

Card tests (Node.js, no dependencies):

```bash
node --test custom_components/bosch_shc_schedule/frontend/dev/
```

Lint: `ruff check .` and `ruff format --check .`

## Acknowledgements

Developed with the assistance of Claude (Anthropic).

## License

[MIT](LICENSE). This project is not affiliated with or endorsed by Bosch.
