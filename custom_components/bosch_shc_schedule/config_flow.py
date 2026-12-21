"""Config flow: borrow the connection of a bosch_shc entry, or enter it."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_HOST
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
)
import voluptuous as vol

from .api import BoschShcError
from .connection import (
    CertificateError,
    ConnectionSettings,
    async_create_client,
    bosch_shc_entries,
)
from .const import CONF_BOSCH_SHC_ENTRY_ID, CONF_SSL_CERTIFICATE, CONF_SSL_KEY, DOMAIN

_LOGGER = logging.getLogger(__name__)

STEP_BOSCH_SHC = "bosch_shc"
STEP_MANUAL = "manual"

MANUAL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): TextSelector(),
        vol.Required(CONF_SSL_CERTIFICATE): TextSelector(),
        vol.Required(CONF_SSL_KEY): TextSelector(),
    }
)


class ConnectionValidationError(Exception):
    """Validation failed; ``reason`` is the translation key of the form error."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class BoschShcScheduleConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one entry per controller.

    The unique id is the controller's MAC address as the controller reports
    it - the value bosch_shc uses as its unique id, too.

    Reconfiguring runs the same two steps; it may switch between following a
    bosch_shc entry and a manual connection, but not to another controller.
    """

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer the bosch_shc entries if there are any, else ask manually."""
        return await self._async_choose_source("user")

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change host and certificate, or where they come from."""
        return await self._async_choose_source("reconfigure")

    async def _async_choose_source(self, step_id: str) -> ConfigFlowResult:
        if bosch_shc_entries(self.hass):
            return self.async_show_menu(
                step_id=step_id, menu_options=[STEP_BOSCH_SHC, STEP_MANUAL]
            )
        return await self.async_step_manual()

    async def async_step_bosch_shc(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Follow an existing bosch_shc entry (host and certificate)."""
        sources = {entry.entry_id: entry for entry in bosch_shc_entries(self.hass)}
        errors: dict[str, str] = {}
        if user_input is not None:
            source = sources.get(user_input[CONF_BOSCH_SHC_ENTRY_ID])
            if source is None:
                errors["base"] = "bosch_shc_entry_missing"
            else:
                try:
                    controller_id = await self._async_validate(
                        ConnectionSettings.from_data(source.data)
                    )
                except ConnectionValidationError as err:
                    errors["base"] = err.reason
                else:
                    return await self._async_finish(
                        controller_id,
                        title=source.title,
                        data={CONF_BOSCH_SHC_ENTRY_ID: source.entry_id},
                    )

        options = [
            SelectOptionDict(value=entry_id, label=entry.title)
            for entry_id, entry in sources.items()
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_BOSCH_SHC_ENTRY_ID): SelectSelector(
                    SelectSelectorConfig(options=options)
                )
            }
        )
        return self.async_show_form(
            step_id=STEP_BOSCH_SHC,
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self._stored_data()
            ),
            errors=errors,
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Enter host and certificate paths (relative to the config folder)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            settings = ConnectionSettings(
                host=user_input[CONF_HOST].strip(),
                ssl_certificate=self.hass.config.path(
                    user_input[CONF_SSL_CERTIFICATE].strip()
                ),
                ssl_key=self.hass.config.path(user_input[CONF_SSL_KEY].strip()),
            )
            try:
                controller_id = await self._async_validate(settings)
            except ConnectionValidationError as err:
                errors["base"] = err.reason
            else:
                return await self._async_finish(
                    controller_id,
                    title=settings.host,
                    data={
                        CONF_HOST: settings.host,
                        CONF_SSL_CERTIFICATE: settings.ssl_certificate,
                        CONF_SSL_KEY: settings.ssl_key,
                    },
                )

        return self.async_show_form(
            step_id=STEP_MANUAL,
            data_schema=self.add_suggested_values_to_schema(
                MANUAL_SCHEMA, user_input or self._stored_data()
            ),
            errors=errors,
        )

    def _stored_data(self) -> dict[str, Any]:
        """The data of the entry being reconfigured, to pre-fill the forms."""
        if self.source != SOURCE_RECONFIGURE:
            return {}
        return dict(self._get_reconfigure_entry().data)

    async def _async_finish(
        self, controller_id: str, *, title: str, data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Create the entry, or replace the data of the reconfigured one.

        A reconfigured entry gets the new title only while its title is still
        the host it was set up with; a title the user chose is kept.
        """
        await self.async_set_unique_id(controller_id)
        if self.source != SOURCE_RECONFIGURE:
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=title, data=data)
        self._abort_if_unique_id_mismatch()
        entry = self._get_reconfigure_entry()
        if entry.title != entry.data.get(CONF_HOST):
            title = entry.title
        return self.async_update_reload_and_abort(entry, title=title, data=data)

    async def _async_validate(self, settings: ConnectionSettings) -> str:
        """Read controller id and rooms; return the controller id."""
        try:
            client = await async_create_client(self.hass, settings)
        except CertificateError as err:
            _LOGGER.debug("Client certificate cannot be loaded: %s", err)
            raise ConnectionValidationError("invalid_certificate") from err
        except ValueError as err:
            raise ConnectionValidationError("invalid_host") from err
        try:
            controller_id = await client.get_controller_id()
            await client.get_rooms()
        except BoschShcError as err:
            _LOGGER.debug("Controller at %s not usable: %s", settings.host, err)
            raise ConnectionValidationError("cannot_connect") from err
        return controller_id
