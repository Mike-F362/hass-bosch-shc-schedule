# Changelog

All notable changes to this project are documented in this file. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the
project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0] - 2026-12-22

### Before you update

- Home Assistant 2026.10.4 or newer is required.
- Making a schedule active no longer takes a backup, and `restore_backup` fails
  with an error if nothing would change. Automations that call it may have to
  handle that.
- Backups move to `bosch_shc_schedule/backups/<controller>/`. With several
  entries the old ones stay where they are; move them by hand to restore them.
- If a room has several schedules with the same name, the one called " (2)" may
  change once. Check automations that use it.
- Devices and entities of rooms that were deleted in the Bosch app are removed
  from Home Assistant.
- The controller's certificate is always verified, and a client key protected
  by a password is refused.
- Entity IDs, unique IDs and history do not change.

### Added

- *Reconfigure*: the connection of an entry can be changed without removing it –
  a new host or certificate paths for a manual setup, or a switch between
  following a Bosch SHC entry and a manual setup. It must be the same
  controller. An entry still titled with its old host gets the new title; a
  title you chose is kept.
- New action `bosch_shc_schedule.list_backups` (admin only, returns data): the
  backups of the targeted rooms, or of all rooms, newest first, with file name,
  time, reason, schedule and whether restoring it would change anything.
- `restore_backup` can return which schedules it restored and which it skipped,
  and why.
- Diagnostics for the entry: kind of setup, number of rooms and schedules, switch
  points per day and the kind of the last error. They name neither host, MAC
  address, certificate paths, rooms and schedules nor times and temperatures.
- Card option `layout: overview`: every room with heating schedules as a tile
  in a grid (`min_tile_width`, default 360 px). **Edit** opens the editor below
  the tile's week bars; the tile keeps its width and only grows downward.
  Unsaved changes are confirmed before another tile opens or the open tile
  closes. Rooms without schedules are left out. The single-room layout stays
  the default.
- Card option `extra_climates`: plain tiles in the same grid for thermostats
  the controller does not control (any `climate` entity, optional `name` and
  `note`). They show current and target temperature and mode from Home
  Assistant and a hint that the schedule is kept in the device or its app;
  tapping opens the more-info dialog. No week bars, no editor.
- A thermometer button in each room tile opens the more-info dialog of the
  room's thermostat. It needs an enabled climate entity that `bosch_shc` created
  for the room: the `bosch_shc` variant from HACS creates one, the integration
  that ships with Home Assistant does so since 2026.11. The `rooms` websocket
  answer carries the new field `climate_entity_id` (`null` without one).
- Measured and target temperature per room: the integration also reads the
  room's `TemperatureLevel` service (the value the Bosch app shows as measured
  temperature) and sends `current_temperature` and `setpoint_temperature` with
  every room over the websocket API; the card shows both.
- Issue forms, a [security policy](SECURITY.md), a
  [contribution guide](CONTRIBUTING.md) and a [NOTICE](NOTICE) for the shipped
  Bosch root CA.

### Changed

- The card is now version 0.6.0. It has its own version number, separate from
  the integration's; the browser console shows it when the card loads, which
  helps to spot an outdated card in the cache.
- The card keeps itself up to date: it reloads when an entity of the
  integration changes state, every five minutes while it is visible, and after
  a failed load (after 30 s, 60 s, then every five minutes). Unsaved changes are
  kept on every reload.
- The card shows errors in its own language (English or German) instead of the
  server's English text.
- Larger touch targets (40 px) in the card, switch points in two lines in narrow
  columns, and more contrast for "Unsaved changes", today's day and text
  buttons.
- Tile buttons (edit or view, close, thermostat) are tinted icons; their text
  is in the tooltip. The hint below the week bars is gone.
- The card calls the controller's SYSTEM plan "predefined", as the Bosch app
  does ("System (predefined)"). The select entity keeps the label `System`.
- Finer time scale in the card: hour labels every 2 h, every hour in wide
  views; strokes every half hour on the axis (every quarter hour where plans
  are edited); guide lines through the day bars every hour, stronger every 6 h.
- Making a schedule active no longer takes a backup. A restore never changes
  the active schedule, so these backups held nothing to restore and pushed
  backups of real changes out of the 50 kept per room.
- `restore_backup` without `file` restores the newest backup that differs from
  the current schedules, and skips files that cannot be read. A restore that
  would change nothing now fails with an error instead of reporting success.
