"""Config flow: from a bosch_shc entry, manual, and the error paths."""

from __future__ import annotations

from collections.abc import Generator
import ssl
from unittest.mock import patch

import aiohttp
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.bosch_shc_schedule.const import (
    CONF_BOSCH_SHC_ENTRY_ID,
    CONF_SSL_CERTIFICATE,
    CONF_SSL_KEY,
    DOMAIN,
)

from .conftest import BASE, CONTROLLER_ID, HOST, mock_controller

MANUAL_INPUT = {
    CONF_HOST: f" {HOST} ",
    CONF_SSL_CERTIFICATE: "bosch_shc/cert.pem",
    CONF_SSL_KEY: "/abs/key.pem",
}


@pytest.fixture(autouse=True)
def no_setup() -> Generator[None]:
    """The flow is tested on its own; setting the entry up is not."""
    with patch(
        "custom_components.bosch_shc_schedule.async_setup_entry", return_value=True
    ):
        yield


async def _start(hass: HomeAssistant) -> dict:
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def test_without_bosch_shc_entry_asks_manually(hass: HomeAssistant) -> None:
    result = await _start(hass)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual"


async def test_from_bosch_shc_entry_stores_only_its_id(
    hass: HomeAssistant,
    bosch_shc_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    mock_controller(aioclient_mock)
    result = await _start(hass)
    assert result["type"] is FlowResultType.MENU

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "bosch_shc"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_BOSCH_SHC_ENTRY_ID: bosch_shc_entry.entry_id}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "shc-test"
    assert result["data"] == {CONF_BOSCH_SHC_ENTRY_ID: bosch_shc_entry.entry_id}
    assert result["result"].unique_id == CONTROLLER_ID


async def test_same_controller_cannot_be_added_twice(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    bosch_shc_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    mock_controller(aioclient_mock)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "manual"}
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MANUAL_INPUT
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_manual_resolves_relative_paths_against_config_dir(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_controller(aioclient_mock)
    result = await _start(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MANUAL_INPUT
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        CONF_HOST: HOST,
        CONF_SSL_CERTIFICATE: hass.config.path("bosch_shc/cert.pem"),
        CONF_SSL_KEY: hass.config.path("/abs/key.pem"),
    }
    assert result["result"].unique_id == CONTROLLER_ID


async def test_manual_unreachable_controller(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(
        f"{BASE}/public/information", exc=aiohttp.ClientConnectionError()
    )
    result = await _start(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MANUAL_INPUT
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_manual_unreadable_certificate(hass: HomeAssistant) -> None:
    result = await _start(hass)

    with patch(
        "custom_components.bosch_shc_schedule.connection.build_ssl_context",
        side_effect=ssl.SSLError("bad key"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], MANUAL_INPUT
        )

    assert result["errors"] == {"base": "invalid_certificate"}


async def test_manual_invalid_host(hass: HomeAssistant) -> None:
    result = await _start(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**MANUAL_INPUT, CONF_HOST: "not a host/"}
    )

    assert result["errors"] == {"base": "invalid_host"}


async def test_error_then_retry_succeeds(
    hass: HomeAssistant,
    bosch_shc_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    aioclient_mock.get(f"{BASE}/public/information", status=500)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "bosch_shc"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_BOSCH_SHC_ENTRY_ID: bosch_shc_entry.entry_id}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    aioclient_mock.clear_requests()
    mock_controller(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_BOSCH_SHC_ENTRY_ID: bosch_shc_entry.entry_id}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
