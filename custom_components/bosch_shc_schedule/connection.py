"""Where the controller is and which client certificate opens it.

An entry set up from a ``bosch_shc`` entry stores only that entry's id and
reads host and certificate paths from it on every setup, so a new address in
``bosch_shc`` (the controller's DHCP address has changed before) is followed
without touching this integration.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import BoschShcScheduleClient, build_ssl_context
from .const import (
    BOSCH_SHC_DOMAIN,
    CONF_BOSCH_SHC_ENTRY_ID,
    CONF_SSL_CERTIFICATE,
    CONF_SSL_KEY,
    DOMAIN,
)


class CertificateError(Exception):
    """The client certificate or key cannot be loaded."""


@dataclass(frozen=True, slots=True)
class ConnectionSettings:
    """Host of the controller and paths of the client certificate."""

    host: str
    ssl_certificate: str
    ssl_key: str

    @classmethod
    def from_data(cls, data: Mapping[str, Any]) -> ConnectionSettings:
        """Read the settings from config entry data (ours or bosch_shc's)."""
        return cls(
            host=str(data[CONF_HOST]),
            ssl_certificate=str(data[CONF_SSL_CERTIFICATE]),
            ssl_key=str(data[CONF_SSL_KEY]),
        )


def bosch_shc_entries(hass: HomeAssistant) -> list[ConfigEntry]:
    """Return the bosch_shc entries whose connection can be borrowed."""
    return [
        entry
        for entry in hass.config_entries.async_entries(BOSCH_SHC_DOMAIN)
        if _has_connection(entry)
    ]


def _has_connection(entry: ConfigEntry) -> bool:
    return all(
        key in entry.data for key in (CONF_HOST, CONF_SSL_CERTIFICATE, CONF_SSL_KEY)
    )


def bosch_shc_entry_id(entry: ConfigEntry) -> str | None:
    """Return the id of the bosch_shc entry ``entry`` follows, if any."""
    source_id = entry.data.get(CONF_BOSCH_SHC_ENTRY_ID)
    return source_id if isinstance(source_id, str) else None


def resolve_settings(hass: HomeAssistant, entry: ConfigEntry) -> ConnectionSettings:
    """Return the current connection settings of ``entry``.

    Raises ConfigEntryError when the followed bosch_shc entry is gone: retrying
    cannot help, the user has to set the integration up again.
    """
    source_id = bosch_shc_entry_id(entry)
    if source_id is None:
        return ConnectionSettings.from_data(entry.data)
    source = hass.config_entries.async_get_entry(source_id)
    if (
        source is None
        or source.domain != BOSCH_SHC_DOMAIN
        or not _has_connection(source)
    ):
        raise ConfigEntryError(
            translation_domain=DOMAIN, translation_key="bosch_shc_entry_missing"
        )
    return ConnectionSettings.from_data(source.data)


async def async_create_client(
    hass: HomeAssistant, settings: ConnectionSettings
) -> BoschShcScheduleClient:
    """Load the certificate (in the executor) and build the API client.

    Raises CertificateError if the certificate or key cannot be loaded and
    ValueError if the host is malformed.
    """
    try:
        ssl_context = await hass.async_add_executor_job(
            build_ssl_context, settings.ssl_certificate, settings.ssl_key
        )
    except OSError as err:  # ssl.SSLError is an OSError, too
        raise CertificateError(str(err)) from err
    return BoschShcScheduleClient(
        async_get_clientsession(hass), settings.host, ssl_context=ssl_context
    )
