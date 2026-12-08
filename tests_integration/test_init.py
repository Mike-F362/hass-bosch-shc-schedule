"""Setup, unload and following the bosch_shc entry."""

from __future__ import annotations

import ssl
from unittest.mock import patch

import aiohttp
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.bosch_shc_schedule.const import (
    CONF_SSL_CERTIFICATE,
    CONF_SSL_KEY,
    DOMAIN,
)

from .conftest import BASE, CONTROLLER_ID, HOST, mock_controller, requests_to

NEW_HOST = "192.0.2.20"
NEW_BASE = f"https://{NEW_HOST}:8444/smarthome"


async def test_setup_and_unload(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    assert loaded_entry.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    await hass.async_block_till_done()

    assert loaded_entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_retries_while_controller_is_unreachable(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    aioclient_mock.get(f"{BASE}/rooms", exc=aiohttp.ClientConnectionError())

    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_fails_when_bosch_shc_entry_is_gone(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    bosch_shc_entry: MockConfigEntry,
) -> None:
    await hass.config_entries.async_remove(bosch_shc_entry.entry_id)

    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_ERROR


async def test_setup_fails_on_unreadable_certificate(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    with patch(
        "custom_components.bosch_shc_schedule.connection.build_ssl_context",
        side_effect=ssl.SSLError("bad key"),
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_ERROR


async def test_manual_entry_uses_its_own_connection(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_controller(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=CONTROLLER_ID,
        data={
            CONF_HOST: HOST,
            CONF_SSL_CERTIFICATE: "/config/cert.pem",
            CONF_SSL_KEY: "/config/key.pem",
        },
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("select.hz_1_heating_schedule") is not None


async def test_follows_a_new_host_of_the_bosch_shc_entry(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    bosch_shc_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    mock_controller(aioclient_mock, NEW_BASE)

    hass.config_entries.async_update_entry(
        bosch_shc_entry, data={**bosch_shc_entry.data, CONF_HOST: NEW_HOST}
    )
    await hass.async_block_till_done()

    assert loaded_entry.state is ConfigEntryState.LOADED
    assert requests_to(aioclient_mock, f"{NEW_BASE}/rooms") == 1


async def test_other_bosch_shc_changes_do_not_reload(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    bosch_shc_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    hass.config_entries.async_update_entry(bosch_shc_entry, title="renamed")
    await hass.async_block_till_done()

    assert requests_to(aioclient_mock, f"{BASE}/rooms") == 1


async def test_removing_the_bosch_shc_entry_stops_the_integration(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    bosch_shc_entry: MockConfigEntry,
) -> None:
    await hass.config_entries.async_remove(bosch_shc_entry.entry_id)
    await hass.async_block_till_done()

    assert loaded_entry.state is ConfigEntryState.SETUP_ERROR
