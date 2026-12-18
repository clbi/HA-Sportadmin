"""Service for answering callings, allowed only when the option is on."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .api import SportAdminError
from .const import CONF_ALLOW_ANSWER, DOMAIN

SERVICE_ANSWER_CALLING = "answer_calling"
ATTR_ACTIVITY_ID = "activity_id"
ATTR_ATTENDING = "attending"
ATTR_COMMENT = "comment"

SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ACTIVITY_ID): vol.Coerce(int),
        vol.Required(ATTR_ATTENDING): cv.boolean,
        vol.Optional(ATTR_COMMENT, default=""): cv.string,
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    async def answer_calling(call: ServiceCall) -> None:
        activity_id = call.data[ATTR_ACTIVITY_ID]
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state is not ConfigEntryState.LOADED:
                continue
            coordinator = entry.runtime_data
            for child in (coordinator.data or {}).values():
                for activity in child.activities:
                    if activity.activity_id != activity_id or not activity.has_calling:
                        continue
                    if not entry.options.get(CONF_ALLOW_ANSWER, False):
                        raise ServiceValidationError(
                            translation_domain=DOMAIN, translation_key="answer_disabled"
                        )
                    try:
                        await coordinator.client.answer_calling(
                            activity, call.data[ATTR_ATTENDING], call.data[ATTR_COMMENT]
                        )
                    except SportAdminError as err:
                        raise HomeAssistantError(
                            translation_domain=DOMAIN,
                            translation_key="answer_failed",
                            translation_placeholders={"error": str(err)},
                        ) from err
                    await coordinator.async_request_refresh()
                    return
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="calling_not_found",
            translation_placeholders={"activity_id": str(activity_id)},
        )

    hass.services.async_register(DOMAIN, SERVICE_ANSWER_CALLING, answer_calling, schema=SCHEMA)
