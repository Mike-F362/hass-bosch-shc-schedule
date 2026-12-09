"""Backups of a room's heating schedules, taken right before every write.

No Home Assistant imports. A backup holds the room's schedules exactly as the
controller returned them just before the write (``scheduleData`` objects
unchanged), so a restore can put back what was there. The methods of
:class:`BackupStore` do blocking file I/O: run them in an executor.

File name: ``<room_id>_<UTC time, microseconds>Z.json``, e.g.
``hz_1_20261209T143005123456Z.json``. The time has a fixed width, so the
alphabetical order of a room's files is their chronological order.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
import json
import logging
from pathlib import Path
import re
from typing import Any, Final

from .api import validate_room_id
from .const import BACKUPS_PER_ROOM
from .models import RoomSchedules

_LOGGER = logging.getLogger(__name__)

BACKUP_FORMAT_VERSION: Final = 1

_FILE_TIME_FORMAT: Final = "%Y%m%dT%H%M%S%f"
# Only names this module writes are accepted: no path separators, no "..".
_FILE_NAME_PATTERN: Final = re.compile(r"(hz_[0-9]+)_([0-9]{8}T[0-9]{12})Z\.json")


class BackupError(Exception):
    """A backup cannot be written or read."""


class BackupNotFoundError(BackupError):
    """There is no backup of that name (or none at all) for the room."""


class BackupReason(StrEnum):
    """The write a backup was taken for."""

    UPDATE = "update"
    ACTIVATE = "activate"
    RESTORE = "restore"


@dataclass(frozen=True, slots=True)
class Backup:
    """The schedules of one room as read right before a write."""

    room_id: str
    created: datetime
    """Aware time the backup was taken."""
    reason: BackupReason
    schedules: RoomSchedules
    schedule_id: str | None = None
    """The schedule the write was about, if it was about one."""

    @property
    def file_name(self) -> str:
        """Name of the backup file."""
        created = self.created.astimezone(UTC)
        return f"{self.room_id}_{created.strftime(_FILE_TIME_FORMAT)}Z.json"

    def to_json(self) -> dict[str, Any]:
        """Return the file content."""
        return {
            "format": BACKUP_FORMAT_VERSION,
            "room_id": self.room_id,
            "created": self.created.isoformat(),
            "reason": str(self.reason),
            "schedule_id": self.schedule_id,
            "controller": _controller_state(self.schedules),
        }

    @classmethod
    def from_json(cls, data: Any) -> Backup:
        """Parse file content; raise BackupError if it is not a backup."""
        if not isinstance(data, Mapping) or data.get("format") != BACKUP_FORMAT_VERSION:
            raise BackupError("Not a backup of a supported format")
        room_id = data.get("room_id")
        schedule_id = data.get("schedule_id")
        if not isinstance(room_id, str):
            raise BackupError("Malformed backup: no room id")
        try:
            created = datetime.fromisoformat(data["created"])
            reason = BackupReason(data["reason"])
            schedules = RoomSchedules.from_api(room_id, data["controller"])
        except (KeyError, TypeError, ValueError) as err:
            # ScheduleDataError is a ValueError, too.
            raise BackupError(f"Malformed backup: {err}") from err
        if created.tzinfo is None:
            raise BackupError("Malformed backup: time without time zone")
        return cls(
            room_id=room_id,
            created=created,
            reason=reason,
            schedules=schedules,
            schedule_id=schedule_id if isinstance(schedule_id, str) else None,
        )


def _controller_state(schedules: RoomSchedules) -> dict[str, Any]:
    """Rebuild the controller's answer from the objects kept as read."""
    state: dict[str, Any] = {}
    if schedules.active_schedule_id is not None:
        state["activeScheduleId"] = schedules.active_schedule_id
    state["hasFreeScheduleSlots"] = schedules.has_free_slots
    state["scheduleData"] = [dict(schedule.raw) for schedule in schedules.schedules]
    return state


class BackupStore:
    """Backup files of all rooms in one folder, the newest ones per room kept.

    Blocking: call every method in an executor.
    """

    def __init__(self, directory: Path, keep_per_room: int = BACKUPS_PER_ROOM) -> None:
        self.directory = directory
        self._keep_per_room = keep_per_room

    def save(self, backup: Backup) -> str:
        """Write a backup, drop the room's oldest ones; return the file name.

        Raises BackupError if the file cannot be written. An existing file
        is never overwritten.
        """
        validate_room_id(backup.room_id)
        content = json.dumps(backup.to_json(), indent=2, ensure_ascii=False)
        path = self.directory / backup.file_name
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as file:
                file.write(content)
        except OSError as err:
            raise BackupError(f"Writing backup {path} failed: {err}") from err
        self._prune(backup.room_id)
        return path.name

    def load(self, room_id: str, file_name: str | None = None) -> Backup:
        """Read a backup of the room, the newest one if no name is given.

        Raises BackupNotFoundError for an unknown or foreign file name and
        BackupError for a file that cannot be read or is no backup.
        """
        validate_room_id(room_id)
        if file_name is None:
            file_name = self._newest(room_id)
        elif not _is_backup_of(file_name, room_id):
            raise BackupNotFoundError(f"{file_name!r} is no backup name of {room_id}")
        path = self.directory / file_name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as err:
            raise BackupNotFoundError(f"There is no backup {file_name}") from err
        except (OSError, ValueError) as err:
            raise BackupError(f"Reading backup {file_name} failed: {err}") from err
        backup = Backup.from_json(data)
        if backup.room_id != room_id:
            raise BackupError(f"Backup {file_name} belongs to room {backup.room_id}")
        return backup

    def file_names(self, room_id: str) -> list[str]:
        """Names of the room's backups, oldest first."""
        if not self.directory.is_dir():
            return []
        return sorted(
            path.name
            for path in self.directory.iterdir()
            if _is_backup_of(path.name, room_id) and path.is_file()
        )

    def _newest(self, room_id: str) -> str:
        names = self.file_names(room_id)
        if not names:
            raise BackupNotFoundError(f"There is no backup of room {room_id}")
        return names[-1]

    def _prune(self, room_id: str) -> None:
        """Delete all but the newest backups of the room.

        A file that cannot be deleted is only logged: the backup just written
        is what protects the coming write.
        """
        names = self.file_names(room_id)
        for name in names[: max(len(names) - self._keep_per_room, 0)]:
            try:
                (self.directory / name).unlink()
            except OSError as err:
                _LOGGER.warning("Deleting old backup %s failed: %s", name, err)


def _is_backup_of(file_name: str, room_id: str) -> bool:
    match = _FILE_NAME_PATTERN.fullmatch(file_name)
    return match is not None and match.group(1) == room_id
