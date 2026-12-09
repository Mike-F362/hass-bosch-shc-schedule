"""Actions: set switch points of a schedule, restore a backup (admin only).

A room is targeted by one of its entities (select or sensor, or a device or
area holding them) or by its room id. Registered once per Home Assistant run
in ``async_setup``, so they exist even while no entry is loaded and then
explain that instead of being unknown.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import (
    async_extract_entity_ids,
    async_register_admin_service,
)
import voluptuous as vol

from .changes import replace_days, switch_points_from_service
from .const import DOMAIN
from .coordinator import BoschShcScheduleCoordinator
from .models import DAYS
from .write_support import (
    ERROR_SCHEDULE_NOT_FOUND,
    coordinator_for_room,
    translated_errors,
)

SERVICE_SET_SWITCH_POINTS = "set_switch_points"
SERVICE_RESTORE_BACKUP = "restore_backup"

ATTR_ROOM_ID = "room_id"
ATTR_SCHEDULE = "schedule"
ATTR_DAYS = "days"
ATTR_SWITCH_POINTS = "switch_points"
ATTR_TIME = "time"
ATTR_TEMPERATURE = "temperature"
ATTR_FILE = "file"

ERROR_NO_ROOM = "no_room"
ERROR_ONE_ROOM_ONLY = "one_room_only"

_ROOM_TARGET = {
    **cv.ENTITY_SERVICE_FIELDS,
    vol.Optional(ATTR_ROOM_ID): vol.All(cv.ensure_list, [cv.string]),
}

SET_SWITCH_POINTS_SCHEMA = vol.Schema(
    {
        **_ROOM_TARGET,
        vol.Required(ATTR_SCHEDULE): cv.string,
        vol.Required(ATTR_DAYS): vol.All(
            cv.ensure_list, [vol.In([day.lower() for day in DAYS])], vol.Length(min=1)
        ),
        vol.Required(ATTR_SWITCH_POINTS): vol.All(
            cv.ensure_list,
            [
                {
                    vol.Required(ATTR_TIME): cv.string,
                    vol.Required(ATTR_TEMPERATURE): vol.Coerce(float),
                }
            ],
            vol.Length(min=1),
        ),
    }
)

RESTORE_BACKUP_SCHEMA = vol.Schema({**_ROOM_TARGET, vol.Optional(ATTR_FILE): cv.string})


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the actions (once per Home Assistant run)."""

    async def set_switch_points(call: ServiceCall) -> None:
        await _async_set_switch_points(hass, call)

    async def restore_backup(call: ServiceCall) -> None:
        await _async_restore_backup(hass, call)

    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SET_SWITCH_POINTS,
        set_switch_points,
        SET_SWITCH_POINTS_SCHEMA,
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_RESTORE_BACKUP, restore_backup, RESTORE_BACKUP_SCHEMA
    )


async def _async_set_switch_points(hass: HomeAssistant, call: ServiceCall) -> None:
    """Give the chosen days of a schedule new switch points, room by room.

    Every room is checked (schedule label known) before the first write.
    """
    label = call.data[ATTR_SCHEDULE]
    with translated_errors():
        change = replace_days(
            [day.upper() for day in call.data[ATTR_DAYS]],
            switch_points_from_service(call.data[ATTR_SWITCH_POINTS]),
        )
    writes = [
        (coordinator, room_id, _schedule_id_by_label(coordinator, room_id, label))
        for coordinator, room_id in await _async_target_rooms(hass, call)
    ]
    for coordinator, room_id, schedule_id in writes:
        with translated_errors():
            await coordinator.async_update_schedule(room_id, schedule_id, change)


async def _async_restore_backup(hass: HomeAssistant, call: ServiceCall) -> None:
    """Write back a backup of one room (the newest if no file is named)."""
    rooms = await _async_target_rooms(hass, call)
    if len(rooms) != 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key=ERROR_ONE_ROOM_ONLY
        )
    coordinator, room_id = rooms[0]
    with translated_errors():
        backup = await hass.async_add_executor_job(
            coordinator.backups.load, room_id, call.data.get(ATTR_FILE)
        )
        await coordinator.async_restore_backup(backup)


def _schedule_id_by_label(
    coordinator: BoschShcScheduleCoordinator, room_id: str, label: str
) -> str:
    """Id of the schedule shown as ``label`` (as in the select entity)."""
    schedule = coordinator.data[room_id].schedules.schedule_by_label(label)
    if schedule is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key=ERROR_SCHEDULE_NOT_FOUND,
            translation_placeholders={"error": f"{room_id}: {label}"},
        )
    return schedule.id


async def _async_target_rooms(
    hass: HomeAssistant, call: ServiceCall
) -> list[tuple[BoschShcScheduleCoordinator, str]]:
    """Rooms named by the target entities and by ``room_id``, in order.

    Entities of other integrations (e.g. from an area target) are ignored.
    """
    rooms: dict[str, BoschShcScheduleCoordinator] = {}
    registry = er.async_get(hass)
    for entity_id in sorted(await async_extract_entity_ids(call)):
        if (room := _room_of_entity(hass, registry, entity_id)) is not None:
            rooms.setdefault(room[1], room[0])
    for room_id in call.data.get(ATTR_ROOM_ID, []):
        rooms.setdefault(room_id, coordinator_for_room(hass, room_id))
    if not rooms:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key=ERROR_NO_ROOM
        )
    return [(coordinator, room_id) for room_id, coordinator in rooms.items()]


def _room_of_entity(
    hass: HomeAssistant, registry: er.EntityRegistry, entity_id: str
) -> tuple[BoschShcScheduleCoordinator, str] | None:
    """The room an entity of this integration belongs to.

    Unique ids are ``<controller id>_<room id>_<key>`` (see ``entity.py``).
    """
    entity = registry.async_get(entity_id)
    if entity is None or entity.platform != DOMAIN or entity.config_entry_id is None:
        return None
    entry = hass.config_entries.async_get_entry(entity.config_entry_id)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        return None
    coordinator: BoschShcScheduleCoordinator = entry.runtime_data
    room_part = entity.unique_id.removeprefix(f"{entry.unique_id}_")
    for room_id in coordinator.data:
        if room_part.startswith(f"{room_id}_"):
            return coordinator, room_id
    return None
