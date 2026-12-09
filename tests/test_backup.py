"""Tests for the backup files (naming, round trip, rotation, safe loading)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from custom_components.bosch_shc_schedule.api import BoschShcInvalidIdError
from custom_components.bosch_shc_schedule.backup import (
    Backup,
    BackupError,
    BackupNotFoundError,
    BackupReason,
    BackupStore,
)
from custom_components.bosch_shc_schedule.models import RoomSchedules
from tests.common import load_fixture

T0 = datetime(2026, 12, 9, 14, 30, 5, 123456, tzinfo=UTC)
UNNAMED = "abcd0001-0000-4000-8000-00000000beef"


def _backup(
    room_id: str = "hz_1", created: datetime = T0, data: dict | None = None
) -> Backup:
    data = data if data is not None else load_fixture("schedules_hz_1.json")
    return Backup(
        room_id=room_id,
        created=created,
        reason=BackupReason.UPDATE,
        schedules=RoomSchedules.from_api(room_id, data),
        schedule_id=UNNAMED,
    )


@pytest.fixture
def store(tmp_path: Path) -> BackupStore:
    return BackupStore(tmp_path / "backups", keep_per_room=3)


def test_file_name_has_room_and_utc_time() -> None:
    assert _backup().file_name == "hz_1_20261209T143005123456Z.json"


def test_file_name_converts_to_utc() -> None:
    winter_time = T0.astimezone(timezone(timedelta(hours=1)))

    assert _backup(created=winter_time).file_name == (
        "hz_1_20261209T143005123456Z.json"
    )


def test_content_is_the_controller_state_as_read() -> None:
    data = load_fixture("schedules_hz_1.json")

    content = _backup(data=data).to_json()

    assert content["controller"] == data
    assert content["room_id"] == "hz_1"
    assert content["reason"] == "update"
    assert content["schedule_id"] == UNNAMED
    assert content["format"] == 1


def test_content_without_active_schedule_omits_it() -> None:
    data = load_fixture("schedules_hz_1.json")
    del data["activeScheduleId"]

    assert "activeScheduleId" not in _backup(data=data).to_json()["controller"]


def test_save_and_load_round_trip(store: BackupStore) -> None:
    backup = _backup()

    name = store.save(backup)
    loaded = store.load("hz_1", name)

    assert name == backup.file_name
    assert loaded == backup
    assert [s.raw for s in loaded.schedules.schedules] == [
        s.raw for s in backup.schedules.schedules
    ]


def test_save_writes_readable_json(store: BackupStore) -> None:
    name = store.save(_backup())

    content = json.loads((store.directory / name).read_text(encoding="utf-8"))

    assert content["controller"] == load_fixture("schedules_hz_1.json")


def test_save_never_overwrites(store: BackupStore) -> None:
    store.save(_backup())

    with pytest.raises(BackupError, match="Writing backup"):
        store.save(_backup())


def test_save_keeps_only_the_newest_per_room(store: BackupStore) -> None:
    names = [store.save(_backup(created=T0 + timedelta(seconds=n))) for n in range(5)]
    other_room = store.save(_backup(room_id="hz_10"))

    assert store.file_names("hz_1") == names[2:]
    assert store.file_names("hz_10") == [other_room]


def test_save_refuses_a_malformed_room_id(store: BackupStore) -> None:
    with pytest.raises(BoschShcInvalidIdError):
        store.save(_backup(room_id="../hz_1"))


def test_save_failure_is_a_backup_error(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("not a folder", encoding="utf-8")

    with pytest.raises(BackupError):
        BackupStore(blocker / "backups").save(_backup())


def test_load_without_name_returns_the_newest(store: BackupStore) -> None:
    store.save(_backup(created=T0))
    newest = store.save(_backup(created=T0 + timedelta(minutes=1)))
    store.save(_backup(room_id="hz_10", created=T0 + timedelta(hours=1)))

    assert store.load("hz_1").file_name == newest


def test_load_without_any_backup_is_not_found(store: BackupStore) -> None:
    with pytest.raises(BackupNotFoundError):
        store.load("hz_1")


def test_load_of_a_missing_file_is_not_found(store: BackupStore) -> None:
    with pytest.raises(BackupNotFoundError):
        store.load("hz_1", "hz_1_20261209T143005123456Z.json")


@pytest.mark.parametrize(
    "file_name",
    [
        "../hz_1_20261209T143005123456Z.json",
        "hz_1_20261209T143005123456Z.json/../../secrets.yaml",
        "hz_10_20261209T143005123456Z.json",
        "hz_1_latest.json",
        "/etc/passwd",
    ],
    ids=["parent-dir", "traversal-suffix", "other-room", "free-name", "absolute"],
)
def test_load_accepts_only_backup_names_of_the_room(
    store: BackupStore, file_name: str
) -> None:
    store.save(_backup(room_id="hz_10"))

    with pytest.raises(BackupNotFoundError):
        store.load("hz_1", file_name)


def test_load_of_a_broken_file_is_a_backup_error(store: BackupStore) -> None:
    name = store.save(_backup())
    (store.directory / name).write_text("{", encoding="utf-8")

    with pytest.raises(BackupError, match="Reading backup"):
        store.load("hz_1", name)


def test_load_refuses_content_of_another_room(store: BackupStore) -> None:
    other = _backup(room_id="hz_2")
    name = "hz_1_20261209T143005123456Z.json"
    store.directory.mkdir(parents=True)
    (store.directory / name).write_text(json.dumps(other.to_json()), encoding="utf-8")

    with pytest.raises(BackupError, match="belongs to room hz_2"):
        store.load("hz_1", name)


@pytest.mark.parametrize(
    "change",
    [
        {"format": 2},
        {"room_id": None},
        {"created": "yesterday"},
        {"created": "2026-12-09T14:30:05"},
        {"reason": "unknown"},
        {"controller": {"scheduleData": "none"}},
    ],
    ids=["format", "room", "time", "naive-time", "reason", "controller"],
)
def test_from_json_refuses_malformed_content(change: dict) -> None:
    content = {**_backup().to_json(), **change}

    with pytest.raises(BackupError):
        Backup.from_json(content)


def test_file_names_of_a_missing_folder_is_empty(store: BackupStore) -> None:
    assert store.file_names("hz_1") == []
