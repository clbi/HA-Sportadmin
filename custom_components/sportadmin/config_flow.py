"""Config flow: email, then the one-time code SportAdmin emails you."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.const import CONF_EMAIL
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SportAdminAuthError, SportAdminClient, SportAdminError
from .const import CONF_ALLOW_ANSWER, CONF_IDENTITY_ID, CONF_TOKENS, DOMAIN

_LOGGER = logging.getLogger(__name__)

CONF_CODE = "code"


class SportAdminConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "SportAdminOptionsFlow":
        return SportAdminOptionsFlow()

    def __init__(self) -> None:
        self._email: str | None = None
        self._identity_id: int | None = None
        self._client: SportAdminClient | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._email = user_input[CONF_EMAIL].strip().lower()
            if self.source != "reauth":
                await self.async_set_unique_id(self._email)
                self._abort_if_unique_id_configured()
            error = await self._send_code()
            if error is None:
                return await self.async_step_code()
            errors["base"] = error
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_EMAIL, default=self._email or ""): str}),
            errors=errors,
        )

    async def _send_code(self) -> str | None:
        self._client = SportAdminClient(async_get_clientsession(self.hass))
        try:
            self._identity_id = await self._client.send_code(self._email)
        except SportAdminAuthError as err:
            return "too_many_attempts" if str(err) == "too_many_attempts" else "send_code_failed"
        except SportAdminError:
            _LOGGER.exception("Could not reach SportAdmin")
            return "cannot_connect"
        return None

    async def async_step_code(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            username = str(self._identity_id) if self._identity_id else self._email
            try:
                tokens = await self._client.login(username, user_input[CONF_CODE].strip())
                profiles = await self._client.get_profiles()
            except SportAdminAuthError:
                errors["base"] = "invalid_code"
            except SportAdminError:
                _LOGGER.exception("Could not reach SportAdmin")
                errors["base"] = "cannot_connect"
            else:
                data = {
                    CONF_EMAIL: self._email,
                    CONF_IDENTITY_ID: self._identity_id,
                    CONF_TOKENS: tokens.as_dict(),
                }
                if self.source == "reauth":
                    return self.async_update_reload_and_abort(
                        self._get_reauth_entry(), data_updates=data
                    )
                if not profiles:
                    return self.async_abort(reason="no_profiles")
                return self.async_create_entry(title=self._email, data=data)
        return self.async_show_form(
            step_id="code",
            data_schema=vol.Schema({vol.Required(CONF_CODE): str}),
            description_placeholders={"email": self._email or ""},
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        self._email = entry_data.get(CONF_EMAIL)
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            error = await self._send_code()
            if error is None:
                return await self.async_step_code()
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            description_placeholders={"email": self._email or ""},
            errors=errors,
        )


class SportAdminOptionsFlow(OptionsFlowWithReload):
    """Lets the user turn answering callings from Home Assistant on or off."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        current = self.config_entry.options.get(CONF_ALLOW_ANSWER, False)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({vol.Required(CONF_ALLOW_ANSWER, default=current): bool}),
        )
