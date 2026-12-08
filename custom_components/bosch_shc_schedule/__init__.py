"""Heating schedules of the Bosch Smart Home Controller."""

from __future__ import annotations

from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .connection import (
    CertificateError,
    ConnectionSettings,
    async_create_client,
    bosch_shc_entry_id,
    resolve_settings,
)
from .const import DOMAIN
from .coordinator import BoschShcScheduleConfigEntry, BoschShcScheduleCoordinator

PLATFORMS: list[Platform] = [Platform.SELECT, Platform.SENSOR]


async def async_setup_entry(
    hass: HomeAssistant, entry: BoschShcScheduleConfigEntry
) -> bool:
    """Connect to the controller and set up the room entities."""
    settings = resolve_settings(hass, entry)
    try:
        client = await async_create_client(hass, settings)
    except CertificateError as err:
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="invalid_certificate",
            translation_placeholders={"error": str(err)},
        ) from err
    except ValueError as err:
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="invalid_host",
            translation_placeholders={"host": settings.host},
        ) from err

    coordinator = BoschShcScheduleCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    _async_follow_bosch_shc_entry(hass, entry, settings)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: BoschShcScheduleConfigEntry
) -> bool:
    """Unload the platforms; listeners go with ``entry.async_on_unload``."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


@callback
def _async_follow_bosch_shc_entry(
    hass: HomeAssistant, entry: ConfigEntry, settings: ConnectionSettings
) -> None:
    """Reload when the followed bosch_shc entry changes host or certificate.

    The signal also fires for state changes (e.g. bosch_shc reloading), so the
    connection settings are compared and only a real change reloads.
    """
    source_id = bosch_shc_entry_id(entry)
    if source_id is None:
        return

    @callback
    def _async_entry_changed(change: ConfigEntryChange, changed: ConfigEntry) -> None:
        if changed.entry_id != source_id:
            return
        if change is ConfigEntryChange.REMOVED or _settings_changed(changed, settings):
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, SIGNAL_CONFIG_ENTRY_CHANGED, _async_entry_changed
        )
    )


def _settings_changed(source: ConfigEntry, settings: ConnectionSettings) -> bool:
    try:
        return ConnectionSettings.from_data(source.data) != settings
    except KeyError:
        return True
