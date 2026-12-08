"""Sensor per room: when the setpoint changes next.

Attributes stay small on purpose: the full plans go through the websocket API,
never into the recorder.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    DOMAIN as SENSOR_DOMAIN,
)
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BoschShcScheduleConfigEntry, BoschShcScheduleCoordinator
from .entity import (
    BoschShcScheduleEntity,
    active_schedule_label,
    async_add_room_entities,
)

PARALLEL_UPDATES = 0

ATTR_NEXT_TEMPERATURE = "next_temperature"
ATTR_ACTIVE_SCHEDULE = "active_schedule"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BoschShcScheduleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one next-change sensor per room with schedules."""
    async_add_room_entities(entry, async_add_entities, HeatingNextChangeSensor)


class HeatingNextChangeSensor(BoschShcScheduleEntity, SensorEntity):
    """Time of the next setpoint change announced by the controller.

    Unknown while the controller announces none, e.g. with a window open.
    """

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: BoschShcScheduleCoordinator, room_id: str) -> None:
        super().__init__(coordinator, room_id, SENSOR_DOMAIN, "heating_next_change")

    @property
    def native_value(self) -> datetime | None:
        """Time of the next change."""
        climate = self.room_data.climate
        if climate is None or climate.next_change is None:
            return None
        return climate.next_change.time

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Next setpoint and the label of the active plan."""
        climate = self.room_data.climate
        next_change = climate.next_change if climate is not None else None
        return {
            ATTR_NEXT_TEMPERATURE: (
                next_change.temperature if next_change is not None else None
            ),
            ATTR_ACTIVE_SCHEDULE: active_schedule_label(self.room_data.schedules),
        }
