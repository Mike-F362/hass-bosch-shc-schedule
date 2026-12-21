"""Actions set_switch_points, restore_backup and list_backups."""

from __future__ import annotations

import copy
from datetime import datetime
import json
from pathlib import Path
from typing import Any

from homeassistant.components.select import (
    ATTR_OPTION,
    SERVICE_SELECT_OPTION,
)
from homeassistant.components.select import DOMAIN as SELECT_DOMAIN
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

from custom_components.bosch_shc_schedule.backup import BackupError
from custom_components.bosch_shc_schedule.const import DOMAIN
from custom_components.bosch_shc_schedule.models import DAYS

from .conftest import (
    VACATION_ID,
    WORKDAY_ID,
    FakeRoom,
    backup_folder,
    fake_controller,
)

UNNAMED_ID = "abcd0001-0000-4000-8000-00000000beef"
UNNAMED_LABEL = "Plan abcd"
SYSTEM_ID = "11111111-2222-4333-8444-555555555555"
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
    folder = backup_folder(config_dir)
    return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []


async def _activate(hass: HomeAssistant, option: str) -> None:
    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: SELECT_HZ_1, ATTR_OPTION: option},
        blocking=True,
    )


async def _list_backups(hass: HomeAssistant, **data: Any) -> dict[str, Any]:
    response = await hass.services.async_call(
        DOMAIN, "list_backups", data, blocking=True, return_response=True
    )
    assert response is not None
    return dict(response)


def _switch_points(room: FakeRoom, day: str) -> list[tuple[int, float]]:
    profile = next(p for p in room.schedule(UNNAMED_ID)["profiles"] if p["day"] == day)
    return [
        (point["startTimeMinutes"], point["value"]["temperature"])
        for point in profile["switchPoints"]
    ]


def _set_schedule(room: FakeRoom, schedule: dict[str, Any]) -> None:
    """Change a schedule on the controller, as the Bosch app would."""
    room.state["scheduleData"] = [
        copy.deepcopy(schedule) if s["id"] == schedule["id"] else s
        for s in room.state["scheduleData"]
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


async def _restore_with_response(hass: HomeAssistant, **data: Any) -> dict[str, Any]:
    response = await hass.services.async_call(
        DOMAIN, "restore_backup", data, blocking=True, return_response=True
    )
    assert response is not None
    return dict(response)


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
            {
                "switch_points": [
                    {"time": "00:00", "temperature": 20},
                    {"time": "06:07", "temperature": 20},
                ]
            },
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


@pytest.mark.parametrize("named", [True, False], ids=["named-file", "newest"])
async def test_restore_without_differences_is_refused(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], config_dir: Path, named: bool
) -> None:
    room = rooms["hz_1"]
    original = copy.deepcopy(room.schedule(UNNAMED_ID))
    await _set_switch_points(hass, room_id="hz_1")
    _set_schedule(room, original)  # changed back in the Bosch app
    puts = len(room.puts)
    backups = _backups(config_dir)
    data = {"file": backups[0]} if named else {}

    with pytest.raises(ServiceValidationError) as raised:
        await _restore(hass, room_id="hz_1", **data)

    assert raised.value.translation_key == "nothing_to_restore"
    assert "Living Room" in str(raised.value)
    assert len(rooms["hz_1"].puts) == puts
    assert _backups(config_dir) == backups


async def test_restore_after_a_schedule_change_undoes_the_edit(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    """Review B-02, case 1: edit Monday, switch plans, restore the newest."""
    room = rooms["hz_1"]
    original = copy.deepcopy(room.schedule(UNNAMED_ID))
    await _set_switch_points(hass, room_id="hz_1")
    await _activate(hass, "Vacation")

    await _restore(hass, room_id="hz_1")

    assert room.schedule(UNNAMED_ID) == original
    assert room.state["activeScheduleId"] == VACATION_ID


async def test_switching_schedules_takes_no_backup(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], config_dir: Path
) -> None:
    """Review B-02, case 2: switching plans cannot push edits out of the backups."""
    await _set_switch_points(hass, room_id="hz_1")
    backups = _backups(config_dir)

    for option in ("Vacation", "Workday", "Vacation"):
        await _activate(hass, option)

    assert _backups(config_dir) == backups


