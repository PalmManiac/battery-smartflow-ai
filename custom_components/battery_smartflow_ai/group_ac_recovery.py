"""Bounded recovery when a group member reports a limit but has no AC flow."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

RECOVERY_CONFIRM_SECONDS = 30
RECOVERY_RETRY_INTERVAL_SECONDS = 60
RECOVERY_MAX_RETRIES = 3
RECOVERY_HEALTHY_SECONDS = 60


@dataclass
class GroupAcRecoveryState:
    """Track one continuous directional request for one device."""

    direction: str = ""
    mismatch_since: float | None = None
    last_retry: float | None = None
    retries: int = 0
    healthy_since: float | None = None
    healthy_last_seen: float | None = None
    reason: str = "not_evaluated"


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
        recovery.healthy_since = recovery.healthy_last_seen = None
        recovery.reason = "not_requested"
        return None
    if recovery.direction != direction:
        recovery.direction = direction
        recovery.mismatch_since = recovery.last_retry = None
        recovery.retries = 0
        recovery.healthy_since = recovery.healthy_last_seen = None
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
    if not safe or opposite_limit != 0 or opposite_flow is None or opposite_flow > 30:
        recovery.mismatch_since = None
        recovery.healthy_since = recovery.healthy_last_seen = None
        recovery.reason = "safety_or_telemetry_blocked"
        return None
    if limit is None or abs(limit - target) > 1 or flow is None:
        recovery.mismatch_since = None
        recovery.healthy_since = recovery.healthy_last_seen = None
        recovery.reason = "limit_or_flow_unavailable"
        return None
    tracking_floor = target - max(30.0, target * 0.1)
    if flow > 30 and (direction == "input" or flow >= tracking_floor):
        recovery.mismatch_since = None
        # A small PV contribution alone must not replenish the retry budget.
        # Require sustained flow close to the requested AC setpoint.
        if flow < tracking_floor:
            recovery.healthy_since = recovery.healthy_last_seen = None
            recovery.reason = "partial_flow"
            return None
        if (
            recovery.healthy_since is None
            or recovery.healthy_last_seen is None
            or not 0 <= monotonic_now - recovery.healthy_last_seen <= RECOVERY_CONFIRM_SECONDS
        ):
            recovery.healthy_since = monotonic_now
        recovery.healthy_last_seen = monotonic_now
        if monotonic_now - recovery.healthy_since >= RECOVERY_HEALTHY_SECONDS:
            recovery.retries = 0
            recovery.last_retry = None
            recovery.reason = "flow_confirmed"
        else:
            recovery.reason = "confirming_flow"
        return None
    recovery.healthy_since = recovery.healthy_last_seen = None
    if recovery.mismatch_since is None:
        recovery.mismatch_since = monotonic_now
    if recovery.retries >= RECOVERY_MAX_RETRIES:
        recovery.reason = "retry_budget_exhausted"
        return False
    if monotonic_now - recovery.mismatch_since < RECOVERY_CONFIRM_SECONDS:
        recovery.reason = "confirming_partial_flow" if flow > 30 else "confirming_missing_flow"
        return False
    if (
        recovery.last_retry is not None
        and monotonic_now - recovery.last_retry < RECOVERY_RETRY_INTERVAL_SECONDS
    ):
        recovery.reason = "retry_cooldown"
        return False
    recovery.reason = "retry_due"
    return True


def record_group_ac_retry(recovery: GroupAcRecoveryState, monotonic_now: float) -> None:
    """Count a transport attempt, including a failed send."""
    recovery.last_retry = monotonic_now
    recovery.retries += 1
    recovery.reason = "retry_attempted"


def group_ac_recovery_diagnostics(
    recovery: GroupAcRecoveryState, monotonic_now: float
) -> dict[str, Any]:
    """Expose bounded recovery state without transport or device credentials."""
    def elapsed(since: float | None) -> float | None:
        return round(max(0.0, monotonic_now - since), 1) if since is not None else None

    return {
        "direction": recovery.direction,
        "reason": recovery.reason,
        "retries": recovery.retries,
        "max_retries": RECOVERY_MAX_RETRIES,
        "missing_flow_seconds": elapsed(recovery.mismatch_since),
        "confirmed_flow_seconds": elapsed(recovery.healthy_since),
        "last_retry_age_seconds": elapsed(recovery.last_retry),
    }
