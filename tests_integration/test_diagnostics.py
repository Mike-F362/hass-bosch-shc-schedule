"""Diagnostics: useful for a bug report, but nothing that names a household."""

from __future__ import annotations

import json

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.bosch_shc_schedule.const import DOMAIN, ROOMS_REFRESH_INTERVAL
from custom_components.bosch_shc_schedule.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import (
    BASE,
    CONTROLLER_ID,
    HOST,
    VACATION_ID,
    WORKDAY_ID,
    fake_controller,
    load_fixture,
    mock_controller,
    next_update,
)

CERTIFICATE = "/config/certificates/client-cert.pem"
KEY = "/config/certificates/client-key.pem"


@pytest.fixture(autouse=True)
async def diagnostics_integration(hass: HomeAssistant) -> None:
    """Home Assistant's own download of diagnostics."""
    assert await async_setup_component(hass, "diagnostics", {})


@pytest.fixture
def manual_entry(hass: HomeAssistant) -> MockConfigEntry:
    """An entry that stores host and certificate paths itself."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=HOST,
        unique_id=CONTROLLER_ID,
        data={"host": HOST, "ssl_certificate": CERTIFICATE, "ssl_key": KEY},
    )
    entry.add_to_hass(hass)
    return entry


def secrets() -> set[str]:
    """Everything in entry and fixtures that must not show up."""
    room_names = {room["name"] for room in load_fixture("rooms.json")}
    plan_names = {
        plan["name"].strip()
        for plan in load_fixture("schedules_hz_1.json")["scheduleData"]
        if (plan.get("name") or "").strip()
    }
    assert room_names
    assert plan_names
    return {
        HOST,
        CONTROLLER_ID,
        CERTIFICATE,
        KEY,
        WORKDAY_ID,
        VACATION_ID,
        *room_names,
        *plan_names,
    }


def assert_no_secrets(diagnostics: object) -> None:
    text = json.dumps(diagnostics, ensure_ascii=False).casefold()
    assert [secret for secret in secrets() if secret.casefold() in text] == []


async def test_shows_the_shape_of_rooms_and_plans(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    loaded_entry: MockConfigEntry,
) -> None:
    diagnostics = await get_diagnostics_for_config_entry(
        hass, hass_client, loaded_entry
    )

    plans = load_fixture("schedules_hz_1.json")["scheduleData"]
    assert diagnostics["setup"] == "follows_bosch_shc"
    assert diagnostics["api_version"] == "3.2"
    assert diagnostics["state"] == "loaded"
    assert diagnostics["setup_error"] is None
    controller = diagnostics["controller"]
    assert controller["last_update_success"] is True
    assert controller["last_error"] is None
    assert controller["rooms_listed"] == 3
    assert controller["rooms_with_schedules"] == 2
    assert controller["schedules"] == 2 * len(plans)
    assert [room["has_climate_state"] for room in controller["rooms"]] == [True, False]
    vacation = controller["rooms"][0]["schedules"][0]
    assert vacation == {
        "type": "CUSTOM",
        "active": False,
        "named": True,
        "keeps_the_rules": True,
        "switch_points_per_day": {
            profile["day"]: len(profile["switchPoints"])
            for profile in plans[0]["profiles"]
        },
    }


async def test_marks_the_active_plan_and_plans_that_cannot_be_written(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    rooms = fake_controller(aioclient_mock)
    # 06:07 is off the 5-minute raster; the plan is read, but refused in a write.
    points = rooms["hz_1"].schedule(WORKDAY_ID)["profiles"][0]["switchPoints"]
    points[1]["startTimeMinutes"] = 367
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    diagnostics = await get_diagnostics_for_config_entry(
        hass, hass_client, config_entry
    )

    plans = diagnostics["controller"]["rooms"][0]["schedules"]
    active = [plan for plan in plans if plan["active"]]
    assert len(active) == 1
    assert active[0]["keeps_the_rules"] is False
    assert "367" not in json.dumps(diagnostics)
    assert "06:07" not in json.dumps(diagnostics)


async def test_manual_entry_shows_no_host_paths_or_names(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    manual_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    mock_controller(aioclient_mock)
    assert await hass.config_entries.async_setup(manual_entry.entry_id)
    await hass.async_block_till_done()

    diagnostics = await get_diagnostics_for_config_entry(
        hass, hass_client, manual_entry
    )

    assert diagnostics["setup"] == "manual"
    assert diagnostics["controller"]["rooms_with_schedules"] == 2
    assert_no_secrets(diagnostics)


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        pytest.param(
            {"exc": TimeoutError()},
            {"type": "BoschShcConnectionError"},
            id="unreachable",
        ),
        pytest.param(
            {"status": 500, "text": "Living Room"},
            {"type": "BoschShcResponseError", "http_status": 500},
            id="http-error",
        ),
        pytest.param(
            {"json": [{"name": "Living Room"}]},
            {"type": "BoschShcInvalidResponseError"},
            id="malformed-answer",
        ),
    ],
)
async def test_last_error_names_its_kind_but_quotes_nothing(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    failure: dict[str, object],
    expected: dict[str, object],
) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE}/rooms", **failure)
    # Long enough for the room list to be due as well: it is what fails.
    await next_update(hass, freezer, ROOMS_REFRESH_INTERVAL)

    # Called directly: the access token of hass_client has expired by now.
    diagnostics = await async_get_config_entry_diagnostics(hass, loaded_entry)

    assert diagnostics["controller"]["last_update_success"] is False
    assert diagnostics["controller"]["last_error"] == expected
    assert_no_secrets(diagnostics)


async def test_entry_that_failed_to_set_up_still_has_diagnostics(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    manual_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    aioclient_mock.get(f"{BASE}/rooms", exc=TimeoutError())
    assert not await hass.config_entries.async_setup(manual_entry.entry_id)
    await hass.async_block_till_done()
    assert manual_entry.state is ConfigEntryState.SETUP_RETRY

    diagnostics = await get_diagnostics_for_config_entry(
        hass, hass_client, manual_entry
    )

    assert diagnostics == {
        "setup": "manual",
        "api_version": "3.2",
        "state": "setup_retry",
        "setup_error": "update_failed",
    }
