"""Polls rooms, heating schedules and climate state of the controller."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
import logging
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import (
    BoschShcConnectionError,
    BoschShcError,
    BoschShcResponseError,
    BoschShcScheduleClient,
)
from .backup import (
    Backup,
    BackupNotFoundError,
    BackupReason,
    BackupStore,
    NothingToRestoreError,
    backup_names_in,
    controller_folder,
    move_backups,
)
from .changes import (
    PartlyWrittenError,
    ProfilesChange,
    RestorePlan,
    ScheduleNotFoundError,
    SkipReason,
    restore_plan,
    same_profiles,
)
from .const import (
    BACKUP_FOLDER,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    ERROR_ENTITY_NOT_FOUND,
    HTTP_NOT_FOUND,
    ROOM_READ_FAILURES_BEFORE_UNAVAILABLE,
    ROOMS_REFRESH_INTERVAL,
)
from .models import (
    ClimateState,
    Profiles,
    Room,
    RoomSchedules,
    Schedule,
    ScheduleReadOnlyError,
    TemperatureLevel,
    validate_profiles,
)

_LOGGER = logging.getLogger(__name__)

type BoschShcScheduleConfigEntry = ConfigEntry[BoschShcScheduleCoordinator]


@dataclass(frozen=True, slots=True)
class RoomData:
    """Everything known about one room with heating schedules."""

    room: Room
    schedules: RoomSchedules
    climate: ClimateState | None
    """None if the room has no climate service (HTTP 404) or it failed."""
    temperature: TemperatureLevel | None = None
    """Measured temperature; None if the room has no such service (HTTP 404)."""


type RoomDataById = dict[str, RoomData]


@dataclass(frozen=True, slots=True)
class RestoreResult:
    """What a restore wrote back and what it left alone."""

    backup: Backup
    plan: RestorePlan
    labels: Mapping[str, str]
    """Label per schedule id: as now, else as in the backup."""
    room_data: RoomData | None
    """The room after the restore."""


@dataclass(frozen=True, slots=True)
class ListedBackup:
    """A backup of a room and whether restoring it would change anything."""

    backup: Backup
    differs: bool
    labels: Mapping[str, str]
    """Label per schedule id: as now, else as in the backup."""


# Warned about backups from before they were kept per controller (once a run).
_LEGACY_BACKUPS_WARNED: HassKey[bool] = HassKey(f"{DOMAIN}_legacy_backups_warned")


class BoschShcScheduleCoordinator(DataUpdateCoordinator[RoomDataById]):
    """Reads every room every few minutes; rooms without schedules are left out.

    A room that fails keeps its last known data for a few polls, so one broken
    room does not make the others unavailable; if it keeps failing, it is left
    out, too. An unreachable controller fails the update.
    """

    config_entry: BoschShcScheduleConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: BoschShcScheduleConfigEntry,
        client: BoschShcScheduleClient,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=DEFAULT_SCAN_INTERVAL,
        )
        self.client = client
        self._rooms: dict[str, Room] = {}
        self._rooms_read_at: datetime | None = None
        self._listed_room_ids: set[str] = set()
        # Failed reads in a row per room, see _async_read_room_or_keep.
        self._room_failures: dict[str, int] = {}
        self._write_lock = asyncio.Lock()
        # Counts every state of a room set outside of a poll (after a write).
        self._room_versions: dict[str, int] = {}
        self._backup_root = Path(hass.config.path(DOMAIN, BACKUP_FOLDER))
        self.backups = BackupStore(
            self._backup_root / controller_folder(entry.unique_id or entry.entry_id)
        )

    async def _async_setup(self) -> None:
        """Move backups from before they were kept per controller (0.1.x).

        With one entry they can only be this controller's. With several,
        whose they are is unknown: they stay, and a warning says so once.
        """
        if len(self.hass.config_entries.async_entries(DOMAIN)) == 1:
            moved = await self.hass.async_add_executor_job(
                move_backups, self._backup_root, self.backups.directory
            )
            if moved:
                _LOGGER.info("Moved %d backup(s) to %s", moved, self.backups.directory)
            return
        if self.hass.data.get(_LEGACY_BACKUPS_WARNED):
            return
        try:
            legacy = await self.hass.async_add_executor_job(
                backup_names_in, self._backup_root
            )
        except OSError as err:
            _LOGGER.warning("Looking for old backups failed: %s", err)
            return
        if legacy:
            self.hass.data[_LEGACY_BACKUPS_WARNED] = True
            _LOGGER.warning(
                "%d backup(s) in %s are from before backups were kept per "
                "controller. With several controllers set up they are not moved; "
                "move each into the folder of its controller to restore it",
                len(legacy),
                self._backup_root,
            )

    async def _async_update_data(self) -> RoomDataById:
        """Read all rooms, one after the other.

        The poll does not take the write lock: reading ten rooms must not hold
        up a save. A room written while the poll runs keeps the state set
        after the write instead of what the poll read before it.
        """
        try:
            rooms = await self._async_get_rooms()
            data: RoomDataById = {}
            versions: dict[str, int] = {}
            for room in rooms:
                versions[room.id] = self._room_versions.get(room.id, 0)
                room_data = await self._async_read_room_or_keep(room)
                if room_data is not None:
                    data[room.id] = room_data
        except BoschShcError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        return self._without_rooms_written_meanwhile(data, versions)

    def _without_rooms_written_meanwhile(
        self, polled: RoomDataById, versions: dict[str, int]
    ) -> RoomDataById:
        """``polled``, but rooms set since their read as they are now.

        Runs without an ``await`` up to the point where the coordinator takes
        the result as its data, so no write can come in between.
        """
        current = self.data or {}
        data: RoomDataById = {}
        for room_id, version in versions.items():
            written_meanwhile = self._room_versions.get(room_id, 0) != version
            source = current if written_meanwhile else polled
            if (room_data := source.get(room_id)) is not None:
                data[room_id] = room_data
        return data

    async def async_activate_schedule(
        self, room_id: str, schedule_id: str
    ) -> RoomData | None:
        """Make a schedule active, then re-read the room and return it.

        Writes are serialized so two calls cannot interleave on the
        controller. No backup is taken: a restore never changes the active
        schedule, and backups taken here would push those of real changes
        out. Raises ScheduleNotFoundError, BoschShcError - the latter only
        until the write went through: if just the re-read fails, the room is
        returned as written (see ``_async_read_back``).
        """
        async with self._write_lock:
            current = await self.client.get_room_schedules(room_id)
            _require_schedule(current, schedule_id)
            await self.client.activate_schedule(room_id, schedule_id)
            written = replace(current, active_schedule_id=schedule_id)
        return await self._async_read_back(room_id, written)

    async def async_update_schedule(
        self, room_id: str, schedule_id: str, change: ProfilesChange
    ) -> RoomData | None:
        """Write the profiles ``change`` derives from the schedule as read now.

        The room is re-read under the write lock, the new profiles are
        checked, the room is backed up, then the schedule is written; nothing
        is written if any step before fails or the profiles are unchanged.
        Returns the re-read room, or the room as written if only the re-read
        fails. Raises ScheduleNotFoundError, ScheduleReadOnlyError,
        ScheduleValidationError, ScheduleChangedError, BackupError,
        BoschShcError.
        """
        async with self._write_lock:
            current = await self.client.get_room_schedules(room_id)
            schedule = _require_schedule(current, schedule_id)
            if schedule.is_read_only:
                raise ScheduleReadOnlyError(
                    f"Schedule {schedule_id} is a SYSTEM schedule and is not written"
                )
            profiles = change(schedule)
            validate_profiles(profiles)
            written = current
            if same_profiles(schedule.profiles, profiles):
                _LOGGER.debug("Schedule %s is unchanged, nothing written", schedule_id)
            else:
                await self._async_backup(current, BackupReason.UPDATE, schedule_id)
                answer = await self.client.update_schedule(room_id, schedule, profiles)
                written = _after_update(current, answer, schedule_id, profiles)
        return await self._async_read_back(room_id, written)

    async def async_restore_backup(
        self, room_id: str, file_name: str | None = None
    ) -> RestoreResult:
        """Write back the profiles of every schedule that differs from a backup.

        Without ``file_name``, the newest backup that differs from the room as
        read now; unreadable files are skipped. Each schedule is decided on
        its own (see ``restore_plan``); the active schedule is left alone. The
        current state is backed up first, so a restore can be undone, too.

        Raises BackupNotFoundError, NothingToRestoreError, BackupError,
        BoschShcError, and PartlyWrittenError if writing stops after some
        schedules were written back.
        """
        failure: PartlyWrittenError | None = None
        async with self._write_lock:
            current = await self.client.get_room_schedules(room_id)
            backup, plan = await self._async_backup_to_restore(current, file_name)
            labels = {**backup.schedules.labels, **current.labels}
            await self._async_backup(current, BackupReason.RESTORE)
            written = current
            restored: list[str] = []
            for step in plan.steps:
                try:
                    answer = await self.client.update_schedule(
                        room_id, step.schedule, step.profiles
                    )
                except BoschShcError as err:
                    if not restored:
                        raise
                    failure = PartlyWrittenError(restored, err)
                    break
                written = _after_update(
                    written, answer, step.schedule.id, step.profiles
                )
                restored.append(labels[step.schedule.id])
        _log_restore(room_id, backup, plan, labels, restored)
        room_data = await self._async_read_back(room_id, written)
        if failure is not None:
            raise failure
        return RestoreResult(
            backup=backup, plan=plan, labels=labels, room_data=room_data
        )

    async def _async_backup_to_restore(
        self, current: RoomSchedules, file_name: str | None
    ) -> tuple[Backup, RestorePlan]:
        """The backup to restore and what it writes back over ``current``."""
        room_id = current.room_id
        if file_name is not None:
            candidates = [
                await self.hass.async_add_executor_job(
                    self.backups.load, room_id, file_name
                )
            ]
        else:
            candidates = await self.hass.async_add_executor_job(
                self.backups.readable_backups, room_id
            )
            if not candidates:
                raise BackupNotFoundError(f"There is no backup of room {room_id}")
        for backup in candidates:
            plan = restore_plan(current, backup.schedules)
            if plan.steps:
                return backup, plan
        raise NothingToRestoreError(self.room_name(room_id))

    async def async_list_backups(self, room_id: str) -> list[ListedBackup]:
        """The room's readable backups, newest first.

        Each says whether a restore would write anything back, compared with
        the room as last read (at most one poll ago, or since the last write).
        Raises BackupError if the folder cannot be listed.
        """
        backups = await self.hass.async_add_executor_job(
            self.backups.readable_backups, room_id
        )
        room_data = (self.data or {}).get(room_id)
        listed = []
        for backup in backups:
            differs = room_data is None or bool(
                restore_plan(room_data.schedules, backup.schedules).steps
            )
            labels = {**backup.schedules.labels}
            if room_data is not None:
                labels.update(room_data.schedules.labels)
            listed.append(ListedBackup(backup=backup, differs=differs, labels=labels))
        return listed

    def room_name(self, room_id: str) -> str:
        """The room's name as the controller lists it; its id if unknown."""
        room = self._rooms.get(room_id)
        return room.name if room is not None else room_id

    async def _async_backup(
        self,
        schedules: RoomSchedules,
        reason: BackupReason,
        schedule_id: str | None = None,
    ) -> None:
        backup = Backup(
            room_id=schedules.room_id,
            created=dt_util.utcnow(),
            reason=reason,
            schedules=schedules,
            schedule_id=schedule_id,
        )
        file_name = await self.hass.async_add_executor_job(self.backups.save, backup)
        _LOGGER.debug("Backed up room %s to %s", schedules.room_id, file_name)

    async def async_refresh_room(self, room_id: str) -> RoomData | None:
        """Re-read one room right after a write and push it to the entities.

        Returns the new room data (None if the room has no schedules any
        more). Errors of the client are raised to the caller.
        """
        room = self._rooms.get(room_id)
        if room is None:
            raise KeyError(room_id)
        return self._async_set_room(room_id, await self._async_read_room(room))

    async def _async_read_back(
        self, room_id: str, written: RoomSchedules
    ) -> RoomData | None:
        """Re-read a room after a write; if that fails, go on with ``written``.

        The controller has taken the write by now, so a failing re-read is no
        failure of the call: reporting one would make a card or an automation
        repeat a write that is already done. The entities get the schedules as
        written, with climate state and temperature as last known, and the
        update is caught up on in the background.
        """
        try:
            return await self.async_refresh_room(room_id)
        except BoschShcError as err:
            _LOGGER.warning(
                "Room %s was written, but reading it back failed; "
                "showing the written state until the next update: %s",
                room_id,
                err,
            )
        room_data = self._async_set_room(
            room_id, self._room_as_written(room_id, written)
        )
        self.config_entry.async_create_background_task(
            self.hass,
            self.async_request_refresh(),
            name=f"{DOMAIN} refresh after reading back room {room_id} failed",
        )
        return room_data

    def _room_as_written(self, room_id: str, written: RoomSchedules) -> RoomData | None:
        """The room with ``written`` schedules; the rest as last known."""
        if not written.schedules:
            return None
        last_known = (self.data or {}).get(room_id)
        return RoomData(
            room=self._rooms[room_id],
            schedules=written,
            climate=last_known.climate if last_known is not None else None,
            temperature=last_known.temperature if last_known is not None else None,
        )

    @callback
    def _async_set_room(
        self, room_id: str, room_data: RoomData | None
    ) -> RoomData | None:
        """Push one room to the entities, the other rooms as they are."""
        self._room_versions[room_id] = self._room_versions.get(room_id, 0) + 1
        data = dict(self.data or {})
        if room_data is None:
            data.pop(room_id, None)
        else:
            data[room_id] = room_data
        self.async_set_updated_data(data)
        return room_data

    async def _async_get_rooms(self) -> list[Room]:
        now = dt_util.utcnow()
        if (
            self._rooms_read_at is None
            or now - self._rooms_read_at >= ROOMS_REFRESH_INTERVAL
        ):
            rooms = await self.client.get_rooms()
            self._rooms = {room.id: room for room in rooms}
            self._rooms_read_at = now
            if self._rooms:
                self._listed_room_ids = set(self._rooms)
                self._async_sync_room_devices()
        return list(self._rooms.values())

    @property
    def listed_room_ids(self) -> set[str]:
        """Rooms the controller listed last, with or without schedules.

        An empty room list is taken for a hiccup of the controller rather
        than a home without rooms, and does not count.
        """
        return self._listed_room_ids

    @callback
    def _async_sync_room_devices(self) -> None:
        """Bring the room devices in line with the controller's room list.

        A room no longer listed loses its device, and with it its entities.
        A renamed room gives its device the new name; a name the user set
        stays, Home Assistant shows that one.
        """
        registry = dr.async_get(self.hass)
        prefix = f"{self.config_entry.unique_id}_"
        for device in dr.async_entries_for_config_entry(
            registry, self.config_entry.entry_id
        ):
            room_id = _room_id_of(device, prefix)
            if room_id is None:
                continue
            room = self._rooms.get(room_id)
            if room is None:
                _LOGGER.info(
                    "Room %s is no longer on the controller, removing its device",
                    room_id,
                )
                registry.async_remove_device(device.id)
            elif device.name != room.name:
                registry.async_update_device(device.id, name=room.name)

    async def _async_read_room_or_keep(self, room: Room) -> RoomData | None:
        """Read a room; on a room-specific error keep its last known data.

        Only for a few polls: after ROOM_READ_FAILURES_BEFORE_UNAVAILABLE
        failures in a row the room is left out (its entities turn
        unavailable) until it can be read again.
        """
        try:
            room_data = await self._async_read_room(room)
        except BoschShcConnectionError:
            raise
        except BoschShcError as err:
            failures = self._room_failures.get(room.id, 0) + 1
            self._room_failures[room.id] = failures
            if failures == 1:
                _LOGGER.warning(
                    "Reading room %s failed, keeping its last known data: %s",
                    room.id,
                    err,
                )
            if failures < ROOM_READ_FAILURES_BEFORE_UNAVAILABLE:
                return (self.data or {}).get(room.id)
            if failures == ROOM_READ_FAILURES_BEFORE_UNAVAILABLE:
                _LOGGER.warning(
                    "Reading room %s failed %d times in a row, its entities are "
                    "unavailable until it can be read again: %s",
                    room.id,
                    failures,
                    err,
                )
            return None
        if self._room_failures.pop(room.id, 0):
            _LOGGER.info("Room %s can be read again", room.id)
        return room_data

    async def _async_read_room(self, room: Room) -> RoomData | None:
        schedules = await self.client.get_room_schedules(room.id)
        if not schedules.schedules:
            return None
        climate = await _unless_not_found(self.client.get_climate_state, room.id)
        temperature = await _unless_not_found(
            self.client.get_temperature_level, room.id
        )
        return RoomData(
            room=room, schedules=schedules, climate=climate, temperature=temperature
        )


