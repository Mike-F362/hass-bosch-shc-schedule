"""Select entity per room: the active heating schedule."""

from __future__ import annotations

from homeassistant.components.select import DOMAIN as SELECT_DOMAIN
from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import BoschShcError
from .backup import BackupError
from .changes import ScheduleNotFoundError
from .const import DOMAIN
from .coordinator import BoschShcScheduleConfigEntry, BoschShcScheduleCoordinator
from .entity import (
    BoschShcScheduleEntity,
    active_schedule_label,
    async_add_room_entities,
)

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BoschShcScheduleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one schedule select per room with schedules."""
    async_add_room_entities(entry, async_add_entities, HeatingScheduleSelect)


class HeatingScheduleSelect(BoschShcScheduleEntity, SelectEntity):
    """Shows and switches the active weekly plan of a room.

    Options are the plans' labels (unique, unnamed plans get "Plan <id>").
    """

    def __init__(self, coordinator: BoschShcScheduleCoordinator, room_id: str) -> None:
        super().__init__(coordinator, room_id, SELECT_DOMAIN, "heating_schedule")

    @property
    def options(self) -> list[str]:
        """Labels of all plans of the room: named, unnamed, then "System".

        Empty while the room has no schedules or cannot be read.
        """
        room_data = self.room_data
        return room_data.schedules.sorted_labels if room_data is not None else []

    @property
    def current_option(self) -> str | None:
        """Label of the active plan, None if the controller names none."""
        room_data = self.room_data
        if room_data is None:
            return None
        return active_schedule_label(room_data.schedules)

    async def async_select_option(self, option: str) -> None:
        """Activate the plan, then re-read the room."""
        room_data = self.room_data
        schedule = (
            room_data.schedules.schedule_by_label(option)
            if room_data is not None
            else None
        )
        if schedule is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_schedule",
                translation_placeholders={"option": option},
            )
        try:
            await self.coordinator.async_activate_schedule(self.room_id, schedule.id)
        except (BoschShcError, BackupError, ScheduleNotFoundError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="activate_failed",
                translation_placeholders={"option": option, "error": str(err)},
            ) from err
