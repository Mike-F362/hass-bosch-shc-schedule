"""Actions set_switch_points and restore_backup."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, MockUser
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.bosch_shc_schedule.const import DOMAIN
from custom_components.bosch_shc_schedule.models import DAYS

from .conftest import FakeRoom, fake_controller

UNNAMED_ID = "abcd0001-0000-4000-8000-00000000beef"
UNNAMED_LABEL = "Plan abcd"
SELECT_HZ_1 = "select.hz_1_heating_schedule"
SENSOR_HZ_2 = "sensor.hz_2_heating_next_change"

NEW_POINTS = [
    {"time": "06:30:00", "temperature": 21},
    {"time": "00:00", "temperature": 17.5},
]


@pytest.fixture
async def rooms(
    loaded_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> dict[str, FakeRoom]:
    return fake_controller(aioclient_mock)


def _backups(config_dir: Path) -> list[str]:
    folder = config_dir / "bosch_shc_schedule" / "backups"
    return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []


def _switch_points(room: FakeRoom, day: str) -> list[tuple[int, float]]:
    profile = next(p for p in room.schedule(UNNAMED_ID)["profiles"] if p["day"] == day)
    return [
        (point["startTimeMinutes"], point["value"]["temperature"])
        for point in profile["switchPoints"]
    ]


async def _set_switch_points(hass: HomeAssistant, **data: Any) -> None:
    await hass.services.async_call(
        DOMAIN,
        "set_switch_points",
        {
            "schedule": UNNAMED_LABEL,
            "days": ["monday", "wednesday"],
            "switch_points": NEW_POINTS,
            **data,
        },
        blocking=True,
    )


async def _restore(hass: HomeAssistant, **data: Any) -> None:
    await hass.services.async_call(DOMAIN, "restore_backup", data, blocking=True)


async def test_set_switch_points_by_entity(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], config_dir: Path
) -> None:
    room = rooms["hz_1"]
    before = {day: _switch_points(room, day) for day in DAYS}

    await _set_switch_points(hass, **{ATTR_ENTITY_ID: SELECT_HZ_1})

    assert _switch_points(room, "MONDAY") == [(0, 17.5), (390, 21.0)]
    assert _switch_points(room, "WEDNESDAY") == [(0, 17.5), (390, 21.0)]
    for day in set(DAYS) - {"MONDAY", "WEDNESDAY"}:
        assert _switch_points(room, day) == before[day]
    assert rooms["hz_2"].puts == []
    assert len(_backups(config_dir)) == 1


async def test_set_switch_points_by_room_id_and_sensor(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], config_dir: Path
) -> None:
    await _set_switch_points(hass, room_id="hz_1", **{ATTR_ENTITY_ID: SENSOR_HZ_2})

    assert len(rooms["hz_1"].puts) == len(rooms["hz_2"].puts) == 1
    assert [name[:5] for name in _backups(config_dir)] == ["hz_1_", "hz_2_"]


async def test_set_switch_points_keeps_days_changed_in_the_app(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    """Days not named are taken from the controller now, not from the cache."""
    room = rooms["hz_1"]
    friday = next(
        p for p in room.schedule(UNNAMED_ID)["profiles"] if p["day"] == "FRIDAY"
    )
    friday["switchPoints"][0]["value"]["temperature"] = 16.0

    await _set_switch_points(hass, room_id="hz_1")

    assert _switch_points(room, "FRIDAY")[0] == (0, 16.0)


async def test_set_switch_points_refreshes_the_room(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], loaded_entry: MockConfigEntry
) -> None:
    await _set_switch_points(hass, room_id="hz_1")

    schedule = loaded_entry.runtime_data.data["hz_1"].schedules.get(UNNAMED_ID)
    assert schedule.profiles["MONDAY"][1].minutes == 390


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"schedule": "No such plan"}, "schedule_not_found"),
        ({"schedule": "System"}, "schedule_read_only"),
        (
            {"switch_points": [{"time": "06:10", "temperature": 20}]},
            "invalid_schedule",
        ),
        (
            {"switch_points": [{"time": "00:00", "temperature": 31}]},
            "invalid_schedule",
        ),
        (
            {"switch_points": [{"time": "6 Uhr", "temperature": 20}]},
            "invalid_schedule",
        ),
        ({"room_id": "hz_99"}, "room_not_found"),
    ],
    ids=[
        "unknown-label",
        "system",
        "off-raster",
        "too-warm",
        "bad-time",
        "unknown-room",
    ],
)
async def test_set_switch_points_refusals_write_nothing(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    config_dir: Path,
    data: dict[str, Any],
    key: str,
) -> None:
    with pytest.raises(ServiceValidationError) as raised:
        await _set_switch_points(hass, **{ATTR_ENTITY_ID: SELECT_HZ_1, **data})

    assert raised.value.translation_key == key
    assert rooms["hz_1"].puts == []
    assert _backups(config_dir) == []


async def test_set_switch_points_with_an_unknown_label_in_one_room_writes_none(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], loaded_entry: MockConfigEntry
) -> None:
    coordinator = loaded_entry.runtime_data
    hz_2 = coordinator.data["hz_2"]
    coordinator.data["hz_2"] = type(hz_2)(
        room=hz_2.room,
        schedules=type(hz_2.schedules)(
            room_id="hz_2",
            active_schedule_id=None,
            has_free_slots=True,
            schedules=tuple(s for s in hz_2.schedules.schedules if s.id != UNNAMED_ID),
        ),
        climate=None,
    )

    with pytest.raises(ServiceValidationError):
        await _set_switch_points(hass, room_id=["hz_1", "hz_2"])

    assert rooms["hz_1"].puts == []


async def test_set_switch_points_needs_a_room(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    with pytest.raises(ServiceValidationError) as raised:
        await _set_switch_points(hass)

    assert raised.value.translation_key == "no_room"


async def test_set_switch_points_needs_an_admin(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    hass_read_only_user: MockUser,
) -> None:
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "set_switch_points",
            {
                "room_id": "hz_1",
                "schedule": UNNAMED_LABEL,
                "days": ["monday"],
                "switch_points": NEW_POINTS,
            },
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )

    assert rooms["hz_1"].puts == []


async def test_set_switch_points_controller_error(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    rooms["hz_1"].put_status = 503

    with pytest.raises(HomeAssistantError) as raised:
        await _set_switch_points(hass, room_id="hz_1")

    assert raised.value.translation_key == "write_failed"


async def test_restore_latest_backup_undoes_the_change(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], config_dir: Path
) -> None:
    room = rooms["hz_1"]
    original = copy.deepcopy(room.schedule(UNNAMED_ID))
    await _set_switch_points(hass, room_id="hz_1")

    await _restore(hass, **{ATTR_ENTITY_ID: SELECT_HZ_1})

    assert room.schedule(UNNAMED_ID) == original
    assert len(room.puts) == 2
    assert len(_backups(config_dir)) == 2


async def test_restore_named_backup(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], config_dir: Path
) -> None:
    room = rooms["hz_1"]
    original = copy.deepcopy(room.schedule(UNNAMED_ID))
    await _set_switch_points(hass, room_id="hz_1")
    [first] = _backups(config_dir)
    await _set_switch_points(
        hass, room_id="hz_1", switch_points=[{"time": "00:00", "temperature": 5}]
    )

    await _restore(hass, room_id="hz_1", file=first)

    assert room.schedule(UNNAMED_ID) == original


async def test_restore_leaves_the_active_schedule(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    room = rooms["hz_1"]
    await _set_switch_points(hass, room_id="hz_1")
    room.state["activeScheduleId"] = UNNAMED_ID

    await _restore(hass, room_id="hz_1")

    assert room.state["activeScheduleId"] == UNNAMED_ID


async def test_restore_without_differences_writes_nothing(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], config_dir: Path
) -> None:
    await _set_switch_points(hass, room_id="hz_1")
    await _restore(hass, room_id="hz_1")
    puts = len(rooms["hz_1"].puts)
    backups = _backups(config_dir)

    await _restore(hass, room_id="hz_1", file=backups[0])

    assert len(rooms["hz_1"].puts) == puts
    assert _backups(config_dir) == backups


@pytest.mark.parametrize(
    "file",
    [
        None,
        "hz_1_20261209T143005123456Z.json",
        "../../secrets.yaml",
        "hz_2_20261209T143005123456Z.json",
    ],
    ids=["no-backup-yet", "unknown-file", "traversal", "other-room"],
)
async def test_restore_missing_or_foreign_backup(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], file: str | None
) -> None:
    data = {"room_id": "hz_1"} if file is None else {"room_id": "hz_1", "file": file}

    with pytest.raises(ServiceValidationError) as raised:
        await _restore(hass, **data)

    assert raised.value.translation_key == "backup_not_found"
    assert rooms["hz_1"].puts == []


async def test_restore_to_one_room_only(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    with pytest.raises(ServiceValidationError) as raised:
        await _restore(hass, room_id=["hz_1", "hz_2"])

    assert raised.value.translation_key == "one_room_only"


async def test_restore_needs_an_admin(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    hass_read_only_user: MockUser,
) -> None:
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "restore_backup",
            {"room_id": "hz_1"},
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )


async def test_actions_while_not_loaded(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    await hass.config_entries.async_unload(loaded_entry.entry_id)

    with pytest.raises(ServiceValidationError) as raised:
        await _restore(hass, room_id="hz_1")

    assert raised.value.translation_key == "not_loaded"
