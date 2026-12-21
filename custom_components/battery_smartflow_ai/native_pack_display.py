"""Presentation-only direction fallback for sparse legacy pack reports.

Never use this estimate for control, safety, energy accounting or regulation.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from math import isfinite

from .core.models.states import MeasuredValue
from .hardware.zendure.pack_inventory import LEGACY_GROUPED_PACK_MODELS

_MAX_AGE_SECONDS = 30


@dataclass(frozen=True, slots=True)
class PackDisplayDirection:
    """A display estimate, separate from the normalized measurements."""

    charge_w: float
    discharge_w: float
    observed_at: datetime
    source: str = "system_direction"
    confidence: str = "inferred"


def _fresh_number(value: MeasuredValue | None, now: datetime) -> float | None:
    if value is None or not value.valid or value.observed_at is None:
        return None
    try:
        age = (now - value.observed_at).total_seconds()
    except TypeError:
        return None
    number = value.value
    if (
        not 0 <= age <= _MAX_AGE_SECONDS
        or isinstance(number, bool)
        or not isinstance(number, (int, float))
        or not isfinite(number)
    ):
        return None
    return float(number)


def infer_pack_display_direction(
    *,
    model: str | None,
    online: bool,
    system: Mapping[str, MeasuredValue],
    pack: Mapping[str, MeasuredValue],
    now: datetime,
) -> PackDisplayDirection | None:
    """Infer direction only for a fresh magnitude and unambiguous same-system flow."""
    model_key = "".join(c for c in (model or "").casefold() if c.isalnum())
    if not online or model_key not in LEGACY_GROUPED_PACK_MODELS:
        return None
    magnitude = _fresh_number(pack.get("reported_power_w"), now)
    charge = _fresh_number(system.get("charge_power_w"), now)
    discharge = _fresh_number(system.get("discharge_power_w"), now)
    if magnitude is None or magnitude <= 0 or charge is None or discharge is None:
        return None
    if charge < 0 or discharge < 0 or (charge > 0) == (discharge > 0):
        return None
    active = charge if charge > 0 else discharge
    if magnitude > active + max(5.0, active * 0.2):
        return None
    # Explicit pack state or current takes precedence over system direction.
    state = _fresh_number(pack.get("state_code"), now)
    current = _fresh_number(pack.get("current_a"), now)
    if state is not None and state != (1 if charge > 0 else 2):
        return None
    if current is not None and (current < 0 if charge > 0 else current > 0):
        return None
    # Do not replace an already usable directional measurement.
    if (
        _fresh_number(pack.get("charge_power_w"), now) is not None
        or _fresh_number(pack.get("discharge_power_w"), now) is not None
    ):
        return None
    observed_at = pack["reported_power_w"].observed_at
    if observed_at is None:
        return None
    return PackDisplayDirection(
        magnitude if charge > 0 else 0.0,
        magnitude if discharge > 0 else 0.0,
        observed_at,
    )
