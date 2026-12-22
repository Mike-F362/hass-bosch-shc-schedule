# Security policy

## Reporting a vulnerability

**Please do not open a public issue for security problems.**

Use GitHub's private reporting instead:
[Report a vulnerability](https://github.com/Mike-F362/hass-bosch-shc-schedule/security/advisories/new).
It stays between you and the maintainer until a fix is published.

This is a spare-time project, so please be patient, but do follow up if you
hear nothing after two weeks.

Fixes are made for the newest release only.

## What is in scope

The integration talks to the Smart Home Controller with a client certificate
that is allowed to control it. It stores the paths of the certificate and key
files, or takes them from the `bosch_shc` entry; it does not copy the files.
Relevant classes of problem:

- certificate, key, addresses or names appearing in diagnostics, or the key in
  logs or error messages;
- the verification of the controller's certificate being weakened or bypassed.
  That the host name is not checked is known and explained in the
  [README](README.md#requirements);
- a user without administrator rights changing or activating plans, or reading
  backups;
- reading, writing or deleting files outside the backup folder, for example
  with a file name passed to `restore_backup`;
- room or plan names being run as HTML or script in the card.

Out of scope: the Smart Home Controller, its firmware and the Bosch app. Report
that to Bosch, not here.

## A note on your data

Heating plans show when a home is usually empty. Backups hold them in full,
with the names of rooms and plans, and the backup folder is named after the
controller's MAC address. Check backups, logs and screenshots before attaching
them to an issue. The part of this integration in the diagnostics download
contains none of this, only counts and kinds of errors.
