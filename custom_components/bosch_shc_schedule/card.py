"""Serve the Lovelace card and load it in every frontend session.

With the card registered as an extra frontend module,
``type: custom:bosch-schedule-card`` works without adding a dashboard
resource by hand. Only the card file is served, not ``frontend/dev/``.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Final

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN

CARD_FILE: Final = Path(__file__).parent / "frontend" / "bosch-schedule-card.js"
CARD_URL: Final = f"/{DOMAIN}/bosch-schedule-card.js"
_VERSION_LENGTH: Final = 12


async def async_register_card(hass: HomeAssistant) -> None:
    """Serve the card and add it to the frontend's extra modules.

    The URL carries a hash of the file as version, so browsers fetch the
    card again exactly when it has changed and may cache it otherwise.
    """
    version = await hass.async_add_executor_job(_file_version, CARD_FILE)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(CARD_FILE), cache_headers=True)]
    )
    add_extra_js_url(hass, f"{CARD_URL}?v={version}")


def _file_version(path: Path) -> str:
    """Short content hash of a file (blocking)."""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:_VERSION_LENGTH]
