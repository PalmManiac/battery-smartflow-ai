"""Pure policy helpers for strategic AC charge bindings."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .decision_engine import DecisionResult
from .strategy_state import ChargeCommitState

LEARNED_FORCED_REASONS = {
    "learned_charge_window_latest_start_reached",
    "learned_charge_window_deadline_too_close_start_now",
}

ECONOMIC_DISCHARGE_REASONS = {
    "adaptive_peak_discharge",
    "very_expensive_force_discharge",
    "price_based_discharge",
}

DISCHARGE_YIELD_HYSTERESIS_RATIO = 0.01


def completed_charge_stop_decision(
    *,
    decision: DecisionResult,
    abort_reason: str,
    target_soc: float | None,
) -> DecisionResult | None:
    """Stop a still-active AC charge when its committed SoC target is met.

    Other abort reasons must not replace the strategy's current decision. Nor
    should target completion override a non-charging action such as discharge.
    """
    if str(abort_reason or "") not in {
        "max_soc_reached",
        "target_soc_reached",
    }:
        return None

    if (
        str(decision.action or "") != "charge"
        or str(decision.ac_mode or "") != "input"
        or float(decision.charge_w or 0.0) <= 0.0
    ):
        return None

    return DecisionResult(
        action="idle",
        ac_mode="output",
        charge_w=0.0,
        discharge_w=0.0,
        reason="charge_commit_target_reached",
        target_soc=(
            decision.target_soc
            if decision.target_soc is not None
            else target_soc
        ),
        current_peak_threshold=decision.current_peak_threshold,
        current_valley_threshold=decision.current_valley_threshold,
        economic_discharge_threshold=decision.economic_discharge_threshold,
        effective_discharge_threshold=decision.effective_discharge_threshold,
    )


def automatic_peak_reserve_abort_reason(
    *, commit: ChargeCommitState, automatic_peak_reserve_allowed: bool,
) -> str | None:
    """Abort an optional summer peak-reserve binding when strategy withdraws it.

    Other reserve-like or mandatory bindings must keep their existing lifecycle;
    this narrowly covers the discretionary automatic summer peak-reserve rule.
    """
    if (
        bool(commit.active)
        and str(commit.commit_type or "") == "reserve"
        and str(commit.source_reason or "") == "summer_peak_reserve_charge"
        and not bool(automatic_peak_reserve_allowed)
    ):
        return "automatic_peak_reserve_no_longer_allowed"

    return None


def strategic_reserve_price_conflict(
    *,
    reason: str,
    price_now: float | None,
    effective_discharge_threshold: float | None,
    very_expensive_threshold: float | None,
    tolerance: float,
) -> bool:
    """Return whether discretionary reserve charging conflicts with discharge.

    Reserve charging must yield both at the configured forced-discharge price
    and inside the effective economic-discharge window.
    """
    if str(reason or "") != "summer_peak_reserve_charge":
        return False

    return _charge_price_conflict(
        price_now=price_now,
        effective_discharge_threshold=effective_discharge_threshold,
        very_expensive_threshold=very_expensive_threshold,
        tolerance=tolerance,
    )


def learned_charge_price_conflict(
    *,
    reason: str,
    price_now: float | None,
    effective_discharge_threshold: float | None,
    very_expensive_threshold: float | None,
    tolerance: float,
    acceptable_charge_price_per_kwh: float | None = None,
) -> bool:
    """Return whether a learned charge conflicts with current discharge prices.

    A valid learned charge window has already compared the available prices.
    Its own acceptable price takes precedence over absolute discharge thresholds;
    otherwise a persistently expensive day can block every cheap relative slot.
    """
    if str(reason or "") not in {
        "learned_charge_window_active",
        "learned_charge_window_latest_start_reached",
        "learned_charge_window_deadline_too_close_start_now",
    }:
        return False

    try:
        acceptable_price = float(acceptable_charge_price_per_kwh)
        current_price = float(price_now)
    except (TypeError, ValueError):
        pass
    else:
        if current_price <= acceptable_price + max(0.0, float(tolerance)):
            return False

    return _charge_price_conflict(
        price_now=price_now,
        effective_discharge_threshold=effective_discharge_threshold,
        very_expensive_threshold=very_expensive_threshold,
        tolerance=tolerance,
    )


def _charge_price_conflict(
    *,
    price_now: float | None,
    effective_discharge_threshold: float | None,
    very_expensive_threshold: float | None,
    tolerance: float,
) -> bool:
    """Compare a strategic charge against the configured discharge limits."""

    try:
        current_price = float(price_now)
    except (TypeError, ValueError):
        return False

    try:
        forced_discharge_threshold = float(very_expensive_threshold)
    except (TypeError, ValueError):
        forced_discharge_threshold = None

    if (
        forced_discharge_threshold is not None
        and current_price >= forced_discharge_threshold
    ):
        return True

    try:
        discharge_threshold = float(effective_discharge_threshold)
    except (TypeError, ValueError):
        return False

    if discharge_threshold <= 0.0:
        return False

    try:
        margin = max(0.0, float(tolerance))
    except (TypeError, ValueError):
        margin = 0.0

    return current_price >= discharge_threshold + margin


def learned_plan_charge_need_satisfied(
    *,
    commit_type: str,
    learned_charge_plan: Any | None,
) -> bool:
    """Return whether a valid learned plan no longer requests grid energy."""

    if str(commit_type or "") != "learned" or learned_charge_plan is None:
        return False

    status = str(
        getattr(learned_charge_plan, "status", "") or ""
    )
    if status not in {"ready", "active"}:
        return False

    decision_reason = str(
        getattr(learned_charge_plan, "decision_reason", "") or ""
    )
    if decision_reason == "learned_charge_window_no_charge_needed":
        return True

    required_energy = getattr(
        learned_charge_plan,
        "required_charge_energy_kwh",
        None,
    )
    if required_energy is None:
        return False

    try:
        return float(required_energy) <= 0.0
    except (TypeError, ValueError):
        return False


def learned_plan_may_complete_active_commit(
    *, commit: ChargeCommitState, learned_charge_plan: Any | None,
) -> bool:
    """Complete a forced learned binding once its live energy need is gone.

    Before the latest start, a targeted binding remains a stable snapshot and
    ignores a temporarily falling live need. Once it is forced, however, a
    current zero-energy plan proves that the deadline is already covered. The
    stale target must then not keep buying grid energy until the deadline.
    """
    if (
        bool(commit.active)
        and str(commit.commit_type or "") == "learned"
        and commit.target_soc is not None
        and str(commit.phase or "") != "forced"
    ):
        return False
    return learned_plan_charge_need_satisfied(
        commit_type=str(commit.commit_type or ""),
        learned_charge_plan=learned_charge_plan,
    )


def preserved_learned_commit_power(
    *, requested_power_w: float, max_charge_w: float,
) -> float:
    """Clamp, but never replan, the power of an active learned binding."""

    return max(
        0.0,
        min(float(requested_power_w or 0.0), float(max_charge_w or 0.0)),
    )


def learned_commit_is_forced(
    *,
    commit: ChargeCommitState,
    now: datetime,
) -> bool:
    """Return whether a learned binding must charge to meet its deadline."""

    if str(commit.commit_type or "") != "learned":
        return False

    if str(commit.phase or "") == "forced":
        return True

    if str(commit.source_reason or "") in LEARNED_FORCED_REASONS:
        return True

    return bool(
        commit.latest_start is not None
        and now >= commit.latest_start
    )


def learned_commit_price_phase(
    *,
    current_phase: str,
    price_too_high: bool,
) -> str:
    """Advance a learned binding without undoing an active charge.

    Price gating is only allowed while the binding is still waiting. Once AC
    charging has started, a later price-slot recalculation must not pause the
    same binding again.
    """

    phase = str(current_phase or "waiting")
    if phase in {"active", "forced"}:
        return phase

    return "waiting" if price_too_high else "active"


def current_inactive_commit_abort_reason(
    *, stored_abort_reason: str, learned_charge_plan: Any | None,
) -> str:
    """Hide a historical abort once a new actionable plan exists."""
    if learned_charge_plan is None:
        return str(stored_abort_reason or "none")
    status = str(getattr(learned_charge_plan, "status", "") or "")
    reason = str(getattr(learned_charge_plan, "decision_reason", "") or "")
    required = float(
        getattr(learned_charge_plan, "required_charge_energy_kwh", 0.0) or 0.0
    )
    if (
        status in {"ready", "active"}
        and required > 0.0
        and reason in {
            "learned_charge_window_wait",
            "learned_charge_window_active",
            "learned_charge_window_latest_start_reached",
            "learned_charge_window_deadline_too_close_start_now",
        }
    ):
        return "none"
    return str(stored_abort_reason or "none")


def learned_commit_should_yield_to_discharge(
    *,
    commit: ChargeCommitState,
    now: datetime,
    selected_reason: str,
    current_price: float | None = None,
    effective_discharge_threshold: float | None = None,
    price_hysteresis: float = 0.0,
    yield_latched: bool = False,
) -> bool:
    """Return whether a non-forced learned binding must pause for discharge.

    Once yielded, keep the binding paused until price falls below the discharge
    threshold by a meaningful hysteresis margin. This prevents alternating
    strategy results at the exact same threshold from restarting AC charging.
    """

    if (
        str(commit.commit_type or "") != "learned"
        or learned_commit_is_forced(commit=commit, now=now)
    ):
        return False

    if str(selected_reason or "") in ECONOMIC_DISCHARGE_REASONS:
        return True

    if not yield_latched and str(commit.phase or "") != "yielded":
        return False

    try:
        price = float(current_price)
        threshold = float(effective_discharge_threshold)
        hysteresis = max(
            float(price_hysteresis or 0.0),
            abs(threshold) * DISCHARGE_YIELD_HYSTERESIS_RATIO,
        )
    except (TypeError, ValueError):
        # Missing/invalid price context must not immediately undo a yield.
        return True

    return price >= threshold - hysteresis


def charge_commit_should_yield_to_discharge(
    *,
    commit: ChargeCommitState,
    selected_reason: str,
    current_price: float | None = None,
    effective_discharge_threshold: float | None = None,
    price_hysteresis: float = 0.0,
    yield_latched: bool = False,
) -> bool:
    """Return whether an active AC charge binding must pause for discharge.

    Any committed AC charge must yield once the strategy selects economic
    discharge. Keep it paused until price falls below the discharge threshold
    by the hysteresis margin so competing decisions cannot restart charging
    while the price remains in the discharge range.
    """

    if not bool(commit.active):
        return False

    if str(selected_reason or "") in ECONOMIC_DISCHARGE_REASONS:
        return True

    if not yield_latched and str(commit.phase or "") != "yielded":
        return False

    try:
        price = float(current_price)
        threshold = float(effective_discharge_threshold)
        hysteresis = max(
            float(price_hysteresis or 0.0),
            abs(threshold) * DISCHARGE_YIELD_HYSTERESIS_RATIO,
        )
    except (TypeError, ValueError):
        # Missing/invalid price context must not immediately undo a yield.
        return True

    return price >= threshold - hysteresis
