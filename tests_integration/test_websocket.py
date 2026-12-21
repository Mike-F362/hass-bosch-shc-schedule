"""Websocket API: the contract with the card, admin checks, refusals, backups."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.bosch_shc_schedule.models import DAYS

from .conftest import (
    VACATION_ID,
    WORKDAY_ID,
    FakeRoom,
    activate_url,
    backup_folder,
    fake_controller,
    load_fixture,
    mock_controller,
    next_update,
    schedules_url,
)

SYSTEM_ID = "11111111-2222-4333-8444-555555555555"
UNNAMED_ID = "abcd0001-0000-4000-8000-00000000beef"


@pytest.fixture
async def rooms(
    loaded_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> dict[str, FakeRoom]:
    return fake_controller(aioclient_mock)


@pytest.fixture
async def ws(hass: HomeAssistant, hass_ws_client: WebSocketGenerator) -> Any:
    return await hass_ws_client(hass)


@pytest.fixture
async def ws_user(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> Any:
    """A connection of a user who is no administrator."""
    return await hass_ws_client(hass, hass_read_only_access_token)


async def _call(ws: Any, command: str, **data: Any) -> dict[str, Any]:
    await ws.send_json_auto_id({"type": f"bosch_shc_schedule/{command}", **data})
    return await ws.receive_json()


def _profiles(room: dict[str, Any], schedule_id: str) -> dict[str, Any]:
    schedule = next(s for s in room["schedules"] if s["id"] == schedule_id)
    return copy.deepcopy(schedule["profiles"])


def _backups(config_dir: Path) -> list[Path]:
    folder = backup_folder(config_dir)
    return sorted(folder.iterdir()) if folder.is_dir() else []


async def _room(ws: Any, room_id: str = "hz_1") -> dict[str, Any]:
    response = await _call(ws, "rooms")
    return next(room for room in response["result"] if room["room_id"] == room_id)


async def test_rooms_in_the_shape_the_card_expects(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, ws_user: Any
) -> None:
    response = await _call(ws_user, "rooms")

    assert response["success"]
    rooms = {room["room_id"]: room for room in response["result"]}
    assert sorted(rooms) == ["hz_1", "hz_2"]
    room = rooms["hz_1"]
    assert set(room) == {
        "room_id",
        "name",
        "active_schedule_id",
        "has_free_slots",
        "next_change",
        "setpoint_temperature",
        "current_temperature",
        "climate_entity_id",
        "schedules",
    }
    assert room["name"] == "Living Room"
    assert room["active_schedule_id"] == WORKDAY_ID
    assert set(room["next_change"]) == {"time", "temperature"}
    assert rooms["hz_2"]["next_change"] is None
    assert room["setpoint_temperature"] == 21.5
    assert room["current_temperature"] == 20.7
    # hz_2 has no climate services (HTTP 404): temperatures unknown
    assert rooms["hz_2"]["setpoint_temperature"] is None
    assert rooms["hz_2"]["current_temperature"] is None
    # no bosch_shc device registered in this test: no thermostat to link
    assert room["climate_entity_id"] is None
    schedule = next(s for s in room["schedules"] if s["id"] == UNNAMED_ID)
    assert {"id", "name", "type", "profiles"} <= set(schedule)
    assert list(schedule["profiles"]) == list(DAYS)
    assert set(schedule["profiles"]["MONDAY"][0]) == {"time", "temperature"}


async def test_rooms_link_the_bosch_shc_thermostat(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, ws_user: Any
) -> None:
    bosch_entry = MockConfigEntry(domain="bosch_shc")
    bosch_entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    entities = er.async_get(hass)
    room_device = devices.async_get_or_create(
        config_entry_id=bosch_entry.entry_id,
        identifiers={("bosch_shc", "roomClimateControl_hz_1")},
    )
    entities.async_get_or_create(
        "sensor",
        "bosch_shc",
        "hz_1_humidity",
        config_entry=bosch_entry,
        device_id=room_device.id,
    )
    climate = entities.async_get_or_create(
        "climate",
        "bosch_shc",
        "hz_1_climate",
        suggested_object_id="first_floor",
        config_entry=bosch_entry,
        device_id=room_device.id,
    )
    other_device = devices.async_get_or_create(
        config_entry_id=bosch_entry.entry_id,
        identifiers={("bosch_shc", "roomClimateControl_hz_2")},
    )
    entities.async_get_or_create(
        "climate",
        "bosch_shc",
        "hz_2_climate",
        config_entry=bosch_entry,
        device_id=other_device.id,
        disabled_by=er.RegistryEntryDisabler.USER,
    )

    response = await _call(ws_user, "rooms")

    rooms = {room["room_id"]: room for room in response["result"]}
    assert rooms["hz_1"]["climate_entity_id"] == climate.entity_id
    # a disabled climate entity is not offered
    assert rooms["hz_2"]["climate_entity_id"] is None


async def test_rooms_survive_a_switch_point_outside_of_the_day(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    ws_user: Any,
) -> None:
    """One room the controller answers with a broken minute fails alone."""
    broken = load_fixture("schedules_hz_1.json")
    broken["scheduleData"][0]["profiles"][0]["switchPoints"][1]["startTimeMinutes"] = (
        1440
    )
    aioclient_mock.clear_requests()
    aioclient_mock.get(schedules_url("hz_2"), json=broken)
    mock_controller(aioclient_mock)
    await next_update(hass, freezer)

    response = await _call(ws_user, "rooms")

    assert response["success"], response
    assert sorted(room["room_id"] for room in response["result"]) == ["hz_1", "hz_2"]


async def test_rooms_while_not_loaded(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, ws: Any
) -> None:
    await hass.config_entries.async_unload(loaded_entry.entry_id)

    response = await _call(ws, "rooms")

    assert response["error"]["code"] == "not_loaded"


async def test_update_writes_backs_up_and_returns_the_room(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws: Any,
    config_dir: Path,
) -> None:
    original = copy.deepcopy(rooms["hz_1"].schedule(UNNAMED_ID))
    profiles = _profiles(await _room(ws), UNNAMED_ID)
    profiles["MONDAY"][0]["temperature"] = 18.5

    response = await _call(
        ws, "update", room_id="hz_1", schedule_id=UNNAMED_ID, profiles=profiles
    )

    assert response["success"], response
    assert _profiles(response["result"], UNNAMED_ID) == profiles
    sent = rooms["hz_1"].puts
    assert len(sent) == 1
    assert {k: v for k, v in sent[0].items() if k != "profiles"} == {
        k: v for k, v in original.items() if k != "profiles"
    }
    assert sent[0]["profiles"][0]["switchPoints"][0]["value"]["temperature"] == 18.5
    [backup] = _backups(config_dir)
    content = json.loads(backup.read_text(encoding="utf-8"))
    assert backup.name.startswith("hz_1_")
    assert content["reason"] == "update"
    assert content["schedule_id"] == UNNAMED_ID
    assert original in content["controller"]["scheduleData"]
    assert content["controller"]["activeScheduleId"] == WORKDAY_ID


async def test_update_refreshes_the_entities(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], ws: Any
) -> None:
    rooms["hz_1"].state["activeScheduleId"] = VACATION_ID
    profiles = _profiles(await _room(ws), UNNAMED_ID)
    profiles["SUNDAY"][0]["temperature"] = 19.0

    await _call(ws, "update", room_id="hz_1", schedule_id=UNNAMED_ID, profiles=profiles)

    assert hass.states.get("select.hz_1_heating_schedule").state == "Vacation"


async def test_update_with_matching_expected_profiles(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], ws: Any
) -> None:
    loaded = _profiles(await _room(ws), UNNAMED_ID)
    profiles = copy.deepcopy(loaded)
    profiles["MONDAY"][0]["temperature"] = 18.5

    response = await _call(
        ws,
        "update",
        room_id="hz_1",
        schedule_id=UNNAMED_ID,
        profiles=profiles,
        expected_profiles=loaded,
    )

    assert response["success"], response
    assert len(rooms["hz_1"].puts) == 1


async def test_update_refuses_if_changed_meanwhile(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws: Any,
    config_dir: Path,
) -> None:
    loaded = _profiles(await _room(ws), UNNAMED_ID)
    changed_in_app = rooms["hz_1"].schedule(UNNAMED_ID)["profiles"][1]
    changed_in_app["switchPoints"][0]["value"]["temperature"] = 16.0
    profiles = copy.deepcopy(loaded)
    profiles["MONDAY"][0]["temperature"] = 18.5

    response = await _call(
        ws,
        "update",
        room_id="hz_1",
        schedule_id=UNNAMED_ID,
        profiles=profiles,
        expected_profiles=loaded,
    )

    assert response["error"]["code"] == "schedule_changed"
    assert "changed in the meantime" in response["error"]["message"]
    assert rooms["hz_1"].puts == []
    assert _backups(config_dir) == []


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"temperature": 30.5}, "invalid_schedule"),
        ({"temperature": 20.25}, "invalid_schedule"),
        ({"time": "00:10"}, "invalid_schedule"),
        ({"temperature": "warm"}, "invalid_schedule"),
    ],
    ids=["too-warm", "off-step", "first-not-midnight", "not-a-number"],
)
async def test_update_refuses_invalid_profiles(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws: Any,
    config_dir: Path,
    change: dict[str, Any],
    code: str,
) -> None:
    profiles = _profiles(await _room(ws), UNNAMED_ID)
    profiles["MONDAY"][0].update(change)

    response = await _call(
        ws, "update", room_id="hz_1", schedule_id=UNNAMED_ID, profiles=profiles
    )

    assert response["error"]["code"] == code
    assert response["error"]["message"].startswith("The heating schedule is not valid")
    assert rooms["hz_1"].puts == []
    assert _backups(config_dir) == []


async def test_update_refuses_a_point_off_the_raster(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], ws: Any, config_dir: Path
) -> None:
    profiles = _profiles(await _room(ws), UNNAMED_ID)
    profiles["MONDAY"] = [
        {"time": "00:00", "temperature": 17.0},
        {"time": "06:07", "temperature": 21.0},
    ]

    response = await _call(
        ws, "update", room_id="hz_1", schedule_id=UNNAMED_ID, profiles=profiles
    )

    assert response["error"]["code"] == "invalid_schedule"
    assert "5-minute raster" in response["error"]["message"]
    assert rooms["hz_1"].puts == []
    assert _backups(config_dir) == []


async def test_update_refuses_a_missing_day(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], ws: Any
) -> None:
    profiles = _profiles(await _room(ws), UNNAMED_ID)
    del profiles["SUNDAY"]

    response = await _call(
        ws, "update", room_id="hz_1", schedule_id=UNNAMED_ID, profiles=profiles
    )

    assert response["error"]["code"] == "invalid_schedule"
    assert "SUNDAY" in response["error"]["message"]


async def test_update_refuses_system_schedules(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws: Any,
    config_dir: Path,
) -> None:
    profiles = _profiles(await _room(ws), SYSTEM_ID)
    profiles["MONDAY"][0]["temperature"] = 18.5

    response = await _call(
        ws, "update", room_id="hz_1", schedule_id=SYSTEM_ID, profiles=profiles
    )

    assert response["error"]["code"] == "schedule_read_only"
    assert rooms["hz_1"].puts == []
    assert _backups(config_dir) == []


@pytest.mark.parametrize(
    ("room_id", "schedule_id", "code"),
    [
        ("hz_3", UNNAMED_ID, "room_not_found"),
        ("hz_99", UNNAMED_ID, "room_not_found"),
        ("hz_1", "00000000-0000-4000-8000-000000000000", "schedule_not_found"),
        ("hz_1", "../activate", "schedule_not_found"),
    ],
    ids=["room-without-plans", "unknown-room", "unknown-plan", "malformed-plan"],
)
async def test_update_unknown_room_or_schedule(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws: Any,
    room_id: str,
    schedule_id: str,
    code: str,
) -> None:
    profiles = _profiles(await _room(ws), UNNAMED_ID)

    response = await _call(
        ws, "update", room_id=room_id, schedule_id=schedule_id, profiles=profiles
    )

    assert response["error"]["code"] == code
    assert rooms["hz_1"].puts == []


async def test_update_unchanged_profiles_writes_nothing(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws: Any,
    config_dir: Path,
) -> None:
    profiles = _profiles(await _room(ws), UNNAMED_ID)

    response = await _call(
        ws, "update", room_id="hz_1", schedule_id=UNNAMED_ID, profiles=profiles
    )

    assert response["success"]
    assert rooms["hz_1"].puts == []
    assert _backups(config_dir) == []


async def test_update_needs_an_admin(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws_user: Any,
    config_dir: Path,
) -> None:
    profiles = _profiles(await _room(ws_user), UNNAMED_ID)
    profiles["MONDAY"][0]["temperature"] = 18.5

    response = await _call(
        ws_user, "update", room_id="hz_1", schedule_id=UNNAMED_ID, profiles=profiles
    )

    assert response["error"]["code"] == "unauthorized"
    assert rooms["hz_1"].puts == []
    assert _backups(config_dir) == []


async def test_update_without_profiles_is_invalid_format(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], ws: Any
) -> None:
    response = await _call(ws, "update", room_id="hz_1", schedule_id=UNNAMED_ID)

    assert response["error"]["code"] == "invalid_format"


async def test_update_backup_failure_writes_nothing(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws: Any,
    loaded_entry: MockConfigEntry,
    config_dir: Path,
) -> None:
    blocker = config_dir / "not_a_folder"
    blocker.write_text("", encoding="utf-8")
    loaded_entry.runtime_data.backups.directory = blocker / "backups"
    profiles = _profiles(await _room(ws), UNNAMED_ID)
    profiles["MONDAY"][0]["temperature"] = 18.5

    response = await _call(
        ws, "update", room_id="hz_1", schedule_id=UNNAMED_ID, profiles=profiles
    )

    assert response["error"]["code"] == "backup_failed"
    assert response["error"]["message"].startswith("Nothing was written")
    assert rooms["hz_1"].puts == []


async def test_update_controller_error_after_backup(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws: Any,
    config_dir: Path,
) -> None:
    rooms["hz_1"].put_status = 500
    profiles = _profiles(await _room(ws), UNNAMED_ID)
    profiles["MONDAY"][0]["temperature"] = 18.5

    response = await _call(
        ws, "update", room_id="hz_1", schedule_id=UNNAMED_ID, profiles=profiles
    )

    assert response["error"]["code"] == "write_failed"
    assert "HTTP 500" in response["error"]["message"]
    assert len(_backups(config_dir)) == 1


async def test_activate_returns_the_room_without_a_backup(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws: Any,
    aioclient_mock: AiohttpClientMocker,
    config_dir: Path,
) -> None:
    """A restore never changes the active schedule, so nothing is backed up."""
    response = await _call(ws, "activate", room_id="hz_1", schedule_id=VACATION_ID)

    assert response["success"], response
    assert response["result"]["active_schedule_id"] == VACATION_ID
    assert [str(call[1]) for call in aioclient_mock.mock_calls if call[0] == "PUT"] == [
        activate_url("hz_1", VACATION_ID)
    ]
    assert _backups(config_dir) == []


async def test_activate_of_a_system_schedule_is_allowed(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], ws: Any
) -> None:
    response = await _call(ws, "activate", room_id="hz_1", schedule_id=SYSTEM_ID)

    assert response["result"]["active_schedule_id"] == SYSTEM_ID


async def test_activate_unknown_schedule_writes_nothing(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws: Any,
    aioclient_mock: AiohttpClientMocker,
    config_dir: Path,
) -> None:
    response = await _call(
        ws,
        "activate",
        room_id="hz_1",
        schedule_id="00000000-0000-4000-8000-000000000000",
    )

    assert response["error"]["code"] == "schedule_not_found"
    assert not [call for call in aioclient_mock.mock_calls if call[0] == "PUT"]
    assert _backups(config_dir) == []


async def test_activate_needs_an_admin(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws_user: Any,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    response = await _call(ws_user, "activate", room_id="hz_1", schedule_id=VACATION_ID)

    assert response["error"]["code"] == "unauthorized"
    assert not [call for call in aioclient_mock.mock_calls if call[0] == "PUT"]


async def test_backups_keep_the_newest_fifty_per_room(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    ws: Any,
    config_dir: Path,
) -> None:
    folder = backup_folder(config_dir)
    folder.mkdir(parents=True)
    old = [folder / f"hz_1_202501{day:02d}T000000000000Z.json" for day in range(1, 31)]
    old += [folder / f"hz_1_202502{day:02d}T000000000000Z.json" for day in range(1, 21)]
    for path in old:
        path.write_text("{}", encoding="utf-8")
    (folder / "hz_2_20250101T000000000000Z.json").write_text("{}", encoding="utf-8")
    profiles = _profiles(await _room(ws), UNNAMED_ID)
    profiles["MONDAY"][0]["temperature"] = 18.5

    await _call(ws, "update", room_id="hz_1", schedule_id=UNNAMED_ID, profiles=profiles)

    names = [path.name for path in _backups(config_dir)]
    assert len([name for name in names if name.startswith("hz_1_")]) == 50
    assert old[0].name not in names
    assert old[1].name in names
    assert "hz_2_20250101T000000000000Z.json" in names
