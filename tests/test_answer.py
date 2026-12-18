"""Tests for the option and the answer_calling action."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import CONF_EMAIL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sportadmin.const import CONF_ALLOW_ANSWER, CONF_IDENTITY_ID, CONF_TOKENS, DOMAIN

from .conftest import make_activity
from .test_init import CLIENT, TOKENS


async def _setup(hass: HomeAssistant, profile, allow: bool):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="claes@example.se",
        data={CONF_EMAIL: "claes@example.se", CONF_IDENTITY_ID: 1, CONF_TOKENS: TOKENS.as_dict()},
        options={CONF_ALLOW_ANSWER: allow},
    )
    entry.add_to_hass(hass)
    activities = [make_activity(2, calling_status="New")]
    patches = [
        patch(f"{CLIENT}.get_profiles", AsyncMock(return_value=[profile])),
        patch(f"{CLIENT}.get_activities", AsyncMock(return_value=activities)),
        patch(f"{CLIENT}.get_home", AsyncMock(return_value=(1, activities))),
    ]
    for p in patches:
        p.start()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, activities[0], patches


async def test_answer_blocked_when_option_off(hass: HomeAssistant, profile) -> None:
    _, activity, patches = await _setup(hass, profile, allow=False)
    with patch(f"{CLIENT}.answer_calling", AsyncMock()) as answer, pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "answer_calling", {"activity_id": activity.activity_id, "attending": True}, blocking=True
        )
    answer.assert_not_awaited()
    for p in patches:
        p.stop()


async def test_answer_when_option_on(hass: HomeAssistant, profile) -> None:
    _, activity, patches = await _setup(hass, profile, allow=True)
    with patch(f"{CLIENT}.answer_calling", AsyncMock()) as answer:
        await hass.services.async_call(
            DOMAIN,
            "answer_calling",
            {"activity_id": activity.activity_id, "attending": False, "comment": "Sjuk"},
            blocking=True,
        )
    answer.assert_awaited_once()
    assert answer.await_args.args[1:] == (False, "Sjuk")
    for p in patches:
        p.stop()


async def test_unknown_activity(hass: HomeAssistant, profile) -> None:
    _, _, patches = await _setup(hass, profile, allow=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "answer_calling", {"activity_id": 1, "attending": True}, blocking=True)
    for p in patches:
        p.stop()


async def test_options_flow(hass: HomeAssistant, profile) -> None:
    entry, _, patches = await _setup(hass, profile, allow=False)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_ALLOW_ANSWER: True})
    await hass.async_block_till_done()
    assert entry.options[CONF_ALLOW_ANSWER] is True
    for p in patches:
        p.stop()


def test_answer_request_fields() -> None:
    from custom_components.sportadmin import schema

    req = schema.message("UpdateCallingRequest")(callingStatus=schema.ENUMS["CallingStatusEnum"]["Declined"])
    assert req.callingStatus == 2
