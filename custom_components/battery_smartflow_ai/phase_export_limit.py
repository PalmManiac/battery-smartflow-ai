"""Optional per-phase export limit enforced as a discharge cap.

Some installations connect the battery inverter to a single phase. A
net-metering meter only sees the sum of all phases, so with heavy loads on
the other phases the battery phase may export far more than allowed (e.g.
800 W for plug-in systems) while the total grid power is still around 0 W.

All measurements (grid import/export, PV surplus, house load) stay real. The
limit is enforced only on the device command: the output limit is capped to

    cap = base_output + (allowed_export - measured_phase_export)

with ``allowed_export = limit - buffer`` and ``base_output`` the last commanded
output (or the measured output, once the command has settled). Applied every cycle this converges
like an integral controller: as long as the battery phase exports less than
``allowed_export`` the cap stays above the requested output and nothing
changes; above that, the output is reduced by the excess. Because the cap is
applied as the last step before the command, it holds in every operating
mode (automatic, manual, planned, constant discharge).
"""

from __future__ import annotations

import math
from typing import Any


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def allowed_phase_export_w(limit_w: Any, buffer_w: Any = 0.0) -> float | None:
    """Return ``limit - buffer`` (>= 0) or ``None`` when the limit is disabled."""

    limit = _finite(limit_w)
    if limit is None or limit <= 0.0:
        return None
    buffer = max(0.0, _finite(buffer_w) or 0.0)
    return max(0.0, limit - buffer)


def compute_phase_export_cap_w(
    *,
    phase_power_w: Any,
    last_output_w: Any,
    limit_w: Any,
    buffer_w: Any = 0.0,
    fallback_output_w: Any = 800.0,
    measured_output_w: Any = None,
    phase_pv_power_w: Any = None,
) -> float | None:
    """Return the maximum output limit for this cycle, or ``None`` if disabled.

    ``phase_power_w`` is the signed power of the battery phase
    (positive = import, negative = export). If the phase reading is invalid,
    no calculation is done and the output is capped to the user-defined
    ``fallback_output_w`` (default 800 W) minus ``phase_pv_power_w``, the
    summed power of other PV sources on the same phase (if configured). A
    fixed output alone cannot keep the export limit while other PV exports
    on that phase.

    ``measured_output_w`` is the optional measured output of the device or
    group. If given, the lower of commanded and measured output is the base,
    so headroom is not overstated while the device delivers less than
    commanded (SoC or PV limits). Device telemetry is usually slower than the
    phase meter, so callers must pass it only once the command has settled
    (see ``PhaseExportCommandTracker``); otherwise the cap would collapse
    during ramp-up.
    """

    allowed = allowed_phase_export_w(limit_w, buffer_w)
    if allowed is None:
        return None
    phase = _finite(phase_power_w)
    if phase is None:
        fallback = _finite(fallback_output_w)
        other_pv = max(0.0, _finite(phase_pv_power_w) or 0.0)
        return max(0.0, (fallback if fallback is not None else 800.0) - other_pv)
    base_output = max(0.0, _finite(last_output_w) or 0.0)
    measured = _finite(measured_output_w)
    if measured is not None:
        base_output = min(base_output, max(0.0, measured))
    # phase < 0 is export; headroom = allowed - export = allowed + phase.
    return max(0.0, base_output + allowed + phase)


class PhaseExportCommandTracker:
    """Tell whether the commanded output has been stable long enough.

    Measured device output may only be trusted as the base of the cap after
    the command stayed unchanged for ``settle_cycles`` consecutive cycles.
    """

    def __init__(self, settle_cycles: int = 2, tolerance_w: float = 10.0) -> None:
        self._settle_cycles = max(1, int(settle_cycles))
        self._tolerance_w = max(0.0, float(tolerance_w))
        self._previous_w: float | None = None
        self._stable_cycles = 0

    def observe(self, commanded_output_w: Any) -> bool:
        """Record this cycle's last command; return True when settled."""

        commanded = _finite(commanded_output_w)
        if commanded is None:
            self._previous_w = None
            self._stable_cycles = 0
            return False
        if (
            self._previous_w is not None
            and abs(commanded - self._previous_w) <= self._tolerance_w
        ):
            self._stable_cycles += 1
        else:
            self._stable_cycles = 0
        self._previous_w = commanded
        return self._stable_cycles >= self._settle_cycles


PHASE_EXPORT_STATE_DISABLED = "disabled"
PHASE_EXPORT_STATE_OK = "ok"
PHASE_EXPORT_STATE_LIMITING = "limiting"
PHASE_EXPORT_STATE_FALLBACK = "fallback"


def build_phase_export_status(
    *,
    entity_id: str | None,
    phase_power_w: Any,
    limit_w: Any,
    buffer_w: Any,
    fallback_output_w: Any,
    cap_w: float | None,
    requested_max_output_w: Any,
    measured_output_used: bool = False,
    phase_pv_power_w: Any = None,
) -> dict[str, Any]:
    """Return a diagnostics record for sensors, the portal and debug exports."""

    phase = _finite(phase_power_w)
    requested = _finite(requested_max_output_w)
    if not entity_id or cap_w is None:
        state = PHASE_EXPORT_STATE_DISABLED
    elif phase is None:
        state = PHASE_EXPORT_STATE_FALLBACK
    elif requested is not None and cap_w < requested:
        state = PHASE_EXPORT_STATE_LIMITING
    else:
        state = PHASE_EXPORT_STATE_OK
    return {
        "state": state,
        "entity_id": entity_id or None,
        "limit_w": _finite(limit_w),
        "buffer_w": _finite(buffer_w),
        "fallback_output_w": _finite(fallback_output_w),
        "phase_pv_power_w": _finite(phase_pv_power_w),
        "phase_power_w": phase,
        "phase_export_w": None if phase is None else max(0.0, -phase),
        "cap_w": None if cap_w is None else round(float(cap_w), 1),
        "measured_output_used": bool(measured_output_used),
    }
