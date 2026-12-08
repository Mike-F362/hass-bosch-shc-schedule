"""Polls rooms, heating schedules and climate state of the controller."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    BoschShcConnectionError,
    BoschShcError,
    BoschShcResponseError,
    BoschShcScheduleClient,
)
from .const import (
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    ERROR_ENTITY_NOT_FOUND,
    HTTP_NOT_FOUND,
    ROOMS_REFRESH_INTERVAL,
)
from .models import ClimateState, Room, RoomSchedules

_LOGGER = logging.getLogger(__name__)

type BoschShcScheduleConfigEntry = ConfigEntry[BoschShcScheduleCoordinator]


@dataclass(frozen=True, slots=True)
class RoomData:
    """Everything known about one room with heating schedules."""

    room: Room
    schedules: RoomSchedules
    climate: ClimateState | None
    """None if the room has no climate service (HTTP 404) or it failed."""


type RoomDataById = dict[str, RoomData]


class BoschShcScheduleCoordinator(DataUpdateCoordinator[RoomDataById]):
    """Reads every room every few minutes; rooms without schedules are left out.

    A room that fails keeps its last known data, so one broken room does not
    make the others unavailable. An unreachable controller fails the update.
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
        self._failing_rooms: set[str] = set()
        self._write_lock = asyncio.Lock()

    async def _async_update_data(self) -> RoomDataById:
        try:
            rooms = await self._async_get_rooms()
            data: RoomDataById = {}
            for room in rooms:
                room_data = await self._async_read_room_or_keep(room)
                if room_data is not None:
                    data[room.id] = room_data
        except BoschShcError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        return data

    async def async_activate_schedule(self, room_id: str, schedule_id: str) -> None:
        """Make a schedule active, then re-read the room.

        Writes are serialized so two calls cannot interleave on the controller.
        """
        async with self._write_lock:
            await self.client.activate_schedule(room_id, schedule_id)
        await self.async_refresh_room(room_id)

    async def async_refresh_room(self, room_id: str) -> RoomData | None:
        """Re-read one room right after a write and push it to the entities.

        Returns the new room data (None if the room has no schedules any
        more). Errors of the client are raised to the caller.
        """
        room = self._rooms.get(room_id)
        if room is None:
            raise KeyError(room_id)
        room_data = await self._async_read_room(room)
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
        return list(self._rooms.values())

    async def _async_read_room_or_keep(self, room: Room) -> RoomData | None:
        """Read a room; on a room-specific error keep its last known data."""
        try:
            room_data = await self._async_read_room(room)
        except BoschShcConnectionError:
            raise
        except BoschShcError as err:
            if room.id not in self._failing_rooms:
                self._failing_rooms.add(room.id)
                _LOGGER.warning(
                    "Reading room %s failed, keeping its last known data: %s",
                    room.id,
                    err,
                )
            return (self.data or {}).get(room.id)
        if room.id in self._failing_rooms:
            self._failing_rooms.discard(room.id)
            _LOGGER.info("Room %s can be read again", room.id)
        return room_data

    async def _async_read_room(self, room: Room) -> RoomData | None:
        schedules = await self.client.get_room_schedules(room.id)
        if not schedules.schedules:
            return None
        climate = await self._async_get_climate(room.id)
        return RoomData(room=room, schedules=schedules, climate=climate)

    async def _async_get_climate(self, room_id: str) -> ClimateState | None:
        try:
            return await self.client.get_climate_state(room_id)
        except BoschShcResponseError as err:
            if _is_entity_not_found(err):
                return None
            raise


def _is_entity_not_found(err: BoschShcResponseError) -> bool:
    """Whether the room simply has no climate service (not a failure)."""
    return err.status == HTTP_NOT_FOUND and err.error_code == ERROR_ENTITY_NOT_FOUND
