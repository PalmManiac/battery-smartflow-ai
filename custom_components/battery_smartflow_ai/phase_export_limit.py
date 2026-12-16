"""Optional per-phase export limit enforced as a discharge cap.

Some installations connect the battery inverter to a single phase. A
net-metering meter only sees the sum of all phases, so with heavy loads on
the other phases the battery phase may export far more than allowed (e.g.
800 W for plug-in systems) while the total grid power is still around 0 W.

All measurements (grid import/export, PV surplus, house load) stay real. The
limit is enforced only on the device command: the output limit is capped to

    cap = last_output + (allowed_export - measured_phase_export)

with ``allowed_export = limit - buffer``. Applied every cycle this converges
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
) -> float | None:
    """Return the maximum output limit for this cycle, or ``None`` if disabled.

    ``phase_power_w`` is the signed power of the battery phase
    (positive = import, negative = export). If the phase reading is invalid,
    no calculation is done and the output is capped to the user-defined
    ``fallback_output_w`` (default 800 W).
    """

    allowed = allowed_phase_export_w(limit_w, buffer_w)
    if allowed is None:
        return None
    phase = _finite(phase_power_w)
    if phase is None:
        fallback = _finite(fallback_output_w)
        return max(0.0, fallback if fallback is not None else 800.0)
    last_output = max(0.0, _finite(last_output_w) or 0.0)
    # phase < 0 is export; headroom = allowed - export = allowed + phase.
    return max(0.0, last_output + allowed + phase)
