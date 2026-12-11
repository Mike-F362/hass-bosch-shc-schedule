"""Websocket API for the Lovelace card.

The plans go through here rather than through entity attributes, so they
never end up in the recorder. Contract (shared with ``frontend/``):

* ``bosch_shc_schedule/rooms`` -> ``[room]``
* ``bosch_shc_schedule/update`` ``{room_id, schedule_id, profiles,
  expected_profiles?}`` -> ``room`` (admin only)
* ``bosch_shc_schedule/activate`` ``{room_id, schedule_id}`` -> ``room``
  (admin only)

``room`` is ``{room_id, name, active_schedule_id, has_free_slots,
next_change, setpoint_temperature, current_temperature, climate_entity_id,
schedules}`` (temperatures ``null`` when unknown; ``climate_entity_id`` is the
room's thermostat entity from ``bosch_shc``, ``null`` if there is none);
``null`` if the room has no schedules any more.
Errors carry a ``code`` (see ``write_support``) and a readable ``message``.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
import voluptuous as vol

from .changes import profiles_from_ws_unchecked, replace_profiles
from .const import BOSCH_SHC_DOMAIN, DOMAIN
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


def room_climate_entity_id(hass: HomeAssistant, room_id: str) -> str | None:
    """Return the climate entity bosch_shc created for a room, if any.

    bosch_shc registers one device per room, identified by the controller's
    ``roomClimateControl_<room_id>``; its enabled climate entity is the room's
    thermostat.
    """
    identifier = (BOSCH_SHC_DOMAIN, f"roomClimateControl_{room_id}")
    devices = dr.async_get(hass)
    entities = er.async_get(hass)
    # Looked up per bosch_shc config entry: identifiers are only unique
    # within one entry.
    for config_entry in hass.config_entries.async_entries(BOSCH_SHC_DOMAIN):
        for device in dr.async_entries_for_config_entry(devices, config_entry.entry_id):
            if identifier not in device.identifiers:
                continue
            for entry in er.async_entries_for_device(entities, device.id):
                if entry.domain == "climate" and entry.disabled_by is None:
                    return entry.entity_id
    return None


def room_to_ws(
    room_data: RoomData | None, climate_entity_id: str | None = None
) -> dict[str, Any] | None:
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
        "climate_entity_id": climate_entity_id,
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
            room_to_ws(room_data, room_climate_entity_id(hass, room_data.room.id))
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
    connection.send_result(
        msg["id"],
        room_to_ws(room_data, room_climate_entity_id(hass, msg[ATTR_ROOM_ID])),
    )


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
    connection.send_result(
        msg["id"],
        room_to_ws(room_data, room_climate_entity_id(hass, msg[ATTR_ROOM_ID])),
    )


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
