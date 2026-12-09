"""Conservative, transport-independent planning for surplus consumers.

This module never writes Home Assistant switch states. The caller must verify
the proposed action against live telemetry and preserve manual switch control.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from statistics import median
from typing import Any


@dataclass(frozen=True, slots=True)
class SurplusLoad:
    """One configured consumer, ordered by priority then entity ID."""

    entity_id: str
    rated_power_w: float
    priority: int = 0
    power_entity_id: str | None = None
    measurement_pending: bool = False

    def __post_init__(self) -> None:
        if not self.entity_id.startswith("switch."):
            raise ValueError("surplus consumer must be a switch entity")
        if not isfinite(self.rated_power_w) or self.rated_power_w < 0 or (
            self.rated_power_w == 0 and not self.measurement_pending
        ):
            raise ValueError("rated_power_w must be positive after measurement")
        if self.power_entity_id is not None and not self.power_entity_id.startswith("sensor."):
            raise ValueError("power measurement must be a sensor entity")


def configured_surplus_loads(raw: Any) -> list[SurplusLoad]:
    """Validate an unbounded saved list without silently dropping bad entries."""

    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("surplus loads must be a list")
    result: list[SurplusLoad] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, Mapping):
            raise ValueError("surplus load must be a mapping")
        entity_id = str(item.get("entity_id", "")).strip()
        if entity_id in seen:
            raise ValueError("duplicate switch entity")
        try:
            power = float(item["rated_power_w"])
            raw_priority = item["priority"]
            priority = int(raw_priority)
            if isinstance(raw_priority, bool) or float(raw_priority) != priority:
                raise ValueError("priority must be a whole number")
        except (KeyError, TypeError, ValueError, OverflowError) as err:
            raise ValueError("invalid surplus load power or priority") from err
        if priority < 0:
            raise ValueError("priority must be non-negative")
        power_entity_id = item.get("power_entity_id") or None
        result.append(SurplusLoad(entity_id, power, priority, power_entity_id, item.get("measurement_pending") is True))
        seen.add(entity_id)
    return result


def measured_rated_power(samples: list[float], *, minimum_samples: int = 90) -> float | None:
    """Accept only a sustained positive power measurement."""

    if len(samples) < minimum_samples or any(not isfinite(value) or value < 0 for value in samples):
        return None
    result = median(samples)
    if result <= 0:
        return None
    stable = sum(abs(value - result) <= max(20.0, result * 0.25) for value in samples)
    return round(result, 1) if stable / len(samples) >= 0.8 else None


def only_surplus_loads_changed(previous: Mapping[str, Any], current: Mapping[str, Any]) -> bool:
    """Guard the in-place options update; all other edits still reload."""

    keys = {"surplus_loads", "surplus_loads_enabled"}
    changed = any(previous.get(key) != current.get(key) for key in keys)
    return changed and {
        name: value for name, value in previous.items() if name not in keys
    } == {
        name: value for name, value in current.items() if name not in keys
    }


@dataclass(frozen=True, slots=True)
class SurplusObservation:
    """Fresh site readings, targets and actual switch states for one evaluation."""

    sampled_at: float
    telemetry_fresh: bool
    batteries_full: bool
    grid_export_w: float
    grid_import_w: float
    battery_discharge_w: float
    switch_on: Mapping[str, bool | None]
    requested_discharge_w: float = 0.0


@dataclass(frozen=True, slots=True)
class SurplusAction:
    """A proposed single switch action, subject to caller-side verification."""

    entity_id: str
    turn_on: bool
    reason: str


class SurplusLoadPlanner:
    """Stage loads only after stable export; shed managed loads on unsafe input."""

    def __init__(
        self,
        loads: list[SurplusLoad],
        *,
        start_margin_w: float = 100.0,
        start_delay_s: float = 30.0,
        import_tolerance_w: float = 50.0,
        discharge_tolerance_w: float = 30.0,
    ) -> None:
        if len({load.entity_id for load in loads}) != len(loads):
            raise ValueError("duplicate switch entity")
        for value in (
            start_margin_w,
            start_delay_s,
            import_tolerance_w,
            discharge_tolerance_w,
        ):
            if not isfinite(value) or value < 0:
                raise ValueError("planner thresholds must be finite and non-negative")
        self._loads = sorted((load for load in loads if not load.measurement_pending), key=lambda load: (load.priority, load.entity_id))
        self._start_margin_w = start_margin_w
        self._start_delay_s = start_delay_s
        self._import_tolerance_w = import_tolerance_w
        self._discharge_tolerance_w = discharge_tolerance_w
        self._surplus_since: dict[str, float] = {}

    def evaluate(
        self,
        observation: SurplusObservation,
        *,
        managed_on: set[str],
    ) -> SurplusAction | None:
        """Return at most one action; never touch a manually enabled switch."""

        values = (
            observation.sampled_at,
            observation.grid_export_w,
            observation.grid_import_w,
            observation.battery_discharge_w,
            observation.requested_discharge_w,
        )
        valid = observation.telemetry_fresh and all(
            isfinite(value) and value >= 0 for value in values
        )
        unsafe_reason = None
        if not valid:
            unsafe_reason = "telemetry_unavailable"
        elif observation.grid_import_w > self._import_tolerance_w:
            unsafe_reason = "grid_import"
        elif (
            observation.battery_discharge_w > self._discharge_tolerance_w
            or observation.requested_discharge_w > self._discharge_tolerance_w
        ):
            unsafe_reason = "battery_discharge"
        elif not observation.batteries_full:
            unsafe_reason = "batteries_not_full"

        if unsafe_reason is not None:
            self._surplus_since.clear()
            for load in reversed(self._loads):
                if load.entity_id in managed_on and observation.switch_on.get(load.entity_id) is not False:
                    return SurplusAction(load.entity_id, False, unsafe_reason)
            return None

        for load in self._loads:
            state = observation.switch_on.get(load.entity_id)
            if state is not False:
                self._surplus_since.pop(load.entity_id, None)
                continue
            if observation.grid_export_w < load.rated_power_w + self._start_margin_w:
                self._surplus_since.pop(load.entity_id, None)
                continue
            started = self._surplus_since.setdefault(load.entity_id, observation.sampled_at)
            if observation.sampled_at - started >= self._start_delay_s:
                return SurplusAction(load.entity_id, True, "sustained_pv_export")
            # Do not let a lower-priority load bypass a higher-priority one
            # while the latter is waiting for its own stable export interval.
            return None
        return None
