"""Optional per-phase export limit for the grid reading.

Some installations connect the battery inverter to a single phase. A
saldierender (net-metering) meter only sees the sum of all phases, so the
controller happily discharges until the *total* grid power reaches zero.
On the battery phase this can mean a large export while the other phases
import, which may violate a per-phase feed-in limit (e.g. 800 W for
plug-in systems).

The limit is applied by shifting the grid reading that the controller sees:

    effective = min(total, phase + limit - buffer)

As long as the battery phase exports less than ``limit - buffer`` the total
reading wins and nothing changes (maximum self-consumption). Once the phase
would export more, the phase term becomes the smaller one and the controller
regulates it to ``-(limit - buffer)`` W on that phase instead of 0 W total.
"""

from __future__ import annotations

import math


def apply_phase_export_limit(
    import_w: float | None,
    export_w: float | None,
    phase_power_w: float | None,
    limit_w: float,
    buffer_w: float = 0.0,
) -> tuple[float | None, float | None]:
    """Return the (import_w, export_w) pair limited to the phase export.

    ``phase_power_w`` is the signed power of the battery phase
    (positive = import, negative = export). ``limit_w`` <= 0 disables the
    limit. An invalid phase reading returns ``(None, None)`` so the regular
    grid-sensor grace handling applies instead of silently dropping the limit.
    """

    if import_w is None or export_w is None:
        return import_w, export_w
    try:
        limit = float(limit_w)
        buffer = max(0.0, float(buffer_w or 0.0))
    except (TypeError, ValueError):
        return import_w, export_w
    if not math.isfinite(limit) or limit <= 0.0:
        return import_w, export_w
    if phase_power_w is None:
        return None, None
    try:
        phase = float(phase_power_w)
    except (TypeError, ValueError):
        return None, None
    if not math.isfinite(phase):
        return None, None

    total = float(import_w) - float(export_w)
    allowed_phase_export = max(0.0, limit - buffer)
    effective = min(total, phase + allowed_phase_export)
    if effective >= 0.0:
        return effective, 0.0
    return 0.0, -effective
