"""Actions: set switch points, restore and list backups (admin only).

A room is targeted by one of its entities (select or sensor, or a device or
area holding them) or by its room id. Registered once per Home Assistant run
in ``async_setup``, so they exist even while no entry is loaded and then
explain that instead of being unknown.
"""

from __future__ import annotations

from collections.abc import Mapping

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_AREA_ID,
    ATTR_DEVICE_ID,
    ATTR_ENTITY_ID,
    ATTR_FLOOR_ID,
    ATTR_LABEL_ID,
)
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import (
    async_extract_entity_ids,
    async_register_admin_service,
)
import voluptuous as vol

from .changes import (
    PartlyWrittenError,
    replace_days,
    switch_points_from_service,
)
from .const import DOMAIN
from .coordinator import BoschShcScheduleCoordinator, ListedBackup, RestoreResult
from .models import DAYS
from .write_support import (
    ERROR_SCHEDULE_NOT_FOUND,
    WRITE_ERRORS,
    coordinator_for_room,
    loaded_coordinators,
    translated_errors,
)

SERVICE_SET_SWITCH_POINTS = "set_switch_points"
SERVICE_RESTORE_BACKUP = "restore_backup"
SERVICE_LIST_BACKUPS = "list_backups"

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

LIST_BACKUPS_SCHEMA = vol.Schema(_ROOM_TARGET)

_TARGET_KEYS = (
    ATTR_ENTITY_ID,
    ATTR_DEVICE_ID,
    ATTR_AREA_ID,
    ATTR_FLOOR_ID,
    ATTR_LABEL_ID,
    ATTR_ROOM_ID,
)


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the actions (once per Home Assistant run)."""

    async def set_switch_points(call: ServiceCall) -> None:
        await _async_set_switch_points(hass, call)

    async def restore_backup(call: ServiceCall) -> ServiceResponse:
        return await _async_restore_backup(hass, call)

    async def list_backups(call: ServiceCall) -> ServiceResponse:
        return await _async_list_backups(hass, call)

    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SET_SWITCH_POINTS,
        set_switch_points,
        SET_SWITCH_POINTS_SCHEMA,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_RESTORE_BACKUP,
        restore_backup,
        RESTORE_BACKUP_SCHEMA,
        SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_LIST_BACKUPS,
        list_backups,
        LIST_BACKUPS_SCHEMA,
        SupportsResponse.ONLY,
    )


async def _async_set_switch_points(hass: HomeAssistant, call: ServiceCall) -> None:
    """Give the chosen days of a schedule new switch points, room by room.

    Every room is checked (schedule label known) before the first write.
    There is no rollback: if a room fails after others were written, the
    error names the rooms already written.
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
    written: list[str] = []
    with translated_errors():
        for coordinator, room_id, schedule_id in writes:
            try:
                await coordinator.async_update_schedule(room_id, schedule_id, change)
            except WRITE_ERRORS as err:
                if written:
                    raise PartlyWrittenError(written, err) from err
                raise
            written.append(coordinator.room_name(room_id))


async def _async_restore_backup(
    hass: HomeAssistant, call: ServiceCall
) -> ServiceResponse:
    """Write back a backup of one room (the newest differing if no file is named).

    Answers, if asked, with the file and the schedules restored and skipped.
    """
    rooms = await _async_target_rooms(hass, call)
    if len(rooms) != 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key=ERROR_ONE_ROOM_ONLY
        )
    coordinator, room_id = rooms[0]
    with translated_errors():
        result = await coordinator.async_restore_backup(
            room_id, call.data.get(ATTR_FILE)
        )
    return _restore_response(result) if call.return_response else None


async def _async_list_backups(
    hass: HomeAssistant, call: ServiceCall
) -> ServiceResponse:
    """The backups of the targeted rooms (all rooms without a target)."""
    if any(call.data.get(key) for key in _TARGET_KEYS):
        rooms = await _async_target_rooms(hass, call)
    else:
        rooms = [
            (coordinator, room_id)
            for coordinator in loaded_coordinators(hass)
            for room_id in coordinator.data
        ]
    listed = []
    for coordinator, room_id in rooms:
        with translated_errors():
            backups = await coordinator.async_list_backups(room_id)
        listed.append(
            {
                "room_id": room_id,
                "name": coordinator.room_name(room_id),
                "backups": [_listed_backup(item) for item in backups],
            }
        )
    return {"rooms": listed}


def _listed_backup(item: ListedBackup) -> dict[str, str | bool | None]:
    backup = item.backup
    return {
        "file": backup.file_name,
        "created": backup.created.isoformat(),
        "reason": str(backup.reason),
        "schedule_id": backup.schedule_id,
        "schedule": _label(item.labels, backup.schedule_id),
        "differs": item.differs,
    }


def _restore_response(result: RestoreResult) -> ServiceResponse:
    labels = result.labels
    return {
        "file": result.backup.file_name,
        "restored": [
            {"schedule_id": step.schedule.id, "schedule": labels[step.schedule.id]}
            for step in result.plan.steps
        ],
        "skipped": [
            {
                "schedule_id": skipped.schedule_id,
                "schedule": _label(labels, skipped.schedule_id),
                "reason": str(skipped.reason),
                "error": skipped.detail,
            }
            for skipped in result.plan.skipped
        ],
    }


def _label(labels: Mapping[str, str], schedule_id: str | None) -> str | None:
    return labels.get(schedule_id) if schedule_id is not None else None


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