- A restore decides schedule by schedule: a backed-up schedule that breaks a
  rule (for example a time off the 5-minute raster) is skipped, the others are
  restored. Before, the whole restore was refused.
- Backups are kept per controller in
  `bosch_shc_schedule/backups/<controller>/`. With a single entry, existing
  backups are moved there on the first start; with several entries they stay
  where they are and a warning in the log says so.
- Schedules with the same name are numbered " (2)", " (3)" by their id instead
  of the order the controller lists them in, which can change with a firmware
  update.
- New room devices suggest the room name as area; Home Assistant creates the
  area if it does not exist yet. Existing devices keep their area.

### Fixed

- Schedules with switch points on a 5-minute raster, as the Bosch app stores
  them (for example 06:05), can be changed and restored, in the card and with
  the actions. Before, any write to such a schedule was refused, even for a day
  without such a time. Times between the 5-minute steps are still refused.
- A room that loses its heating schedules makes its select and sensor
  unavailable instead of logging an error every five minutes.
- A change the controller accepted is no longer reported as failed when only
  reading the room back fails afterwards. The entities show the written state,
  and the room is read again in the background.
- A poll running while a schedule is saved no longer brings back the previous
  state of that room.
- A room that cannot be read in three polls in a row (15 minutes) becomes
  unavailable instead of showing its last state forever. It returns as soon as
  it can be read again.
- Devices and entities of rooms deleted in the Bosch app are removed. A room
  renamed in the Bosch app renames its device; a name set in Home Assistant is
  kept.
- If `set_switch_points` fails after some rooms or `restore_backup` after some
  schedules were written, the error names what was written.
- A backup cut off by a full disk is no longer left behind, and errors of the
  file system while listing backups no longer show as "Unknown error".
- A switch point outside of the day in the controller's answer makes only that
  room fail instead of the card's room list for all rooms.
- Typing into a field of the card is no longer undone when a notice fades, a
  thermostat changes or a reload ends, and a click on "Save" right after typing
  is no longer lost.
- A schedule changed elsewhere (e.g. in the Bosch app) no longer leads to a dead
  end: the card offers "Reload" and "Save anyway". After a write the controller
  did not confirm, the card checks what the controller holds and reports the
  save as done if the changes arrived.
- Unsaved changes in the card survive Home Assistant rebuilding the dashboard
  (for example after a reconnect) and are restored with a notice.

### Security

- The controller's certificate is always verified. Bosch's public root CA now
  ships with the integration and is used when `boschshcpy` (installed with
  `bosch_shc`) is not there; before, verification was switched off in that
  case, for example with a manual setup.
- A client key protected by a password is refused with an error. Before, OpenSSL
  asked for the pass phrase on the console Home Assistant was started from and
  waited there.

## [0.1.0] - 2026-12-10

First version.

### Added

- Config flow that takes host and client certificate from a `bosch_shc` entry
  and follows it, with manual entry as an alternative.
- Per room with heating schedules: a select entity for the active plan (named
  plans A–Z, then unnamed ones, then `System`) and a sensor for the next
  setpoint change.
- Dashboard card `custom:bosch-schedule-card` (options `room`, `title`) to view,
  edit and activate weekly plans, served by the integration.
- Admin-only actions `set_switch_points` and `restore_backup`.
- Websocket API for the card.
- Backup of a room before every write, newest 50 per room.
- English and German translations.

### Fixed

Found during live testing before this release:

- Requests without a body, such as activating a plan, are sent without a
  `Content-Type` header. With the header, the request failed with HTTP 415
  (unsupported media type).
- A schedule is only written to the room it was read from.
- The card sometimes showed "Custom element doesn't exist:
  bosch-schedule-card". Cause, confirmed in a running Home Assistant 2026.8.3:
  when the card loaded before the frontend had installed its scoped custom
  element registry polyfill, it was defined in the native registry, where Home
  Assistant does not look. The card now waits for the `home-assistant` element
  to be defined before defining itself.
- The card's "delete switch point" button sits next to the inputs instead of at
  the far edge of wide views.

### Known limitations

- `System` plans are read-only.
- Plans cannot be created or deleted.
- If re-reading a room fails right after a successful write, the card reports
  that writing failed.

[Unreleased]: https://github.com/Mike-F362/hass-bosch-shc-schedule/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/Mike-F362/hass-bosch-shc-schedule/releases/tag/v0.2.0
[0.1.0]: https://github.com/Mike-F362/hass-bosch-shc-schedule/tree/55f06756787143ae0baf141f5cca84737d9e3fa9
