"""ACE 1500 operating modes and its standalone input-write limits."""

from __future__ import annotations

import math
from typing import Any

ACE1500_PROFILE_KEY = "ACE 1500"
ACE1500_MODE_KEY = "ace1500_mode"
ACE1500_MODE_METADATA_KEY = "native_ace1500_mode"
ACE1500_MODE_HUB_PAIRED = "hub_paired"
ACE1500_MODE_STANDALONE = "standalone"
ACE1500_DEFAULT_MODE = ACE1500_MODE_HUB_PAIRED
ACE1500_INPUT_STEP_W = 50
ACE1500_INPUT_WRITE_INTERVAL_SECONDS = 30.0


def ace1500_input_limit_w(value: Any) -> int:
    """Quantize standalone AC input targets down to safe 50 W steps."""

    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("invalid_power_value")
    return int(number // ACE1500_INPUT_STEP_W) * ACE1500_INPUT_STEP_W


def ace1500_none_invocation() -> dict[str, Any]:
    """Return the deviceAutomation request that disables Hub Smart Matching."""

    return {
        "autoModelProgram": 0,
        "autoModelValue": {
            "chargingType": 0,
            "chargingPower": 0,
            "freq": 0,
            "outPower": 0,
        },
        "msgType": 1,
        "autoModel": 0,
    }
