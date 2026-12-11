# Changelog

All notable changes to this project are documented in this file. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the
project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- A thermometer button in each room tile opens the more-info dialog of the
  room's `bosch_shc` thermostat. The `rooms` websocket answer carries the new
  field `climate_entity_id` (`null` without an enabled climate entity).
- Tile buttons (edit or view, close, thermostat) are tinted icons; their text
  is in the tooltip. The hint below the week bars is gone.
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
- Measured and target temperature per room: the integration also reads the
  room's `TemperatureLevel` service (the value the Bosch app shows as measured
  temperature) and sends `current_temperature` and `setpoint_temperature` with
  every room over the websocket API; the card shows both.

### Changed

- The card calls the controller's SYSTEM plan "predefined", as the Bosch app
  does ("System (predefined)"). The select entity keeps the label `System`.
- Finer time scale in the card: hour labels every 2 h, every hour in wide
  views; strokes every half hour on the axis (every quarter hour where plans
  are edited); guide lines through the day bars every hour, stronger every 6 h.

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

[0.1.0]: https://github.com/Mike-F362/hass-bosch-shc-schedule/commits/main
