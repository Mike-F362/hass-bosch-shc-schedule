# Contributing

Bug reports and pull requests are welcome. Reports from controllers with
another firmware, or with a setup this integration has not seen, help most: the
controller's interface is undocumented.

## Never commit real controller data

This matters more than style. Answers of a real controller contain the names of
rooms and plans, IDs, and the times a home is empty.

- Test data is **invented**; only its structure is real.
- Use addresses reserved for documentation: `192.0.2.x`, `00-00-5E-00-53-xx`.
- Never commit certificates, keys or backups. The only certificate in the
  integration is Bosch's public root CA (see [NOTICE](NOTICE)).
- Check diagnostics, logs and screenshots before attaching them to an issue.

## Development

Python 3.14, as Home Assistant itself. There are two test suites, and they need
separate environments and separate runs:

- `tests/` imports the modules without Home Assistant and runs on any system.
- `tests_integration/` runs against Home Assistant and needs Linux or WSL.

The commands for both, for the card tests (Node.js 22 or newer) and for Ruff are
in the [README](README.md#development). No test talks to a real controller.

## Things worth knowing before you change them

- **Entity IDs, unique IDs, device identifiers and action fields are an
  interface.** Changing them breaks dashboards, automations and history, even
  when it looks cosmetic. Say so in the pull request.
- **Every write to the controller is preceded by a backup**, except activating a
  plan. If the backup fails, nothing is written.
- **Texts come in English and German.** Change `strings.json`,
  `translations/en.json` and `translations/de.json` together, and `README.md`
  together with `README_de.md`.
- **The card has its own version number**, `CARD_VERSION` in
  `bosch-schedule-card.js`. Raise it with every change of the card.

## Pull requests

Keep the diff focused, add an entry to `CHANGELOG.md` under `## [Unreleased]`,
and explain *why* in the commit message; the *what* is already in the diff.
