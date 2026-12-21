"""Backups of a room's heating schedules, taken right before a schedule is written.

No Home Assistant imports. A backup holds the room's schedules exactly as the
controller returned them just before the write (``scheduleData`` objects
unchanged), so a restore can put back what was there. The functions and the
methods of :class:`BackupStore` do blocking file I/O: run them in an executor.

Every controller has its own folder, named by :func:`controller_folder`, since
room ids repeat across controllers. File name: ``<room_id>_<UTC time,
microseconds>Z.json``, e.g. ``hz_1_20261209T143005123456Z.json``. The time has
a fixed width, so the alphabetical order of a room's files is their
chronological order.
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
_UNSAFE_FOLDER_CHARACTERS: Final = re.compile(r"[^0-9A-Za-z_-]")


class BackupError(Exception):
    """A backup cannot be written or read."""


class BackupNotFoundError(BackupError):
    """There is no backup of that name (or none at all) for the room."""


class NothingToRestoreError(BackupError):
    """No backup in question differs from the room's current schedules."""

    def __init__(self, room: str) -> None:
        super().__init__(f"No backup of {room} differs from its current schedules")
        self.room = room


class BackupReason(StrEnum):
    """The write a backup was taken for."""

    UPDATE = "update"
    ACTIVATE = "activate"
    """Taken before a schedule was made active, up to 0.1.x; still read."""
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
    """Backup files of one controller's rooms, the newest ones per room kept.

    Every error of the file system is raised as BackupError. Blocking: call
    every method in an executor.
    """

    def __init__(self, directory: Path, keep_per_room: int = BACKUPS_PER_ROOM) -> None:
        self.directory = directory
        self._keep_per_room = keep_per_room

    def save(self, backup: Backup) -> str:
        """Write a backup, drop the room's oldest ones; return the file name.

        Raises BackupError if the file cannot be written; then no backup file
        is left behind. An existing file is never overwritten.
        """
        validate_room_id(backup.room_id)
        content = json.dumps(backup.to_json(), indent=2, ensure_ascii=False)
        path = self.directory / backup.file_name
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            _write_new_file(path, content)
        except OSError as err:
            raise BackupError(f"Writing backup {path} failed: {err}") from err
        self._prune(backup.room_id)
        return path.name

    def load(self, room_id: str, file_name: str) -> Backup:
        """Read the backup ``file_name`` of the room.

        Raises BackupNotFoundError for an unknown or foreign file name and
        BackupError for a file that cannot be read or is no backup.
        """
        validate_room_id(room_id)
        if not _is_backup_of(file_name, room_id):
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

    def readable_backups(self, room_id: str) -> list[Backup]:
        """The room's backups, newest first; unreadable files are skipped.

        A file cut off by a full disk or broken otherwise is logged and never
        stands in the way of the older ones. Raises BackupError if the folder
        cannot be listed.
        """
        backups = []
        for name in reversed(self.file_names(room_id)):
            try:
                backups.append(self.load(room_id, name))
            except BackupError as err:
                _LOGGER.warning("Skipping backup %s, it cannot be read: %s", name, err)
        return backups

    def file_names(self, room_id: str) -> list[str]:
        """Names of the room's backups, oldest first.

        Raises BackupError if the folder cannot be listed.
        """
        try:
            if not self.directory.is_dir():
                return []
            return sorted(
                path.name
                for path in self.directory.iterdir()
                if _is_backup_of(path.name, room_id) and path.is_file()
            )
        except OSError as err:
            raise BackupError(
                f"Listing backups in {self.directory} failed: {err}"
            ) from err

    def _prune(self, room_id: str) -> None:
        """Delete all but the newest backups of the room.

        Failures are only logged: the backup just written is what protects
        the coming write.
        """
        try:
            names = self.file_names(room_id)
        except BackupError as err:
            _LOGGER.warning("Dropping old backups of room %s failed: %s", room_id, err)
            return
        for name in names[: max(len(names) - self._keep_per_room, 0)]:
            try:
                (self.directory / name).unlink()
            except OSError as err:
                _LOGGER.warning("Deleting old backup %s failed: %s", name, err)


def controller_folder(controller_id: str) -> str:
    """Name of a controller's backup folder: its id, safe as a path part.

    The id comes from the controller (its MAC address); anything but ASCII
    letters, digits, ``-`` and ``_`` becomes ``_``, so it cannot leave the
    backup folder.
    """
    return _UNSAFE_FOLDER_CHARACTERS.sub("_", controller_id) or "_"


def move_backups(source: Path, target: Path) -> int:
    """Move the backup files directly in ``source`` to ``target``.

    For backups taken before they were kept per controller. A file already
    in ``target`` is not overwritten; failures are logged, not raised.
    Returns how many files were moved.
    """
    moved = 0
    try:
        names = backup_names_in(source)
        if names:
            target.mkdir(parents=True, exist_ok=True)
    except OSError as err:
        _LOGGER.warning("Moving backups from %s failed: %s", source, err)
        return 0
    for name in names:
        try:
            _move_without_overwriting(source / name, target / name)
        except OSError as err:
            _LOGGER.warning("Moving backup %s to %s failed: %s", name, target, err)
        else:
            moved += 1
    return moved


def backup_names_in(folder: Path) -> list[str]:
    """Names of the backup files of any room directly in ``folder``.

    Raises OSError if the folder exists but cannot be listed.
    """
    if not folder.is_dir():
        return []
    return sorted(
        path.name
        for path in folder.iterdir()
        if _FILE_NAME_PATTERN.fullmatch(path.name) and path.is_file()
    )


def _write_new_file(path: Path, content: str) -> None:
    """Write ``path``, which must not exist yet, as a whole or not at all.

    The name is taken first (fails if it exists), the content goes to a
    temporary file in the same folder, which then replaces the empty file.
    A failure removes both, so no cut-off file is left under the name.
    """
    temporary = path.with_name(f".{path.name}.tmp")
    path.touch(exist_ok=False)
    try:
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)
    except OSError:
        temporary.unlink(missing_ok=True)
        path.unlink(missing_ok=True)
        raise


def _move_without_overwriting(source: Path, target: Path) -> None:
    """Move ``source`` to ``target`` unless ``target`` exists."""
    target.touch(exist_ok=False)
    try:
        source.replace(target)
    except OSError:
        target.unlink(missing_ok=True)
        raise


def _is_backup_of(file_name: str, room_id: str) -> bool:
    match = _FILE_NAME_PATTERN.fullmatch(file_name)
    return match is not None and match.group(1) == room_id
