"""Polling: unreachable controller, failing rooms, room cache, new rooms."""

from __future__ import annotations

import copy

import aiohttp
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.bosch_shc_schedule.api import BoschShcResponseError
from custom_components.bosch_shc_schedule.changes import replace_days
from custom_components.bosch_shc_schedule.const import (
    ROOM_READ_FAILURES_BEFORE_UNAVAILABLE,
    ROOMS_REFRESH_INTERVAL,
)
from custom_components.bosch_shc_schedule.models import SwitchPoint

from .conftest import (
    BASE,
    VACATION_ID,
    climate_url,
    fake_controller,
    load_fixture,
    next_update,
    requests_to,
    schedules_url,
    temperature_url,
)

FIVE_MINUTE_ID = "7a1c2d3e-4f50-4a6b-8c7d-9e0f1a2b3c4d"
UNNAMED_ID = "abcd0001-0000-4000-8000-00000000beef"
SUNDAY_POINTS = [SwitchPoint(0, 19.0), SwitchPoint(425, 21.5)]


async def test_unreachable_controller_makes_entities_unavailable(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(schedules_url("hz_1"), exc=aiohttp.ClientConnectionError())

    await next_update(hass, freezer)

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

    await next_update(hass, freezer)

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

    await next_update(hass, freezer)

    assert hass.states.get("sensor.hz_1_heating_next_change").state == (
        "2026-12-08T06:30:00+00:00"
    )


async def test_rooms_are_read_once_per_refresh_interval(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    await next_update(hass, freezer)
    assert requests_to(aioclient_mock, f"{BASE}/rooms") == 1

    await next_update(hass, freezer, ROOMS_REFRESH_INTERVAL)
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

    await next_update(hass, freezer)

    assert hass.states.get("select.hz_3_heating_schedule").state == "Workday"


async def test_plan_on_the_five_minute_raster_can_be_changed(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """All seven days are checked on a write, also those nobody touched."""
    room = fake_controller(aioclient_mock)["hz_1"]
    room.state = load_fixture("schedules_five_minute_raster.json")
    monday_to_saturday = copy.deepcopy(room.schedule(FIVE_MINUTE_ID)["profiles"][:6])

    await loaded_entry.runtime_data.async_update_schedule(
        "hz_1", FIVE_MINUTE_ID, replace_days(["SUNDAY"], [SwitchPoint(0, 19.0)])
    )

    [sent] = room.puts
    assert sent["profiles"][:6] == monday_to_saturday
    assert sent["profiles"][6]["switchPoints"] == [
        {
            "startTimeMinutes": 0,
            "value": {"@type": "temperatureSwitchPointValue", "temperature": 19.0},
        }
    ]


# --- a room that cannot be read for a while ---------------------------------


async def _failed_polls(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, count: int
) -> None:
    for _ in range(count):
        await next_update(hass, freezer)


def _logged(caplog: pytest.LogCaptureFixture, text: str) -> int:
    return sum(1 for record in caplog.records if text in record.getMessage())


async def test_room_failing_fewer_times_than_the_limit_keeps_its_last_data(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    rooms = fake_controller(aioclient_mock)
    rooms["hz_1"].read_failure = 500

    await _failed_polls(hass, freezer, ROOM_READ_FAILURES_BEFORE_UNAVAILABLE - 1)

    assert hass.states.get("select.hz_1_heating_schedule").state == "Workday"


async def test_room_failing_again_and_again_becomes_unavailable_and_comes_back(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """E.g. a firmware update changed the answer: the old state is not shown forever."""
    rooms = fake_controller(aioclient_mock)
    rooms["hz_1"].read_failure = 500

    await _failed_polls(hass, freezer, ROOM_READ_FAILURES_BEFORE_UNAVAILABLE + 2)

    assert hass.states.get("select.hz_1_heating_schedule").state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.hz_1_heating_next_change").state == (
        STATE_UNAVAILABLE
    )
    assert hass.states.get("select.hz_2_heating_schedule").state == "Workday"
    assert _logged(caplog, "keeping its last known data") == 1
    assert _logged(caplog, "entities are unavailable") == 1

    rooms["hz_1"].read_failure = None
    await next_update(hass, freezer)
    await next_update(hass, freezer)

    assert hass.states.get("select.hz_1_heating_schedule").state == "Workday"
    assert _logged(caplog, "Room hz_1 can be read again") == 1


async def test_failures_only_count_in_a_row(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    rooms = fake_controller(aioclient_mock)
    almost = ROOM_READ_FAILURES_BEFORE_UNAVAILABLE - 1
    rooms["hz_1"].read_failure = 500
    await _failed_polls(hass, freezer, almost)
    rooms["hz_1"].read_failure = None
    await next_update(hass, freezer)
    rooms["hz_1"].read_failure = 500

    await _failed_polls(hass, freezer, almost)

    assert hass.states.get("select.hz_1_heating_schedule").state == "Workday"


# --- a poll running while a room is written ----------------------------------


async def test_poll_does_not_overwrite_a_room_written_meanwhile(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """The poll read hz_1 before the write and finishes after it."""
    rooms = fake_controller(aioclient_mock)
    coordinator = loaded_entry.runtime_data
    reached, release = rooms["hz_2"].hold_reads()
    poll = hass.async_create_task(coordinator.async_refresh())
    await reached.wait()

    await coordinator.async_activate_schedule("hz_1", VACATION_ID)
    release.set()
    await poll

    assert coordinator.data["hz_1"].schedules.active_schedule_id == VACATION_ID
    assert hass.states.get("select.hz_1_heating_schedule").state == "Vacation"


async def test_poll_does_not_bring_back_a_room_that_lost_its_schedules_meanwhile(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    rooms = fake_controller(aioclient_mock)
    coordinator = loaded_entry.runtime_data
    reached, release = rooms["hz_2"].hold_reads()
    poll = hass.async_create_task(coordinator.async_refresh())
    await reached.wait()

    rooms["hz_1"].state = load_fixture("schedules_hz_3.json")
    await coordinator.async_refresh_room("hz_1")
    release.set()
    await poll

    assert "hz_1" not in coordinator.data


async def test_poll_takes_rooms_not_written_meanwhile_as_read(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    rooms = fake_controller(aioclient_mock)
    rooms["hz_2"].state["activeScheduleId"] = VACATION_ID
    coordinator = loaded_entry.runtime_data
    reached, release = rooms["hz_2"].hold_reads()
    poll = hass.async_create_task(coordinator.async_refresh())
    await reached.wait()

    await coordinator.async_activate_schedule("hz_1", VACATION_ID)
    release.set()
    await poll

    assert coordinator.data["hz_2"].schedules.active_schedule_id == VACATION_ID
    assert list(coordinator.data) == ["hz_1", "hz_2"]


# --- written, but reading back fails ----------------------------------------

READ_FAILURES = pytest.mark.parametrize(
    "read_failure",
    [500, aiohttp.ClientConnectionError("gone")],
    ids=["http-500", "connection-lost"],
)


@READ_FAILURES
@pytest.mark.parametrize(
    "put_answers_with_room", [True, False], ids=["answer-with-room", "empty-answer"]
)
async def test_update_is_no_failure_when_reading_back_fails(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    caplog: pytest.LogCaptureFixture,
    read_failure: int | Exception,
    put_answers_with_room: bool,
) -> None:
    room = fake_controller(aioclient_mock)["hz_1"]
    room.put_answers_with_room = put_answers_with_room
    room.read_failure_after_write = read_failure
    coordinator = loaded_entry.runtime_data
    before = coordinator.data["hz_1"]

    room_data = await coordinator.async_update_schedule(
        "hz_1", UNNAMED_ID, replace_days(["SUNDAY"], SUNDAY_POINTS)
    )

    assert len(room.puts) == 1
    assert room_data is not None
    written = room_data.schedules.get(UNNAMED_ID)
    assert written.profiles["SUNDAY"] == tuple(SUNDAY_POINTS)
    monday_before = before.schedules.get(UNNAMED_ID).profiles["MONDAY"]
    assert written.profiles["MONDAY"] == monday_before
    assert [s.id for s in room_data.schedules.schedules] == [
        s.id for s in before.schedules.schedules
    ]
    assert coordinator.data["hz_1"] == room_data
    # what the write does not tell stays as last known
    assert room_data.climate == before.climate
    assert room_data.temperature == before.temperature
    assert "reading it back failed" in caplog.text


@READ_FAILURES
async def test_activate_is_no_failure_when_reading_back_fails(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    read_failure: int | Exception,
) -> None:
    room = fake_controller(aioclient_mock)["hz_1"]
    room.read_failure_after_write = read_failure
    coordinator = loaded_entry.runtime_data

    room_data = await coordinator.async_activate_schedule("hz_1", VACATION_ID)

    assert room.state["activeScheduleId"] == VACATION_ID
    assert room_data is not None
    assert room_data.schedules.active_schedule_id == VACATION_ID
    assert coordinator.data["hz_1"] == room_data


async def test_select_shows_the_activated_plan_when_reading_back_fails(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """An automation switching the plan must not fail after the plan is switched."""
    room = fake_controller(aioclient_mock)["hz_1"]
    room.read_failure_after_write = 500

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.hz_1_heating_schedule", "option": "Vacation"},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get("select.hz_1_heating_schedule").state == "Vacation"


@READ_FAILURES
async def test_restore_is_no_failure_when_reading_back_fails(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    read_failure: int | Exception,
) -> None:
    room = fake_controller(aioclient_mock)["hz_1"]
    coordinator = loaded_entry.runtime_data
    original = coordinator.data["hz_1"].schedules
    for schedule_id in (UNNAMED_ID, VACATION_ID):
        await coordinator.async_update_schedule(
            "hz_1", schedule_id, replace_days(["SUNDAY"], SUNDAY_POINTS)
        )
    backups = coordinator.backups
    oldest = (await hass.async_add_executor_job(backups.file_names, "hz_1"))[0]
    backup = await hass.async_add_executor_job(backups.load, "hz_1", oldest)
    room.puts.clear()
    room.read_failure_after_write = read_failure

    room_data = await coordinator.async_restore_backup(backup)

    assert len(room.puts) == 2
    assert room_data is not None
    for schedule_id in (UNNAMED_ID, VACATION_ID):
        assert room_data.schedules.get(schedule_id).profiles == (
            original.get(schedule_id).profiles
        )
    assert coordinator.data["hz_1"] == room_data


async def test_refresh_is_caught_up_after_a_failed_read_back(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """All rooms are polled again at once; a room still failing keeps the write."""
    rooms = fake_controller(aioclient_mock)
    rooms["hz_1"].read_failure_after_write = 500
    rooms["hz_2"].state["activeScheduleId"] = VACATION_ID
    coordinator = loaded_entry.runtime_data

    await coordinator.async_activate_schedule("hz_1", VACATION_ID)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert coordinator.data["hz_2"].schedules.active_schedule_id == VACATION_ID
    assert coordinator.data["hz_1"].schedules.active_schedule_id == VACATION_ID
    assert coordinator.last_update_success


async def test_failing_write_stays_a_failure(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    room = fake_controller(aioclient_mock)["hz_1"]
    room.put_status = 500
    coordinator = loaded_entry.runtime_data
    before = coordinator.data["hz_1"]

    with pytest.raises(BoschShcResponseError, match="HTTP 500"):
        await coordinator.async_update_schedule(
            "hz_1", UNNAMED_ID, replace_days(["SUNDAY"], SUNDAY_POINTS)
        )

    assert coordinator.data["hz_1"] == before
