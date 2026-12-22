# Bosch SHC Schedules

*[Deutsche Version](README_de.md)*

An **unofficial** Home Assistant custom integration to **read, change and
activate the heating schedules** (weekly plans) of a Bosch Smart Home Controller
(SHC). The Bosch app only shows the times of the active plan; this integration
shows and edits all of them.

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
weekly plans, three [actions](#actions) and an automatic
[backup before every change](#backups).

## Requirements

- Home Assistant 2026.10.4 or newer.
- A Bosch Smart Home Controller on the local network.
- The **Bosch SHC** integration (`bosch_shc`), set up and working. This
  integration takes host and client certificate from its config entry and
  follows it when they change.

  The setup dialog also offers to enter host, certificate and key by hand. The
  certificate must already be registered with the controller.

  The controller's certificate is always checked against Bosch's public root
  CA ("Smart Home Controller Productive Root CA"). It comes from `boschshcpy`
  when `bosch_shc` is installed and otherwise from a copy shipped with this
  integration. The host name is not checked: the controller's certificate
  does not name its address, so any controller with a certificate from Bosch
  is accepted (the same as `bosch_shc` does). A client key protected by a
  password is not supported.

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

To change the connection later – for example after the controller got a new
address or a new client certificate – open the entry's menu (⋮) and choose
*Reconfigure*. You can also switch between *From the Bosch SHC integration*
and a manual setup there. It has to be the same controller; for another
controller add a new entry.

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
thermostat, so its target temperature and mode can be changed right there. It
needs an enabled climate entity that `bosch_shc` created for the room: the
`bosch_shc` variant from HACS creates one per room, the integration that ships
with Home Assistant does so since 2026.11. Without one, the button does not
appear.

`extra_climates` adds a plain tile for each listed climate entity that is not
controlled by the Bosch controller, e.g. a thermostat of another brand whose
schedule lives in the device or its own app. The tile shows current and target
temperature and the mode from Home Assistant and a hint that the schedule is
kept elsewhere; tapping it opens the entity's more-info dialog. It has no week
bars and no editor. An unavailable entity is shown as such.

The card keeps itself up to date: it reloads when an entity of this
integration changes state, every five minutes while it is visible, and after a
failed load. Unsaved changes are kept. If a plan was changed elsewhere (for
example in the Bosch app) while it was edited in the card, saving shows
**Reload** (discard your changes) and **Save anyway** (overwrite the other
change), each confirmed first.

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

All actions are **admin only**. The room is chosen by one of its entities (as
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
newest backup that differs from the current plans is used; files that cannot
be read are skipped.

```yaml
action: bosch_shc_schedule.restore_backup
data:
  room_id: hz_1
  file: hz_1_20260101T120000000000Z.json   # optional
response_variable: restored                  # optional
```

Only plans that differ from the backup are written. `System` plans, plans
deleted in the meantime and backed-up plans that break a rule (see
[Limits](#limits)) are skipped, the others are written; the active plan is not
changed. If nothing would change, the action fails with an error. The current
state is backed up first, so a restore can be undone. With
`response_variable`, the action returns the file and the plans restored and
skipped, with the reason.

If writing stops partway (for example the controller refuses the second
plan), the error names what was already written. Nothing is rolled back. The
same holds for `set_switch_points` with several rooms.

### `bosch_shc_schedule.list_backups`

Returns the backups of the chosen rooms, or of all rooms without a target,
newest first: file name, time, reason (`update`, `restore`, or `activate` for
backups of earlier versions), plan and whether restoring it would change
anything compared with the plans as last read.

```yaml
action: bosch_shc_schedule.list_backups
data:
  room_id: hz_1
response_variable: backups
```

## Backups

Before every change of a plan (changing, restoring) the room's plans are saved
to `/config/bosch_shc_schedule/backups/<controller>/<room_id>_<UTC time>.json`;
`<controller>` is the controller's ID (its MAC address). The newest 50 per room
are kept. If the backup fails, nothing is written. Activating a plan takes no
backup: a restore never changes the active plan.

Backups of earlier versions lay directly in `backups/`. With a single entry
they are moved to the controller's folder on the first start. With several
entries they stay where they are (a warning in the log says so); move them
into the folder of their controller by hand to restore them.

## Limits

- `System` plans are **read-only** (they can be activated).
- Plans **cannot be created or deleted** yet; those requests are untested.
- A plan must follow these rules:
  - every day has a first switch point at `00:00`,
  - times are on a 5-minute raster (as the Bosch app stores them),
  - temperatures are 5–30 °C in steps of 0.5.
- The controller API is undocumented. The integration sends `api-version: 3.2`
  and was tested with controller firmware 10.37.
- With several controllers that use the same room IDs, the card and `room_id`
  address the one loaded first: the card shows the rooms of both, but can save
  and activate plans only for the first. Backups are kept apart per controller.

## Diagnostics

*Settings → Devices & services → Bosch SHC Schedules → ⋮ → Download
diagnostics* helps with a [bug report](https://github.com/Mike-F362/hass-bosch-shc-schedule/issues).
This integration's part of the file holds the kind of setup, the number of
rooms and plans, the number of switch points per day and the kind of the last
error – no host, MAC address, certificate paths, room or plan names, times or
temperatures.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) before sending a change.

Tests without Home Assistant (any OS, Python 3.14):

```bash
pip install -r requirements-test.txt
pytest tests
```

Home Assistant tests need Linux (or WSL) and their own virtual environment:

```bash
python3.14 -m venv ~/venvs/bosch-shc-schedule-ha
~/venvs/bosch-shc-schedule-ha/bin/pip install -r requirements-test-ha.txt
# Again, with the versions Home Assistant fixes for its own dependencies:
~/venvs/bosch-shc-schedule-ha/bin/pip install -r requirements-test-ha.txt -c ~/venvs/bosch-shc-schedule-ha/lib/python3.14/site-packages/homeassistant/package_constraints.txt
~/venvs/bosch-shc-schedule-ha/bin/python -m pytest -c tests_integration/pytest.ini --rootdir=. tests_integration
```

Card tests (Node.js 22 or newer, no dependencies):

```bash
node --test "custom_components/bosch_shc_schedule/frontend/dev/*.test.mjs"
```

Lint: `ruff check .` and `ruff format --check .`

The card has a version number of its own (`CARD_VERSION` in
`bosch-schedule-card.js`), independent of the integration's. The browser console
shows it when the card loads, so an outdated card in the cache can be told
apart; the [changelog](CHANGELOG.md) names it with every change of the card.

## Acknowledgements

Developed with the assistance of Claude (Anthropic).

## License

[MIT](LICENSE). This project is not affiliated with or endorsed by Bosch.

`bosch_ca_chain.pem` is Bosch's public root CA, copied from `boschshcpy`
(BSD-3-Clause); see [NOTICE](NOTICE).
