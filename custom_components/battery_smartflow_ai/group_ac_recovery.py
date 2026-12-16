"""Bounded recovery when a group member reports a limit but has no AC flow."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass
class GroupAcRecoveryState:
    """Track one continuous directional request for one device."""

    direction: str = ""
    mismatch_since: float | None = None
    last_retry: float | None = None
    retries: int = 0


def _fresh_number(value: Any, now: datetime) -> float | None:
    if value is None or not value.valid or value.observed_at is None:
        return None
    age = (now - value.observed_at).total_seconds()
    if not 0 <= age <= 30 or isinstance(value.value, bool):
        return None
    try:
        number = float(value.value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def group_ac_recovery_needed(
    recovery: GroupAcRecoveryState, command: Any, state: Any, *,
    now: datetime, monotonic_now: float,
) -> bool | None:
    """Return None outside the confirmed mismatch case, otherwise whether to retry.

    Only group requests with a matching reported limit and fresh AC telemetry
    qualify. PV battery charging alone cannot confirm an AC input command.
    """
    direction = command.ac_mode
    target = (
        float(command.input_limit_w) if direction == "input"
        else float(command.output_limit_w) if direction == "output" else 0.0
    )
    if not command.metadata.get("group_allocation") or target < 60:
        recovery.direction = ""
        recovery.mismatch_since = recovery.last_retry = None
        recovery.retries = 0
        return None
    if recovery.direction != direction:
        recovery.direction = direction
        recovery.mismatch_since = recovery.last_retry = None
        recovery.retries = 0
    mode = state.mode
    expected_mode = "charge" if direction == "input" else "discharge"
    limit = _fresh_number(
        state.setpoints.input_limit_w if direction == "input"
        else state.setpoints.output_limit_w, now,
    )
    flow = _fresh_number(
        getattr(state, "ac_input_power_w" if direction == "input" else "ac_output_power_w", None),
        now,
    )
    opposite_limit = _fresh_number(
        state.setpoints.output_limit_w if direction == "input"
        else state.setpoints.input_limit_w, now,
    )
    opposite_flow = _fresh_number(
        getattr(state, "ac_output_power_w" if direction == "input" else "ac_input_power_w", None),
        now,
    )
    soc = _fresh_number(state.soc_pct, now)
    bound = _fresh_number(
        state.setpoints.max_soc_pct if direction == "input"
        else state.setpoints.min_soc_pct, now,
    )
    protected = state.protection_active
    mode_age = (
        (now - mode.observed_at).total_seconds() if mode.observed_at is not None else -1
    )
    protection_age = (
        (now - protected.observed_at).total_seconds()
        if protected.observed_at is not None else -1
    )
    safe = (
        mode.valid and 0 <= mode_age <= 30 and str(mode.value) == expected_mode
        and protected.valid and 0 <= protection_age <= 30 and not protected.value
        and soc is not None and bound is not None
        and (soc < bound if direction == "input" else soc > bound)
    )
    if (
        not safe or limit is None or abs(limit - target) > 1
        or flow is None or flow > 30 or opposite_limit != 0
        or opposite_flow is None or opposite_flow > 30
    ):
        recovery.mismatch_since = None
        return None
    if recovery.mismatch_since is None:
        recovery.mismatch_since = monotonic_now
    return (
        monotonic_now - recovery.mismatch_since >= 30
        and (recovery.last_retry is None or monotonic_now - recovery.last_retry >= 60)
        and recovery.retries < 3
    )


def record_group_ac_retry(recovery: GroupAcRecoveryState, monotonic_now: float) -> None:
    """Count a transport attempt, including a failed send."""
    recovery.last_retry = monotonic_now
    recovery.retries += 1