async def _unless_not_found[T](
    read: Callable[[str], Awaitable[T]], room_id: str
) -> T | None:
    """Read a service of the room; None if the room does not have it (HTTP 404)."""
    try:
        return await read(room_id)
    except BoschShcResponseError as err:
        if _is_entity_not_found(err):
            return None
        raise


def room_device_identifier(controller_id: str | None, room_id: str) -> tuple[str, str]:
    """Identifier of a room's device: one device per room of a controller."""
    return (DOMAIN, f"{controller_id}_{room_id}")


def _room_id_of(device: dr.DeviceEntry, prefix: str) -> str | None:
    """The room a device of this integration stands for, if it is a room device."""
    for domain, value in device.identifiers:
        if domain == DOMAIN and value.startswith(prefix):
            return value.removeprefix(prefix)
    return None


def _after_update(
    before: RoomSchedules,
    answer: RoomSchedules | None,
    schedule_id: str,
    profiles: Profiles,
) -> RoomSchedules:
    """The room's schedules after one schedule was written successfully.

    The controller's answer if it holds the schedule, else the room as read
    ``before`` the write with the written ``profiles``.
    """
    if answer is not None and answer.get(schedule_id) is not None:
        return answer
    return replace(
        before,
        schedules=tuple(
            schedule.with_profiles(profiles) if schedule.id == schedule_id else schedule
            for schedule in before.schedules
        ),
    )


def _log_restore(
    room_id: str,
    backup: Backup,
    plan: RestorePlan,
    labels: Mapping[str, str],
    restored: list[str],
) -> None:
    for skipped in plan.skipped:
        if skipped.reason is not SkipReason.UNCHANGED:
            _LOGGER.info(
                "Restore of room %s skips schedule %s (%s) %s",
                room_id,
                labels.get(skipped.schedule_id, skipped.schedule_id),
                skipped.reason,
                skipped.detail or "",
            )
    _LOGGER.info(
        "Restored %d of %d schedule(s) of room %s from %s",
        len(restored),
        len(plan.steps),
        room_id,
        backup.file_name,
    )


def _require_schedule(schedules: RoomSchedules, schedule_id: str) -> Schedule:
    schedule = schedules.get(schedule_id)
    if schedule is None:
        raise ScheduleNotFoundError(
            f"Room {schedules.room_id} has no schedule {schedule_id}"
        )
    return schedule


def _is_entity_not_found(err: BoschShcResponseError) -> bool:
    """Whether the room simply has no climate service (not a failure)."""
    return err.status == HTTP_NOT_FOUND and err.error_code == ERROR_ENTITY_NOT_FOUND
