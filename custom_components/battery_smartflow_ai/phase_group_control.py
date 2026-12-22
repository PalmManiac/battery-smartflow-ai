"""Phase-specific targets for explicitly enabled battery groups."""

from __future__ import annotations

import math
from collections.abc import Mapping

PHASES = ("l1", "l2", "l3")
GROUP_CONTROL_AGGREGATE = "aggregate"
GROUP_CONTROL_PHASE = "phase_aware"


def phase_group_targets(
    grid_w: Mapping[str, float],
    battery_w: Mapping[str, tuple[float, float]],
    device_phases: Mapping[str, set[str]],
    direction: str,
) -> dict[str, float] | None:
    """Calculate absolute phase targets from signed grid and measured battery power.

    Battery samples contain AC input and output power. Unknown or multi-phase
    connections cannot be allocated safely. Only phases with group members
    participate, and opposite directions are never requested simultaneously.
    """
    if direction not in {"charge", "discharge"} or not device_phases:
        return None
    if set(battery_w) != set(device_phases):
        return None
    if any(len(phases) != 1 or not phases.issubset(PHASES)
           for phases in device_phases.values()):
        return None
    result = {}
    for phase in {next(iter(phases)) for phases in device_phases.values()}:
        try:
            grid = float(grid_w[phase])
            samples = [battery_w[device] for device, phases in device_phases.items()
                       if phase in phases]
            if not math.isfinite(grid) or any(
                not math.isfinite(float(value)) or float(value) < 0
                for sample in samples for value in sample
            ):
                return None
            # Grid import is positive. Remove charging and restore discharge
            # to obtain the demand before the controlled batteries' contribution.
            demand = grid + sum(float(out) - float(inp) for inp, out in samples)
            result[phase] = max(0.0, demand if direction == "discharge" else -demand)
        except (KeyError, TypeError, ValueError, OverflowError):
            return None
    return result
