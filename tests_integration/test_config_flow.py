"""Config flow: from a bosch_shc entry, manual, reconfigure, and the error paths."""

from __future__ import annotations

from collections.abc import Generator
import ssl
from unittest.mock import AsyncMock, patch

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

from .conftest import BASE, CONTROLLER_ID, HOST, load_fixture, mock_controller

MANUAL_INPUT = {
    CONF_HOST: f" {HOST} ",
    CONF_SSL_CERTIFICATE: "bosch_shc/cert.pem",
    CONF_SSL_KEY: "/abs/key.pem",
}


NEW_HOST = "192.0.2.20"
NEW_BASE = f"https://{NEW_HOST}:8444/smarthome"
OTHER_CONTROLLER_ID = "00-00-5e-00-53-02"

MANUAL_DATA = {
    CONF_HOST: HOST,
    CONF_SSL_CERTIFICATE: "/config/bosch_shc/cert.pem",
    CONF_SSL_KEY: "/config/bosch_shc/key.pem",
}


@pytest.fixture(autouse=True)
def setup_entry() -> Generator[AsyncMock]:
    """The flow is tested on its own; setting the entry up is not."""
    with patch(
        "custom_components.bosch_shc_schedule.async_setup_entry", return_value=True
    ) as mock:
        yield mock


@pytest.fixture
def manual_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Our entry, set up manually with absolute certificate paths."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=HOST, unique_id=CONTROLLER_ID, data=MANUAL_DATA
    )
    entry.add_to_hass(hass)
    return entry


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


def _suggested_values(result: dict) -> dict[str, object]:
    """The values a form is pre-filled with."""
    return {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description and "suggested_value" in key.description
    }


async def test_reconfigure_manual_prefills_the_stored_values(
    hass: HomeAssistant, manual_entry: MockConfigEntry
) -> None:
    result = await manual_entry.start_reconfigure_flow(hass)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual"
    assert _suggested_values(result) == MANUAL_DATA


async def test_reconfigure_manual_takes_new_host_and_reloads(
    hass: HomeAssistant,
    manual_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    setup_entry: AsyncMock,
) -> None:
    mock_controller(aioclient_mock, base=NEW_BASE)
    result = await manual_entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**MANUAL_DATA, CONF_HOST: f" {NEW_HOST} ", CONF_SSL_KEY: "bosch_shc/new.pem"},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert manual_entry.data == {
        **MANUAL_DATA,
        CONF_HOST: NEW_HOST,
        CONF_SSL_KEY: hass.config.path("bosch_shc/new.pem"),
    }
    assert manual_entry.title == NEW_HOST
    assert setup_entry.call_count == 1


async def test_reconfigure_keeps_a_renamed_title(
    hass: HomeAssistant,
    manual_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    hass.config_entries.async_update_entry(manual_entry, title="Controller")
    mock_controller(aioclient_mock, base=NEW_BASE)
    result = await manual_entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**MANUAL_DATA, CONF_HOST: NEW_HOST}
    )

    assert result["reason"] == "reconfigure_successful"
    assert manual_entry.title == "Controller"


async def test_reconfigure_rejects_another_controller(
    hass: HomeAssistant,
    manual_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    aioclient_mock.get(
        f"{NEW_BASE}/public/information", json={"macAddress": OTHER_CONTROLLER_ID}
    )
    aioclient_mock.get(f"{NEW_BASE}/rooms", json=load_fixture("rooms.json"))
    result = await manual_entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**MANUAL_DATA, CONF_HOST: NEW_HOST}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unique_id_mismatch"
    assert manual_entry.data == MANUAL_DATA


async def test_reconfigure_unreachable_keeps_the_entry(
    hass: HomeAssistant,
    manual_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    aioclient_mock.get(
        f"{NEW_BASE}/public/information", exc=aiohttp.ClientConnectionError()
    )
    result = await manual_entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**MANUAL_DATA, CONF_HOST: NEW_HOST}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert manual_entry.data == MANUAL_DATA


async def test_reconfigure_unreadable_certificate_keeps_the_entry(
    hass: HomeAssistant, manual_entry: MockConfigEntry
) -> None:
    result = await manual_entry.start_reconfigure_flow(hass)

    with patch(
        "custom_components.bosch_shc_schedule.connection.build_ssl_context",
        side_effect=ssl.SSLError("bad key"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**MANUAL_DATA, CONF_SSL_KEY: "bosch_shc/broken.pem"}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_certificate"}
    assert manual_entry.data == MANUAL_DATA


async def test_reconfigure_from_bosch_shc_to_manual(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    mock_controller(aioclient_mock)
    result = await config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "manual"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MANUAL_DATA
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data == MANUAL_DATA


async def test_reconfigure_from_manual_to_bosch_shc(
    hass: HomeAssistant,
    manual_entry: MockConfigEntry,
    bosch_shc_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    mock_controller(aioclient_mock)
    result = await manual_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.MENU

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "bosch_shc"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_BOSCH_SHC_ENTRY_ID: bosch_shc_entry.entry_id}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert manual_entry.data == {CONF_BOSCH_SHC_ENTRY_ID: bosch_shc_entry.entry_id}


async def test_reconfigure_bosch_shc_preselects_the_followed_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry, bosch_shc_entry: MockConfigEntry
) -> None:
    result = await config_entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "bosch_shc"}
    )

    assert result["type"] is FlowResultType.FORM
    assert _suggested_values(result) == {
        CONF_BOSCH_SHC_ENTRY_ID: bosch_shc_entry.entry_id
    }
