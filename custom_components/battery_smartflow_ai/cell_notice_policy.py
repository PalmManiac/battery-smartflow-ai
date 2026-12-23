"""Coalesce cell protection notices independently of protection decisions."""
from __future__ import annotations

from typing import Any

VOLTAGE_RECOVERY_S = 300
REST_CONFIRM_S = 120
POWER_DEADBAND_W = 50
MAX_OBSERVATION_GAP_S = 60
DEFAULT_NOTICE_INTERVAL_MIN = 60
DEFAULT_IDLE_WARNING_V = 3.15
DEFAULT_IDLE_CRITICAL_V = 3.10

_VOLTAGE_SEVERITY = {"cell_taper": 1, "cell_warning": 2, "cell_cutoff": 3}


def operating_state(previous: dict[str, Any], *, now: float, charge_w: float | None,
                    discharge_w: float | None) -> str:
    """Classify fresh power readings; require sustained low power for idle."""
    last = previous.get("operating_observed_at")
    if last is None or not 0 <= now - last <= MAX_OBSERVATION_GAP_S:
        previous.pop("rest_since", None)
    previous["operating_observed_at"] = now
    if charge_w is None or discharge_w is None:
        previous.pop("rest_since", None)
        return "unknown"
    if discharge_w > POWER_DEADBAND_W and charge_w > POWER_DEADBAND_W:
        previous.pop("rest_since", None)
        return "unknown"
    if discharge_w > POWER_DEADBAND_W or charge_w > POWER_DEADBAND_W:
        previous.pop("rest_since", None)
        return "discharging" if discharge_w > POWER_DEADBAND_W else "charging"
    since = previous.setdefault("rest_since", now)
    if now < since:
        previous["rest_since"] = now
        return "idle_pending"
    return "idle" if now - since >= REST_CONFIRM_S else "idle_pending"


def filter_notices(
    policy: dict[str, Any], events: list[dict[str, Any]], *, now: float,
    cell_v: float | None, recovery_v: float, interval_min: float,
) -> list[dict[str, Any]]:
    """Suppress repeated notices during one voltage incident and rate-limit new ones.

    Escalations are always delivered. Recovery requires fresh, stable voltage.
    This function never changes the protection state or discharge limits.
    """
    last_observed = policy.get("voltage_observed_at")
    if last_observed is None or not 0 <= now - last_observed <= MAX_OBSERVATION_GAP_S:
        policy.pop("recovery_since", None)
    policy["voltage_observed_at"] = now
    if cell_v is not None and cell_v >= recovery_v:
        since = policy.setdefault("recovery_since", now)
        if now < since:
            policy["recovery_since"] = now
        elif now - since >= VOLTAGE_RECOVERY_S:
            policy["voltage_peak"] = 0
    else:
        policy.pop("recovery_since", None)
    accepted = []
    interval_s = max(0.0, float(interval_min)) * 60
    for event in events:
        kind = str(event.get("kind", ""))
        severity = _VOLTAGE_SEVERITY.get(kind)
        if severity is not None:
            peak = int(policy.get("voltage_peak", 0))
            last = policy.get("voltage_last_at")
            last_severity = int(policy.get("voltage_last_severity", 0))
            escalation = (peak > 0 and severity > peak) or (
                peak == 0 and last is not None and severity > last_severity
            )
            due = last is None or now < last or now - last >= interval_s
            policy["voltage_peak"] = max(peak, severity)
            if not escalation and (peak > 0 or not due):
                continue
            policy["voltage_last_at"] = now
            policy["voltage_last_severity"] = severity
        else:
            last_by_kind = policy.setdefault("last_by_kind", {})
            last = last_by_kind.get(kind)
            if last is not None and 0 <= now - last < interval_s:
                continue
            last_by_kind[kind] = now
        accepted.append(event)
    return accepted


def needs_ha_notification(event: dict[str, Any]) -> bool:
    """Only serious events warrant a Home Assistant notification."""
    return (event.get("kind") in {"cell_cutoff", "bms_protection", "idle_cell_critical"}
            or (event.get("kind") == "soc_drop" and bool(event.get("corroborated"))))


def idle_voltage_events(
    policy: dict[str, Any], *, now: float, state: str, cell_v: float | None,
    warning_v: float, critical_v: float,
) -> list[dict[str, Any]]:
    """Observe stable idle voltage without issuing battery control commands."""
    if state != "idle" or cell_v is None:
        policy.pop("idle_level", None)
        return []
    level = 2 if cell_v <= critical_v else 1 if cell_v <= warning_v else 0
    previous = int(policy.get("idle_level", 0))
    # Hysteresis prevents noise around a threshold from repeatedly escalating.
    if previous == 2 and cell_v < critical_v + 0.02:
        level = 2
    elif previous >= 1 and level == 0 and cell_v < warning_v + 0.02:
        level = 1
    policy["idle_level"] = level
    if level <= previous:
        return []
    return [{"kind": "idle_cell_critical" if level == 2 else "idle_cell_warning",
             "at": now, "cell_v": cell_v, "idle_warning_v": warning_v,
             "idle_critical_v": critical_v}]