async def test_restore_newest_skips_backups_equal_to_the_current_state(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], config_dir: Path
) -> None:
    room = rooms["hz_1"]
    original = copy.deepcopy(room.schedule(UNNAMED_ID))
    await _set_switch_points(hass, room_id="hz_1")
    changed = copy.deepcopy(room.schedule(UNNAMED_ID))
    await _set_switch_points(
        hass, room_id="hz_1", switch_points=[{"time": "00:00", "temperature": 5}]
    )
    # Changed back in the Bosch app: the newest backup equals the current state.
    _set_schedule(room, changed)

    await _restore(hass, room_id="hz_1")

    assert room.schedule(UNNAMED_ID) == original


async def test_restore_skips_an_unreadable_newest_backup(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    config_dir: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    room = rooms["hz_1"]
    original = copy.deepcopy(room.schedule(UNNAMED_ID))
    await _set_switch_points(hass, room_id="hz_1")
    truncated = backup_folder(config_dir) / "hz_1_29991231T235959999999Z.json"
    truncated.write_text('{"format": 1, "room_id": "hz', encoding="utf-8")

    await _restore(hass, room_id="hz_1")

    assert room.schedule(UNNAMED_ID) == original
    assert truncated.name in caplog.text


async def test_restore_answers_what_was_restored_and_skipped(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], config_dir: Path
) -> None:
    """A backed-up plan off the rules is skipped, the others are restored."""
    room = rooms["hz_1"]
    original = copy.deepcopy(room.schedule(UNNAMED_ID))
    await _set_switch_points(hass, room_id="hz_1")
    [name] = _backups(config_dir)
    path = backup_folder(config_dir) / name
    content = json.loads(path.read_text(encoding="utf-8"))
    vacation = next(
        s for s in content["controller"]["scheduleData"] if s["id"] == VACATION_ID
    )
    vacation["profiles"][0]["switchPoints"][1]["startTimeMinutes"] = 367
    path.write_text(json.dumps(content), encoding="utf-8")

    response = await _restore_with_response(hass, room_id="hz_1")

    assert response["file"] == name
    assert response["restored"] == [
        {"schedule_id": UNNAMED_ID, "schedule": "Plan abcd"}
    ]
    skipped = {s["schedule_id"]: s for s in response["skipped"]}
    assert skipped[VACATION_ID]["reason"] == "invalid"
    assert "06:07" in skipped[VACATION_ID]["error"]
    assert skipped[WORKDAY_ID]["reason"] == "unchanged"
    assert skipped[SYSTEM_ID]["reason"] == "unchanged"
    assert skipped[SYSTEM_ID]["error"] is None
    assert room.schedule(UNNAMED_ID) == original


async def test_restore_takes_switch_points_on_the_five_minute_raster(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    room = rooms["hz_1"]
    tuesday = next(
        p for p in room.schedule(UNNAMED_ID)["profiles"] if p["day"] == "TUESDAY"
    )
    tuesday["switchPoints"].append(
        {
            "startTimeMinutes": 365,
            "value": {"@type": "temperatureSwitchPointValue", "temperature": 20.5},
        }
    )
    original = copy.deepcopy(room.schedule(UNNAMED_ID))
    await _set_switch_points(hass, room_id="hz_1", days=["tuesday"])

    await _restore(hass, room_id="hz_1")

    assert room.schedule(UNNAMED_ID) == original
    assert (365, 20.5) in _switch_points(room, "TUESDAY")


async def test_restore_failing_midway_names_what_was_written(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], config_dir: Path
) -> None:
    room = rooms["hz_1"]
    await _set_switch_points(hass, room_id="hz_1")
    await _set_switch_points(hass, room_id="hz_1", schedule="Vacation")
    first = _backups(config_dir)[0]
    room.puts_until_failure = 1

    with pytest.raises(HomeAssistantError) as raised:
        await _restore(hass, room_id="hz_1", file=first)

    assert raised.value.translation_key == "partly_written"
    assert raised.value.translation_placeholders["written"] == "Vacation"
    assert "Vacation" in str(raised.value)
    assert "HTTP 503" in str(raised.value)


