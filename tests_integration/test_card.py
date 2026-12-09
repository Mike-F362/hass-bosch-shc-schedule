"""The card is served by the integration and loaded as a frontend module."""

from __future__ import annotations

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.bosch_shc_schedule.card import CARD_FILE, CARD_URL


async def test_card_is_an_extra_module_with_version(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    urls = [url for url in hass.data[DATA_EXTRA_MODULE_URL].urls if CARD_URL in url]

    assert len(urls) == 1
    assert urls[0].startswith(f"{CARD_URL}?v=")
    assert len(urls[0].removeprefix(f"{CARD_URL}?v=")) == 12


async def test_card_file_is_served(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    hass_client: ClientSessionGenerator,
) -> None:
    client = await hass_client()

    response = await client.get(CARD_URL)

    assert response.status == 200
    assert await response.read() == CARD_FILE.read_bytes()


async def test_dev_files_are_not_served(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    hass_client: ClientSessionGenerator,
) -> None:
    client = await hass_client()

    response = await client.get("/bosch_shc_schedule/dev/demo.html")

    assert response.status == 404
