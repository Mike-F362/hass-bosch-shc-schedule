# Changelog

All notable changes to this project are documented in this file. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the
project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Card option `layout: overview`: every room with heating schedules as a tile
  in a grid (`min_tile_width`, default 360 px). **Edit** opens one tile across
  the full width with the editor; unsaved changes are confirmed before another
  tile opens or the open tile closes. Rooms without schedules are named in one
  line instead of getting empty tiles. The single-room layout stays the default.
- The card shows the current and target temperature of a room when the
  websocket API sends `current_temperature` / `setpoint_temperature`. The
  backend does not send them yet.

### Changed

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
