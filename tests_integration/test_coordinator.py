"""Polling: unreachable controller, failing rooms, room cache, new rooms."""

from __future__ import annotations

from datetime import timedelta

import aiohttp
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.bosch_shc_schedule.const import (
    DEFAULT_SCAN_INTERVAL,
    ROOMS_REFRESH_INTERVAL,
)

from .conftest import (
    BASE,
    VACATION_ID,
    climate_url,
    load_fixture,
    requests_to,
    schedules_url,
    temperature_url,
)


async def _next_update(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(DEFAULT_SCAN_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_unreachable_controller_makes_entities_unavailable(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(schedules_url("hz_1"), exc=aiohttp.ClientConnectionError())

    await _next_update(hass, freezer)

    assert hass.states.get("select.hz_1_heating_schedule").state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.hz_2_heating_next_change").state == (
        STATE_UNAVAILABLE
    )


async def test_failing_room_keeps_last_data_and_others_update(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    changed = load_fixture("schedules_hz_1.json")
    changed["activeScheduleId"] = VACATION_ID
    aioclient_mock.clear_requests()
    aioclient_mock.get(schedules_url("hz_1"), status=500, text="boom")
    aioclient_mock.get(schedules_url("hz_2"), json=changed)
    aioclient_mock.get(climate_url("hz_2"), json=load_fixture("climate_hz_1.json"))
    aioclient_mock.get(
        temperature_url("hz_2"), json=load_fixture("temperature_hz_1.json")
    )
    aioclient_mock.get(schedules_url("hz_3"), json=load_fixture("schedules_hz_3.json"))

    await _next_update(hass, freezer)

    assert hass.states.get("select.hz_1_heating_schedule").state == "Workday"
    assert hass.states.get("select.hz_2_heating_schedule").state == "Vacation"


async def test_failing_climate_service_keeps_last_data(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(schedules_url("hz_1"), json=load_fixture("schedules_hz_1.json"))
    aioclient_mock.get(climate_url("hz_1"), status=503, text="busy")
    aioclient_mock.get(schedules_url("hz_2"), json=load_fixture("schedules_hz_1.json"))
    aioclient_mock.get(climate_url("hz_2"), status=404, text="")
    aioclient_mock.get(schedules_url("hz_3"), json=load_fixture("schedules_hz_3.json"))

    await _next_update(hass, freezer)

    assert hass.states.get("sensor.hz_1_heating_next_change").state == (
        "2026-12-08T06:30:00+00:00"
    )


async def test_rooms_are_read_once_per_refresh_interval(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    await _next_update(hass, freezer)
    assert requests_to(aioclient_mock, f"{BASE}/rooms") == 1

    freezer.tick(ROOMS_REFRESH_INTERVAL)
    await _next_update(hass, freezer)
    assert requests_to(aioclient_mock, f"{BASE}/rooms") == 2


async def test_room_that_gets_schedules_later_gets_entities(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    assert hass.states.get("select.hz_3_heating_schedule") is None
    aioclient_mock.clear_requests()
    aioclient_mock.get(schedules_url("hz_1"), json=load_fixture("schedules_hz_1.json"))
    aioclient_mock.get(climate_url("hz_1"), json=load_fixture("climate_hz_1.json"))
    aioclient_mock.get(
        temperature_url("hz_1"), json=load_fixture("temperature_hz_1.json")
    )
    aioclient_mock.get(schedules_url("hz_2"), json=load_fixture("schedules_hz_1.json"))
    aioclient_mock.get(climate_url("hz_2"), json=load_fixture("climate_hz_1.json"))
    aioclient_mock.get(
        temperature_url("hz_2"), json=load_fixture("temperature_hz_1.json")
    )
    aioclient_mock.get(schedules_url("hz_3"), json=load_fixture("schedules_hz_1.json"))
    aioclient_mock.get(climate_url("hz_3"), json=load_fixture("climate_hz_1.json"))
    aioclient_mock.get(
        temperature_url("hz_3"), json=load_fixture("temperature_hz_1.json")
    )

    await _next_update(hass, freezer)

    assert hass.states.get("select.hz_3_heating_schedule").state == "Workday"
