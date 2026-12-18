"""Conservative, per-system cell protection and incident history.

All percentages are percentage points. Values are advisory software limits;
the device BMS remains responsible for hardware protection.
"""
from __future__ import annotations

from collections.abc import Mapping
from math import isfinite
from typing import Any

MAX_SAMPLE_AGE_S = 30
MAX_JUMP_INTERVAL_S = 120
MIN_SOC_DROP = 10.0
LOW_SOC = 1.0
FLOOR_STEP = 3.0
MAX_LEARNED_FLOOR = 35.0
FLOOR_LIFETIME_S = 7 * 86400
VOLTAGE_TAPER_BAND_V = 0.10
MAX_EVENTS = 8


def finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return number if isfinite(number) else None


def update_protection(
    previous: Mapping[str, Any] | None, *, now: float,
    soc: float | None, soc_at: float | None, cell_v: float | None,
    cell_at: float | None, discharge_w: float | None,
    warning_v: float, cutoff_v: float, base_min: float, max_soc: float,
    bms_protected: bool | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Update a bounded record using distinct, fresh samples only.

    A sudden SoC drop is evidence of a discontinuity, not proof of a cell fault.
    A temporary floor is proposed only when low cell voltage corroborates it.
    """
    state = dict(previous or {})
    events: list[dict[str, Any]] = []
    soc = finite_number(soc)
    cell_v = finite_number(cell_v)
    soc_at = finite_number(soc_at)
    cell_at = finite_number(cell_at)
    discharge_w = finite_number(discharge_w)
    soc_ok = (soc is not None and 0 <= soc <= 100 and soc_at is not None
              and 0 <= now - soc_at <= MAX_SAMPLE_AGE_S)
    cell_ok = (cell_v is not None and 0 < cell_v < 5 and cell_at is not None
               and 0 <= now - cell_at <= MAX_SAMPLE_AGE_S)

    def event(kind: str, **values: Any) -> None:
        events.append({"kind": kind, "at": now, **values})

    if bms_protected is True and state.get("bms_protected") is not True:
        event("bms_protection")
    if bms_protected is not None:
        state["bms_protected"] = bms_protected
    telemetry_ok = bool(soc_ok and cell_ok)
    if telemetry_ok:
        state.pop("missing_since", None)
        state.pop("missing_notified", None)
    else:
        if state.get("telemetry_valid") is True:
            event("telemetry_missing")
            state["missing_notified"] = True
        missing_since = finite_number(state.get("missing_since"))
        if missing_since is None:
            state["missing_since"] = now
        elif now - missing_since >= 60 and not state.get("missing_notified"):
            event("telemetry_missing")
            state["missing_notified"] = True
    state["telemetry_valid"] = telemetry_ok

    old_soc = finite_number(state.get("soc"))
    old_at = finite_number(state.get("soc_at"))
    was_discharging = bool(state.get("discharging"))
    if soc_ok and (old_at is None or soc_at > old_at):
        if (old_soc is not None and old_at is not None
            and 0 < soc_at - old_at <= MAX_JUMP_INTERVAL_S
            and old_soc - soc >= MIN_SOC_DROP and soc <= LOW_SOC):
            corroborated = bool(cell_ok and cell_v <= warning_v)
            floor = None
            if corroborated and (was_discharging or (discharge_w or 0) > 50):
                old_floor = finite_number(state.get("floor")) or base_min
                ceiling = min(MAX_LEARNED_FLOOR, max_soc - 5)
                candidate = min(ceiling, max(old_soc + FLOOR_STEP, old_floor + FLOOR_STEP))
                if candidate > max(base_min, old_floor):
                    floor = candidate
                    state["floor"] = floor
                    state["floor_until"] = now + FLOOR_LIFETIME_S
            event("soc_drop", previous_soc=old_soc, soc=soc, cell_v=cell_v if cell_ok else None,
                  corroborated=corroborated, floor=floor)
        state.update(soc=soc, soc_at=soc_at,
                     discharging=bool((discharge_w or 0) > 50))
    if cell_ok:
        old_level = state.get("voltage_level", "normal")
        if cell_v <= cutoff_v:
            level = "cutoff"
        elif cell_v <= warning_v:
            level = "warning"
        elif cell_v < warning_v + VOLTAGE_TAPER_BAND_V:
            level = "taper"
        elif old_level != "normal" and cell_v < warning_v + VOLTAGE_TAPER_BAND_V + 0.02:
            level = old_level
        else:
            level = "normal"
        if level != old_level and level != "normal":
            event("cell_" + level, cell_v=cell_v)
        state["voltage_level"] = level
    # Never release a learned floor solely because time passed during an outage.
    until = finite_number(state.get("floor_until"))
    floor = finite_number(state.get("floor"))
    if (floor is not None and until is not None and now >= until and soc_ok and cell_ok
        and soc >= floor + 5 and cell_v >= warning_v + VOLTAGE_TAPER_BAND_V):
        state.pop("floor", None)
        state.pop("floor_until", None)
        event("floor_released", previous_floor=floor)
    return state, events


def discharge_limit(
    state: Mapping[str, Any], *, now: float, soc: float | None,
    soc_at: float | None, cell_v: float | None, cell_at: float | None,
    warning_v: float, base_min: float, max_soc: float, maximum_w: float,
) -> float:
    """Cap battery discharge only. Missing fresh telemetry prevents release."""
    soc = finite_number(soc)
    cell_v = finite_number(cell_v)
    soc_at = finite_number(soc_at)
    cell_at = finite_number(cell_at)
    if (soc is None or not 0 <= soc <= 100 or soc_at is None
        or not 0 <= now - soc_at <= MAX_SAMPLE_AGE_S
        or cell_v is None or not 0 < cell_v < 5 or cell_at is None
        or not 0 <= now - cell_at <= MAX_SAMPLE_AGE_S):
        return 0.0
    floor = finite_number(state.get("floor"))
    effective_floor = max(base_min, min(floor, max_soc - 5)) if floor is not None else base_min
    soc_factor = max(0.0, min(1.0, (soc - effective_floor) / 5.0))
    voltage_factor = max(0.0, min(1.0, (cell_v - warning_v) / VOLTAGE_TAPER_BAND_V))
    return max(0.0, maximum_w) * min(soc_factor, voltage_factor)
