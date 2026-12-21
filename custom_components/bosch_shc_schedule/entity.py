"""Base entity: one device per room, entities keyed by the room id."""

from __future__ import annotations

from collections.abc import Callable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import (
    BoschShcScheduleConfigEntry,
    BoschShcScheduleCoordinator,
    RoomData,
    room_device_identifier,
)
from .models import RoomSchedules

MANUFACTURER = "Bosch"


def active_schedule_label(schedules: RoomSchedules) -> str | None:
    """Label of the active plan, None if the controller names none."""
    if schedules.active_schedule_id is None:
        return None
    return schedules.labels.get(schedules.active_schedule_id)


class BoschShcScheduleEntity(CoordinatorEntity[BoschShcScheduleCoordinator]):
    """An entity of one room.

    The entity_id is built from the controller's room id (``hz_<n>``), not
    from the room name: it is English, stable when the room is renamed in the
    Bosch app and the same key the websocket API and the card use. The
    friendly name still shows the room name (device name).
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BoschShcScheduleCoordinator,
        room_id: str,
        platform_domain: str,
        key: str,
    ) -> None:
        super().__init__(coordinator)
        self.room_id = room_id
        controller_id = coordinator.config_entry.unique_id
        room_name = coordinator.data[room_id].room.name
        self.entity_id = f"{platform_domain}.{room_id}_{key}"
        self._attr_translation_key = key
        self._attr_unique_id = f"{controller_id}_{room_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={room_device_identifier(controller_id, room_id)},
            name=room_name,
            manufacturer=MANUFACTURER,
            # Only taken when the device is created: an area chosen later stays.
            suggested_area=room_name,
        )

    @property
    def available(self) -> bool:
        """Unavailable if the controller is unreachable or the room vanished."""
        return super().available and self.room_data is not None

    @property
    def room_data(self) -> RoomData | None:
        """The room as last read, None while it has no schedules or cannot be read.

        Home Assistant asks for capability attributes (the options of a
        select) before it checks ``available``, so this must not raise.
        """
        return self.coordinator.data.get(self.room_id)


@callback
def async_add_room_entities(
    entry: BoschShcScheduleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    entity_factory: Callable[[BoschShcScheduleCoordinator, str], Entity],
) -> None:
    """Add an entity per room now and for rooms that get schedules later.

    A room the controller no longer lists loses its device and entities (see
    the coordinator) and is forgotten here, so it gets new entities should it
    come back.
    """
    coordinator = entry.runtime_data
    known_rooms: set[str] = set()

    @callback
    def _async_add_new_rooms() -> None:
        known_rooms.intersection_update(coordinator.listed_room_ids)
        new_rooms = sorted(coordinator.data.keys() - known_rooms)
        if not new_rooms:
            return
        known_rooms.update(new_rooms)
        async_add_entities(
            entity_factory(coordinator, room_id) for room_id in new_rooms
        )

    _async_add_new_rooms()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_rooms))
