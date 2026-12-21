"""Constants for the Bosch SHC Schedules integration.

This module must not import Home Assistant: the API client and the data model
use it and are tested without Home Assistant installed.
"""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "bosch_shc_schedule"

# The integration whose config entry provides host and client certificate.
BOSCH_SHC_DOMAIN: Final = "bosch_shc"

# Local API of the Smart Home Controller (verified 2026-12-04).
DEFAULT_PORT: Final = 8444
API_VERSION: Final = "3.2"
REQUEST_TIMEOUT_SECONDS: Final = 10.0

DEFAULT_SCAN_INTERVAL: Final = timedelta(minutes=5)

# A room whose reads fail this many polls in a row (15 minutes) is shown as
# unavailable instead of with its last known state; it returns once read again.
ROOM_READ_FAILURES_BEFORE_UNAVAILABLE: Final = 3

# The room list changes rarely (rooms are added in the Bosch app); schedules
# and climate state are read on every update.
ROOMS_REFRESH_INTERVAL: Final = timedelta(hours=1)

# Config entry data. An entry either follows a bosch_shc entry (only its id is
# stored, host and certificate are read from it at setup) or carries the
# connection itself (manual setup). The certificate keys match bosch_shc's.
CONF_BOSCH_SHC_ENTRY_ID: Final = "bosch_shc_entry_id"
CONF_SSL_CERTIFICATE: Final = "ssl_certificate"
CONF_SSL_KEY: Final = "ssl_key"

# Backups of a room's schedules, taken before every write, live in
# <config>/bosch_shc_schedule/backups/; the newest ones per room are kept.
BACKUP_FOLDER: Final = "backups"
BACKUPS_PER_ROOM: Final = 50

# Answer of the climate service for rooms without heating (seen 2026-12-08).
HTTP_NOT_FOUND: Final = 404
ERROR_ENTITY_NOT_FOUND: Final = "ENTITY_NOT_FOUND"
