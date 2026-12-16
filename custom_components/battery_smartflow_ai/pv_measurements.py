"""Resolve a complete configured PV scope without silently changing sources."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class PVMeasurement:
    """The selected PV total and the availability of its individual sources."""

    power_w: float | None
    source: str
    readings: tuple[dict[str, Any], ...]

    @property
    def partial_power_w(self) -> float | None:
        """Return the known subtotal only when external measurements are incomplete."""
        if self.source != "external_incomplete":
            return None
        values = [reading["power_w"] for reading in self.readings if reading["power_w"] is not None]
        total = sum(values) if values else None
        return total if total is not None and math.isfinite(total) else None


def _finite_power(value: Any) -> float | None:
    try:
        power = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return power if math.isfinite(power) else None


def normalize_pv_reading(raw: Any, unit: str | None) -> Any:
    """Normalize power sensors to watts while preserving missing-state diagnostics."""
    power = _finite_power(raw)
    if power is None:
        return raw
    factors = {None: 1.0, "": 1.0, "W": 1.0, "kW": 1000.0, "MW": 1_000_000.0, "mW": 0.001}
    if unit not in factors:
        return "invalid_unit"
    return power * factors[unit]


def resolve_pv_measurement(
    sources: Sequence[tuple[str, Any]], *, native_power_w: float | None
) -> PVMeasurement:
    """Use native telemetry only if no external PV scope was configured."""

    readings = []
    for entity_id, raw in sources:
        power = _finite_power(raw)
        if power is not None:
            status = "valid"
        elif raw is None:
            status = "missing"
        elif str(raw).strip().lower() in {"unknown", "unavailable"}:
            status = str(raw).strip().lower()
        else:
            status = "invalid"
        readings.append({"entity_id": entity_id, "status": status, "power_w": power})
    if readings:
        if any(reading["power_w"] is None for reading in readings):
            return PVMeasurement(None, "external_incomplete", tuple(readings))
        total = sum(reading["power_w"] for reading in readings)
        if not math.isfinite(total):
            return PVMeasurement(None, "external_invalid_total", tuple(readings))
        return PVMeasurement(total, "external", tuple(readings))
    native = _finite_power(native_power_w)
    return PVMeasurement(native, "native" if native is not None else "unavailable", ())
