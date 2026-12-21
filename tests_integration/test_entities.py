"""Select and sensor entities: naming, values, activating a plan."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.select import (
    ATTR_OPTION,
    ATTR_OPTIONS,
    SERVICE_SELECT_OPTION,
)
from homeassistant.components.select import DOMAIN as SELECT_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_FRIENDLY_NAME,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.bosch_shc_schedule.const import DOMAIN

from .conftest import (
    CONTROLLER_ID,
    VACATION_ID,
    activate_url,
    climate_url,
    load_fixture,
    mock_controller,
    next_update,
    requests_to,
    schedules_url,
    temperature_url,
)

SELECT_HZ_1 = "select.hz_1_heating_schedule"
SENSOR_HZ_1 = "sensor.hz_1_heating_next_change"


async def test_entities_only_for_rooms_with_schedules(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    entity_ids = sorted(
        entry.entity_id
        for entry in er.async_entries_for_config_entry(
            er.async_get(hass), loaded_entry.entry_id
        )
    )

    assert entity_ids == [
        "select.hz_1_heating_schedule",
        "select.hz_2_heating_schedule",
        "sensor.hz_1_heating_next_change",
        "sensor.hz_2_heating_next_change",
    ]


async def test_device_per_room_named_by_the_controller(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, f"{CONTROLLER_ID}_hz_1"), loaded_entry.entry_id
    )

    assert device is not None
    assert device.name == "Living Room"
    assert (
        hass.states.get(SELECT_HZ_1).attributes[ATTR_FRIENDLY_NAME]
        == "Living Room Heating schedule"
    )


async def test_select_shows_active_plan_and_all_labels(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    state = hass.states.get(SELECT_HZ_1)

    assert state.state == "Workday"
    assert state.attributes[ATTR_OPTIONS] == [
        "Vacation",
        "Workday",
        "Plan abcd",
        "System",
    ]


async def test_sensor_shows_next_change(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    state = hass.states.get(SENSOR_HZ_1)

    assert state.state == "2026-12-08T06:30:00+00:00"
    assert state.attributes["next_temperature"] == 18.0
    assert state.attributes["active_schedule"] == "Workday"


async def test_sensor_unknown_for_room_without_climate_service(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    state = hass.states.get("sensor.hz_2_heating_next_change")

    assert state.state == STATE_UNKNOWN
    assert state.attributes["next_temperature"] is None
    assert state.attributes["active_schedule"] == "Workday"


async def test_room_that_loses_its_schedules_is_unavailable_until_it_has_some_again(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """E.g. the room's last thermostat was moved to another room in the Bosch app."""
    aioclient_mock.clear_requests()
    mock_controller(aioclient_mock, schedules={"hz_1": "schedules_hz_3.json"})

    await next_update(hass, freezer)

    assert hass.states.get(SELECT_HZ_1).state == STATE_UNAVAILABLE
    assert hass.states.get(SENSOR_HZ_1).state == STATE_UNAVAILABLE
    assert "Unexpected error" not in caplog.text
    assert "Traceback" not in caplog.text

    aioclient_mock.clear_requests()
    mock_controller(aioclient_mock)
    await next_update(hass, freezer)

    assert hass.states.get(SELECT_HZ_1).state == "Workday"
    assert hass.states.get(SENSOR_HZ_1).state == "2026-12-08T06:30:00+00:00"


async def test_select_option_activates_and_rereads_the_room(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    after = load_fixture("schedules_hz_1.json")
    after["activeScheduleId"] = VACATION_ID
    aioclient_mock.clear_requests()
    aioclient_mock.put(activate_url("hz_1", VACATION_ID), status=202)
    aioclient_mock.get(schedules_url("hz_1"), json=after)
    aioclient_mock.get(climate_url("hz_1"), json=load_fixture("climate_hz_1.json"))
    aioclient_mock.get(
        temperature_url("hz_1"), json=load_fixture("temperature_hz_1.json")
    )

    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: SELECT_HZ_1, ATTR_OPTION: "Vacation"},
        blocking=True,
    )

    assert requests_to(aioclient_mock, activate_url("hz_1", VACATION_ID)) == 1
    assert hass.states.get(SELECT_HZ_1).state == "Vacation"


async def test_select_option_failure_raises_and_keeps_state(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    aioclient_mock.clear_requests()
    # The room is re-read for the backup taken before every write.
    aioclient_mock.get(schedules_url("hz_1"), json=load_fixture("schedules_hz_1.json"))
    aioclient_mock.put(activate_url("hz_1", VACATION_ID), status=500)

    with pytest.raises(HomeAssistantError, match="Vacation"):
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {ATTR_ENTITY_ID: SELECT_HZ_1, ATTR_OPTION: "Vacation"},
            blocking=True,
        )

    assert hass.states.get(SELECT_HZ_1).state == "Workday"


async def test_unknown_option_writes_nothing(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    aioclient_mock.clear_requests()
    mock_controller(aioclient_mock)

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {ATTR_ENTITY_ID: SELECT_HZ_1, ATTR_OPTION: "No such plan"},
            blocking=True,
        )

    assert not [call for call in aioclient_mock.mock_calls if call[0] == "PUT"]
