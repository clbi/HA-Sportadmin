"""SportAdmin integration: activities and callings for your children."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import SportAdminClient, Tokens
from .const import CONF_TOKENS, DOMAIN
from .coordinator import SportAdminConfigEntry, SportAdminCoordinator
from .services import async_setup_services

PLATFORMS = [Platform.CALENDAR, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SportAdminConfigEntry) -> bool:
    def save_tokens(tokens: Tokens) -> None:
        # SportAdmin rotates refresh tokens, so always keep the newest.
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_TOKENS: tokens.as_dict()}
        )

    client = SportAdminClient(
        async_get_clientsession(hass),
        Tokens(**entry.data[CONF_TOKENS]),
        on_tokens=save_tokens,
    )
    coordinator = SportAdminCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SportAdminConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
