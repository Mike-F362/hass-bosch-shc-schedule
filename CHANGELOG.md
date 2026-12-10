# Changelog

All notable changes to this project are documented in this file. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the
project uses [Semantic Versioning](https://semver.org/).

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
