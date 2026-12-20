"""Conservative energy totals for an explicitly controlled battery group."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class GroupPlanningEnergy:
    capacity_kwh: float
    soc_pct: float
    available_kwh: float
    chargeable_kwh: float


def group_planning_energy(
    members: Sequence[str],
    readings: Mapping[str, tuple[float | None, float | None]],
    soc_min: float,
    soc_max: float,
) -> GroupPlanningEnergy | None:
    """Sum confirmed capacity and energy for every member, or return no estimate."""
    if not members or len(set(members)) != len(members):
        return None
    try:
        low, high = float(soc_min), float(soc_max)
        if not (isfinite(low) and isfinite(high) and 0 <= low <= high <= 100):
            return None
        capacity = weighted_soc = available = chargeable = 0.0
        for member in members:
            cap, soc = readings[member]
            cap, soc = float(cap), float(soc)
            if not (isfinite(cap) and cap > 0 and isfinite(soc) and 0 <= soc <= 100):
                return None
            capacity += cap
            weighted_soc += cap * soc
            available += cap * max(0.0, soc - low) / 100
            chargeable += cap * max(0.0, high - soc) / 100
    except (KeyError, TypeError, ValueError):
        return None
    return GroupPlanningEnergy(capacity, weighted_soc / capacity, available, chargeable)