async def test_restore_failing_at_the_first_write_is_a_plain_failure(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    await _set_switch_points(hass, room_id="hz_1")
    rooms["hz_1"].put_status = 503

    with pytest.raises(HomeAssistantError) as raised:
        await _restore(hass, room_id="hz_1")

    assert raised.value.translation_key == "write_failed"


async def test_set_switch_points_failing_in_the_second_room_names_the_first(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    rooms["hz_2"].put_status = 503

    with pytest.raises(HomeAssistantError) as raised:
        await _set_switch_points(hass, room_id=["hz_1", "hz_2"])

    assert raised.value.translation_key == "partly_written"
    assert raised.value.translation_placeholders["written"] == "Living Room"
    assert len(rooms["hz_1"].puts) == 1


async def test_set_switch_points_failing_in_the_first_room_is_a_plain_failure(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    rooms["hz_1"].put_status = 503

    with pytest.raises(HomeAssistantError) as raised:
        await _set_switch_points(hass, room_id=["hz_1", "hz_2"])

    assert raised.value.translation_key == "write_failed"
    assert rooms["hz_2"].puts == []


async def test_list_backups_of_a_room(
    hass: HomeAssistant, rooms: dict[str, FakeRoom], config_dir: Path
) -> None:
    await _set_switch_points(hass, room_id="hz_1")
    await _restore(hass, room_id="hz_1")
    update, restore = _backups(config_dir)

    response = await _list_backups(hass, **{ATTR_ENTITY_ID: SELECT_HZ_1})

    assert response == {
        "rooms": [
            {
                "room_id": "hz_1",
                "name": "Living Room",
                "backups": [
                    {
                        "file": restore,
                        "created": response["rooms"][0]["backups"][0]["created"],
                        "reason": "restore",
                        "schedule_id": None,
                        "schedule": None,
                        "differs": True,
                    },
                    {
                        "file": update,
                        "created": response["rooms"][0]["backups"][1]["created"],
                        "reason": "update",
                        "schedule_id": UNNAMED_ID,
                        "schedule": UNNAMED_LABEL,
                        "differs": False,
                    },
                ],
            }
        ]
    }
    created = response["rooms"][0]["backups"][0]["created"]
    assert datetime.fromisoformat(created).tzinfo is not None


async def test_list_backups_of_all_rooms(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    await _set_switch_points(hass, room_id="hz_2")

    response = await _list_backups(hass)

    listed = {room["room_id"]: len(room["backups"]) for room in response["rooms"]}
    assert listed == {"hz_1": 0, "hz_2": 1}


async def test_list_backups_needs_a_response(
    hass: HomeAssistant, rooms: dict[str, FakeRoom]
) -> None:
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "list_backups", {"room_id": "hz_1"}, blocking=True
        )


async def test_list_backups_needs_an_admin(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    hass_read_only_user: MockUser,
) -> None:
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "list_backups",
            {"room_id": "hz_1"},
            blocking=True,
            return_response=True,
            context=Context(user_id=hass_read_only_user.id),
        )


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


def _fail_backups(monkeypatch: pytest.MonkeyPatch, entry: MockConfigEntry) -> None:
    def full_disk(backup: Any) -> str:
        raise BackupError("No space left on device")

    monkeypatch.setattr(entry.runtime_data.backups, "save", full_disk)


async def test_set_switch_points_backup_failure_writes_nothing(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    loaded_entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fail_backups(monkeypatch, loaded_entry)

    with pytest.raises(HomeAssistantError) as raised:
        await _set_switch_points(hass, room_id="hz_1")

    assert raised.value.translation_key == "backup_failed"
    assert rooms["hz_1"].puts == []


async def test_restore_backup_failure_writes_nothing(
    hass: HomeAssistant,
    rooms: dict[str, FakeRoom],
    loaded_entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _set_switch_points(hass, room_id="hz_1")
    puts = len(rooms["hz_1"].puts)
    _fail_backups(monkeypatch, loaded_entry)

    with pytest.raises(HomeAssistantError) as raised:
        await _restore(hass, room_id="hz_1")

    assert raised.value.translation_key == "backup_failed"
    assert len(rooms["hz_1"].puts) == puts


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
