"""Conservative, transport-independent planning for surplus consumers.

This module never writes Home Assistant switch states. The caller must verify
the proposed action against live telemetry and preserve manual switch control.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class SurplusLoad:
    """One configured consumer, ordered by priority then entity ID."""

    entity_id: str
    rated_power_w: float
    priority: int = 0

    def __post_init__(self) -> None:
        if not self.entity_id.startswith("switch."):
            raise ValueError("surplus consumer must be a switch entity")
        if not isfinite(self.rated_power_w) or self.rated_power_w <= 0:
            raise ValueError("rated_power_w must be finite and positive")


@dataclass(frozen=True, slots=True)
class SurplusObservation:
    """Fresh site readings and actual switch states for one evaluation."""

    sampled_at: float
    telemetry_fresh: bool
    batteries_full: bool
    grid_export_w: float
    grid_import_w: float
    battery_discharge_w: float
    switch_on: Mapping[str, bool | None]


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
        self._loads = sorted(loads, key=lambda load: (load.priority, load.entity_id))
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
        )
        valid = observation.telemetry_fresh and all(
            isfinite(value) and value >= 0 for value in values
        )
        unsafe_reason = None
        if not valid:
            unsafe_reason = "telemetry_unavailable"
        elif observation.grid_import_w > self._import_tolerance_w:
            unsafe_reason = "grid_import"
        elif observation.battery_discharge_w > self._discharge_tolerance_w:
            unsafe_reason = "battery_discharge"

        if unsafe_reason is not None:
            self._surplus_since.clear()
            for load in reversed(self._loads):
                if load.entity_id in managed_on and observation.switch_on.get(load.entity_id) is not False:
                    return SurplusAction(load.entity_id, False, unsafe_reason)
            return None

        if not observation.batteries_full:
            self._surplus_since.clear()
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
                self._surplus_since.pop(load.entity_id, None)
                return SurplusAction(load.entity_id, True, "sustained_pv_export")
            # Do not let a lower-priority load bypass a higher-priority one
            # while the latter is waiting for its own stable export interval.
            return None
        return None
