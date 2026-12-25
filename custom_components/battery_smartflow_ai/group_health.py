"""Group-specific SoC settings and conservative battery health summaries."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from math import isfinite

CONF_GROUP_SOC_LIMITS = "group_soc_limits"


def valid_soc_limits(low, high):
    """Return a valid pair of operational SoC limits, or None."""
    try:
        if isinstance(low, bool) or isinstance(high, bool):
            return None
        low, high = float(low), float(high)
    except (TypeError, ValueError, OverflowError):
        return None
    return (low, high) if isfinite(low) and isfinite(high) and 0 <= low < high <= 100 else None


def group_soc_limits(settings, group_id, default_min, default_max):
    """Use group overrides when present, otherwise the existing instance settings."""
    record = settings.get(group_id, {}) if isinstance(settings, Mapping) else {}
    if not isinstance(record, Mapping):
        record = {}
    pair = valid_soc_limits(record.get("min", default_min), record.get("max", default_max))
    return pair or (float(default_min), float(default_max))


def selected_group_soc_limits(groups, selected, settings, default_min, default_max):
    """Apply overrides only for the selected member of an enabled group."""
    for group_id, group in groups.items():
        if group.get("control_enabled") is True and selected in group.get("members", ()):
            return group_soc_limits(settings, group_id, default_min, default_max)
    return default_min, default_max


def group_health_metrics(members: Sequence[str], readings: Mapping) -> dict:
    """Aggregate only when every member has complete, fresh battery-pack readings."""
    result = {"battery_max_temperature_c": None, "battery_min_cell_voltage_v": None}
    if not members or len(set(members)) != len(members):
        return result
    for key, source, aggregate in (
        ("battery_max_temperature_c", "temperature_c", max),
        ("battery_min_cell_voltage_v", "cell_min_v", min),
    ):
        values = []
        for member in members:
            packs = readings.get(member)
            if not isinstance(packs, Sequence) or not packs:
                break
            for pack in packs:
                value = pack.get(source) if isinstance(pack, Mapping) else None
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
                    break
                if source == "cell_min_v" and value <= 0:
                    break
                values.append(value)
            else:
                continue
            break
        else:
            if values:
                result[key] = round(aggregate(values), 3)
    return result


def group_system_temperature(members, systems, *, now: datetime, max_age_s=180):
    """Return the highest fresh system temperature and its source when complete."""
    if not members or len(set(members)) != len(members):
        return None, None
    readings = []
    for member in members:
        system = systems.get(member)
        if system is None or not system.online:
            return None, None
        measured = system.measurements.get("temperature_c")
        if measured is None or not measured.valid or measured.observed_at is None:
            return None, None
        try:
            age = (now - measured.observed_at).total_seconds()
            value = float(measured.value)
        except (TypeError, ValueError, OverflowError):
            return None, None
        if isinstance(measured.value, bool) or not isfinite(value) or not 0 <= age <= max_age_s:
            return None, None
        readings.append((value, system.public_id, system.display_name))
    highest = max(readings, key=lambda item: (item[0], item[1]))
    return round(highest[0], 3), {
        "hottest_system_id": highest[1],
        "hottest_system_name": highest[2],
        "temperatures_c": {public_id: round(value, 3) for value, public_id, _ in readings},
    }
