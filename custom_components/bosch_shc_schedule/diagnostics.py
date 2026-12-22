"""Diagnostics of a config entry, for bug reports in public issues.

Built from what may be shown, not by redacting what is stored: host,
controller ID (its MAC address), certificate paths, room and plan names, plan
IDs, switch times and temperatures never get into the result. Error texts can
quote host and names, so only the kind of an error is given.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .api import BoschShcResponseError
from .connection import bosch_shc_entry_id
from .const import API_VERSION
from .coordinator import (
    BoschShcScheduleConfigEntry,
    BoschShcScheduleCoordinator,
    RoomData,
)
from .models import (
    DAYS,
    SCHEDULE_TYPE_CUSTOM,
    SCHEDULE_TYPE_SYSTEM,
    Schedule,
    ScheduleValidationError,
    validate_profiles,
)

SETUP_FOLLOWS_BOSCH_SHC = "follows_bosch_shc"
SETUP_MANUAL = "manual"

_KNOWN_SCHEDULE_TYPES = (None, SCHEDULE_TYPE_CUSTOM, SCHEDULE_TYPE_SYSTEM)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: BoschShcScheduleConfigEntry
) -> dict[str, Any]:
    """Return how the entry is set up and the shape of its rooms and plans."""
    follows = bosch_shc_entry_id(entry) is not None
    result: dict[str, Any] = {
        "setup": SETUP_FOLLOWS_BOSCH_SHC if follows else SETUP_MANUAL,
        "api_version": API_VERSION,
        "state": entry.state.value,
        "setup_error": entry.error_reason_translation_key,
    }
    # Only a loaded entry has runtime data.
    if entry.state is ConfigEntryState.LOADED:
        result["controller"] = _controller(entry.runtime_data)
    return result


def _controller(coordinator: BoschShcScheduleCoordinator) -> dict[str, Any]:
    rooms = coordinator.data
    return {
        "last_update_success": coordinator.last_update_success,
        "last_error": _error_kind(coordinator.last_exception),
        "rooms_listed": len(coordinator.listed_room_ids),
        "rooms_with_schedules": len(rooms),
        "schedules": sum(len(room.schedules.schedules) for room in rooms.values()),
        "rooms": [_room(room) for room in rooms.values()],
    }


def _error_kind(error: BaseException | None) -> dict[str, Any] | None:
    """The class of an error and, for an HTTP error, its status; no texts."""
    if error is None:
        return None
    # The coordinator wraps the client's error into UpdateFailed.
    cause = error.__cause__ or error
    kind: dict[str, Any] = {"type": type(cause).__name__}
    if isinstance(cause, BoschShcResponseError):
        kind["http_status"] = cause.status
    return kind


def _room(room_data: RoomData) -> dict[str, Any]:
    schedules = room_data.schedules
    return {
        "has_free_slots": schedules.has_free_slots,
        "has_climate_state": room_data.climate is not None,
        "has_temperature": room_data.temperature is not None,
        "schedules": [
            _schedule(schedule, active=schedule.id == schedules.active_schedule_id)
            for schedule in schedules.schedules
        ],
    }


def _schedule(schedule: Schedule, *, active: bool) -> dict[str, Any]:
    known_type = schedule.schedule_type in _KNOWN_SCHEDULE_TYPES
    return {
        "type": schedule.schedule_type if known_type else "other",
        "active": active,
        "named": schedule.display_name is not None,
        "keeps_the_rules": _keeps_the_rules(schedule),
        "switch_points_per_day": {
            day: len(schedule.profiles[day]) for day in DAYS if day in schedule.profiles
        },
    }


def _keeps_the_rules(schedule: Schedule) -> bool:
    """Whether the plan as read could be written back (raster, limits, days)."""
    try:
        validate_profiles(schedule.profiles)
    except ScheduleValidationError:
        return False
    return True
