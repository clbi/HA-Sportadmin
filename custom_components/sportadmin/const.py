"""Constants for the SportAdmin integration."""

from datetime import timedelta

DOMAIN = "sportadmin"

CONF_IDENTITY_ID = "identity_id"
CONF_TOKENS = "tokens"
CONF_ALLOW_ANSWER = "allow_answer"

UPDATE_INTERVAL = timedelta(minutes=15)
DAYS_BACK = 7
DAYS_AHEAD = 60
