"""Websocket API for the Lovelace card.

The plans go through here rather than through entity attributes, so they
never end up in the recorder. Contract (shared with ``frontend/``):

* ``bosch_shc_schedule/rooms`` -> ``[room]``
* ``bosch_shc_schedule/update`` ``{room_id, schedule_id, profiles,
  expected_profiles?}`` -> ``room`` (admin only)
* ``bosch_shc_schedule/activate`` ``{room_id, schedule_id}`` -> ``room``
  (admin only)

``room`` is ``{room_id, name, active_schedule_id, has_free_slots,
next_change, setpoint_temperature, current_temperature, schedules}``
(temperatures ``null`` when unknown); ``null`` if the room has no schedules
any more.
Errors carry a ``code`` (see ``write_support``) and a readable ``message``.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
import voluptuous as vol

from .changes import profiles_from_ws_unchecked, replace_profiles
from .const import DOMAIN
from .coordinator import RoomData
from .models import profiles_from_ws
from .write_support import coordinator_for_room, loaded_coordinators, translated_errors

ATTR_ROOM_ID = "room_id"
ATTR_SCHEDULE_ID = "schedule_id"
ATTR_PROFILES = "profiles"
ATTR_EXPECTED_PROFILES = "expected_profiles"


@callback
def async_register_websocket_commands(hass: HomeAssistant) -> None:
    """Register the commands (once per Home Assistant run)."""
    websocket_api.async_register_command(hass, ws_rooms)
    websocket_api.async_register_command(hass, ws_update)
    websocket_api.async_register_command(hass, ws_activate)


def room_to_ws(room_data: RoomData | None) -> dict[str, Any] | None:
    """Return a room in the shape the card expects."""
    if room_data is None:
        return None
    schedules = room_data.schedules
    labels = schedules.labels
    climate = room_data.climate
    next_change = climate.next_change if climate is not None else None
    temperature = room_data.temperature
    return {
        "room_id": room_data.room.id,
        "name": room_data.room.name,
        "active_schedule_id": schedules.active_schedule_id,
        "has_free_slots": schedules.has_free_slots,
        "next_change": next_change.to_ws() if next_change is not None else None,
        "setpoint_temperature": (
            climate.setpoint_temperature if climate is not None else None
        ),
        "current_temperature": (
            temperature.temperature if temperature is not None else None
        ),
        "schedules": [
            schedule.to_ws(labels[schedule.id]) for schedule in schedules.schedules
        ],
    }


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/rooms"})
@callback
def ws_rooms(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return all rooms with schedules, as last read by the coordinator."""
    try:
        coordinators = loaded_coordinators(hass)
    except HomeAssistantError as err:
        _send_error(connection, msg, err)
        return
    connection.send_result(
        msg["id"],
        [
            room_to_ws(room_data)
            for coordinator in coordinators
            for room_data in coordinator.data.values()
        ],
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/update",
        vol.Required(ATTR_ROOM_ID): str,
        vol.Required(ATTR_SCHEDULE_ID): str,
        vol.Required(ATTR_PROFILES): dict,
        vol.Optional(ATTR_EXPECTED_PROFILES): dict,
    }
)
@websocket_api.async_response
async def ws_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Write a schedule's profiles and return the re-read room.

    With ``expected_profiles`` (the state the editor loaded), the write is
    refused if the controller holds something else by now.
    """
    try:
        with translated_errors():
            profiles = profiles_from_ws(msg[ATTR_PROFILES])
            expected = (
                profiles_from_ws_unchecked(msg[ATTR_EXPECTED_PROFILES])
                if ATTR_EXPECTED_PROFILES in msg
                else None
            )
            coordinator = coordinator_for_room(hass, msg[ATTR_ROOM_ID])
            room_data = await coordinator.async_update_schedule(
                msg[ATTR_ROOM_ID],
                msg[ATTR_SCHEDULE_ID],
                replace_profiles(profiles, expected),
            )
    except HomeAssistantError as err:
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], room_to_ws(room_data))


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/activate",
        vol.Required(ATTR_ROOM_ID): str,
        vol.Required(ATTR_SCHEDULE_ID): str,
    }
)
@websocket_api.async_response
async def ws_activate(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Make a schedule the active one and return the re-read room."""
    try:
        with translated_errors():
            coordinator = coordinator_for_room(hass, msg[ATTR_ROOM_ID])
            room_data = await coordinator.async_activate_schedule(
                msg[ATTR_ROOM_ID], msg[ATTR_SCHEDULE_ID]
            )
    except HomeAssistantError as err:
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], room_to_ws(room_data))


def _send_error(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    err: HomeAssistantError,
) -> None:
    """Send the error with its translation key as code and its message."""
    connection.send_error(
        msg["id"],
        err.translation_key or websocket_api.ERR_HOME_ASSISTANT_ERROR,
        str(err),
        translation_key=err.translation_key,
        translation_domain=err.translation_domain,
        translation_placeholders=err.translation_placeholders,
    )
