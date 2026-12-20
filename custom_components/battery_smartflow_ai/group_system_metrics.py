"""Read-only group telemetry and persistent energy totals for virtual devices."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

POWER_KEYS = (
    "charge_power_w", "discharge_power_w", "ac_input_power_w", "ac_output_power_w",
    "pv_power_w", "offgrid_power_w", "power_w",
)
ENERGY_KEYS = ("charged_energy_kwh", "discharged_energy_kwh", "pv_energy_kwh")
CAPACITY_KEYS = ("capacity_kwh", "available_energy_kwh")
GROUP_METRIC_KEYS = (*POWER_KEYS, *ENERGY_KEYS, *CAPACITY_KEYS, "soc_pct")


def _number(measurement: Any) -> float | None:
    if measurement is None or not getattr(measurement, "valid", False):
        return None
    value = getattr(measurement, "value", None)
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def group_system_metrics(
    members: Sequence[str], systems: Mapping[str, Any], ledger: dict[str, Any]
) -> dict[str, float | int | None]:
    """Aggregate each physical system once, preserving gaps and energy history.

    ``systems`` contains native overview objects keyed by the configured device ID.
    The ledger is persisted per group. New members contribute future increments
    after the first complete snapshot, so membership changes cannot reset totals.
    """
    members = tuple(dict.fromkeys(members))
    result: dict[str, float | int | None] = dict.fromkeys(GROUP_METRIC_KEYS)
    result["member_count"] = len(members)
    result["missing_member_count"] = sum(member not in systems for member in members)
    if not members:
        for key in ENERGY_KEYS:
            if isinstance(ledger.get(key), dict):
                ledger[key]["last"] = {}
        return result

    def value(member: str, key: str) -> float | None:
        system = systems.get(member)
        if system is None or (key in POWER_KEYS and not getattr(system, "online", False)):
            return None
        return _number(getattr(system, "measurements", {}).get(key))

    for key in (*POWER_KEYS, *CAPACITY_KEYS):
        values = [value(member, key) for member in members]
        if all(item is not None for item in values):
            result[key] = round(sum(values), 3)

    capacities = [value(member, "capacity_kwh") for member in members]
    socs = [value(member, "soc_pct") if getattr(systems.get(member), "online", False)
            else None for member in members]
    if (all(c is not None and c > 0 for c in capacities)
            and all(s is not None and 0 <= s <= 100 for s in socs)):
        result["soc_pct"] = round(sum(c * s for c, s in zip(capacities, socs)) / sum(capacities), 1)

    for key in ENERGY_KEYS:
        readings = {member: value(member, key) for member in members}
        record = ledger.get(key)
        total = record.get("total") if isinstance(record, dict) else None
        if (
            not isinstance(record, dict) or not record.get("initialized")
            or isinstance(total, bool) or not isinstance(total, (int, float))
            or not math.isfinite(total) or total < 0
        ):
            if any(v is None or v < 0 for v in readings.values()):
                continue
            record = {"initialized": True, "total": sum(readings.values()), "last": dict(readings)}
            ledger[key] = record
        else:
            last = record.get("last")
            last = dict(last) if isinstance(last, dict) else {}
            last = {member: previous for member, previous in last.items() if member in readings}
            for member, current in readings.items():
                if current is None or current < 0:
                    continue
                previous = last.get(member)
                if isinstance(previous, (int, float)) and math.isfinite(previous) and current >= previous:
                    record["total"] += current - previous
                # A reset or a newly added member establishes a new baseline.
                last[member] = current
            record["last"] = last
        result[key] = round(float(record["total"]), 3)
    return result
