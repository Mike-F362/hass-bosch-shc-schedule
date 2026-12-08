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
