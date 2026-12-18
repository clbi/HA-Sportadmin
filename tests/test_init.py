"""Config flow and setup tests."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sportadmin.api import SportAdminAuthError, Tokens
from custom_components.sportadmin.const import CONF_IDENTITY_ID, CONF_TOKENS, DOMAIN

from .conftest import make_activity

TOKENS = Tokens("access", "refresh", time.time() + 3600)
CLIENT = "custom_components.sportadmin.api.SportAdminClient"


async def test_config_flow(hass: HomeAssistant, profile) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["step_id"] == "user"

    with patch(f"{CLIENT}.send_code", AsyncMock(return_value=1167077)) as send:
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_EMAIL: "Claes@Example.se"})
    send.assert_awaited_once_with("claes@example.se")
    assert result["step_id"] == "code"

    with patch(f"{CLIENT}.login", AsyncMock(side_effect=SportAdminAuthError("invalid_grant"))):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "000"})
    assert result["errors"] == {"base": "invalid_code"}

    with (
        patch(f"{CLIENT}.login", AsyncMock(return_value=TOKENS)) as login,
        patch(f"{CLIENT}.get_profiles", AsyncMock(return_value=[profile])),
        patch("custom_components.sportadmin.async_setup_entry", AsyncMock(return_value=True)),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": " 98230 "})
    login.assert_awaited_once_with("1167077", "98230")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_IDENTITY_ID] == 1167077
    assert result["data"][CONF_TOKENS]["refresh_token"] == "refresh"


async def test_setup_creates_entities(hass: HomeAssistant, profile) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="claes@example.se",
        data={CONF_EMAIL: "claes@example.se", CONF_IDENTITY_ID: 1, CONF_TOKENS: TOKENS.as_dict()},
    )
    entry.add_to_hass(hass)
    schedule = [make_activity(1), make_activity(3, calling_status="New"), make_activity(5, has_calling=False)]
    with (
        patch(f"{CLIENT}.get_profiles", AsyncMock(return_value=[profile])),
        patch(f"{CLIENT}.get_activities", AsyncMock(return_value=schedule)),
        patch(f"{CLIENT}.get_home", AsyncMock(return_value=(1, schedule[:2]))),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    unanswered = hass.states.get("sensor.kim_test_unanswered_callings")
    assert unanswered.state == "1"
    nxt = hass.states.get("sensor.kim_test_next_activity")
    assert nxt.attributes["calling_status"] == "Accepted"
    assert [u["activity_id"] for u in nxt.attributes["upcoming"]] == [a.activity_id for a in schedule]
    cal = hass.states.get("calendar.kim_test_activities")
    assert cal is not None
    assert cal.attributes["location"] == "Hallen"


async def test_auth_failure_starts_reauth(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="claes@example.se",
        data={CONF_EMAIL: "claes@example.se", CONF_IDENTITY_ID: 1, CONF_TOKENS: TOKENS.as_dict()},
    )
    entry.add_to_hass(hass)
    with patch(f"{CLIENT}.get_profiles", AsyncMock(side_effect=SportAdminAuthError("invalid_grant"))):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)
