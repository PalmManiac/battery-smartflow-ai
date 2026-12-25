"""Request fresh Cloud measurements without extending measurement validity."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from .core.models import ZendureTransport

CLOUD_TELEMETRY_REFRESH_AGE_SECONDS = 60.0
_FLOW_PROPERTIES = ("charge_power_w", "discharge_power_w", "pv_power_w", "ac_output_power_w")


def cloud_telemetry_refresh_needed(state: Any, *, now: datetime) -> bool:
    """Select a new full read before unchanged Cloud flows expire.

    No value, timestamp, control permission or stale threshold is modified;
    only a genuine reply can restore measurement validity.
    """
    if state is None or state.observed_transport is not ZendureTransport.CLOUD_MQTT:
        return False
    if state.online.value is False:
        return False
    for key in _FLOW_PROPERTIES:
        value = getattr(state, key, None)
        if value is None or not value.valid or value.observed_at is None:
            return True
        if isinstance(value.value, bool) or not isinstance(value.value, (int, float)):
            return True
        if not math.isfinite(value.value) or value.value < 0:
            return True
        try:
            age = (now - value.observed_at).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return True
        if not 0 <= age < CLOUD_TELEMETRY_REFRESH_AGE_SECONDS:
            return True
    return False
