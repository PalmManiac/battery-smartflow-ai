"""Build a user-facing, explicitly provisional 24- or 48-hour operation plan."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from math import isfinite
from typing import Any

from homeassistant.util import dt as dt_util


def _local_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    try:
        return dt_util.as_local(value).replace(microsecond=0).isoformat()
    except (TypeError, ValueError):
        return None


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) else None


def _overlaps_day(
    start: datetime | None,
    end: datetime | None,
    day_start: datetime,
    day_end: datetime,
) -> tuple[datetime, datetime] | None:
    if start is None or end is None:
        return None
    start_local = dt_util.as_local(start)
    end_local = dt_util.as_local(end)
    clipped_start = max(start_local, day_start)
    clipped_end = min(end_local, day_end)
    return (clipped_start, clipped_end) if clipped_start < clipped_end else None


def build_operation_plan(
    *,
    now: datetime,
    price_points: Iterable[Any],
    price_unit: str,
    current_soc_pct: float | None,
    soc_min_pct: float | None,
    soc_max_pct: float | None,
    charge_start: datetime | None,
    charge_end: datetime | None,
    charge_source: str | None,
    charge_committed: bool,
    charge_target_soc_pct: float | None,
    charge_energy_kwh: float | None,
    discharge_threshold: float | None,
    allow_discharge_forecast: bool,
    active_action: str | None,
) -> dict[str, Any]:
    """Return normalized timeline data without claiming future discharge is fixed."""

    now_local = dt_util.as_local(now)
    day_start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    today_end = day_start + timedelta(days=1)
    tomorrow_end = today_end + timedelta(days=1)
    price_point_list = tuple(price_points)
    tomorrow_available = any(
        _number(getattr(point, "price", None)) is not None
        and isinstance(getattr(point, "start", None), datetime)
        and isinstance(getattr(point, "end", None), datetime)
        and _overlaps_day(
            getattr(point, "start", None),
            getattr(point, "end", None),
            today_end,
            tomorrow_end,
        )
        is not None
        for point in price_point_list
    )
    view_days = 2 if tomorrow_available else 1
    day_end = tomorrow_end if tomorrow_available else today_end

    prices: list[dict[str, Any]] = []
    for point in price_point_list:
        price = _number(getattr(point, "price", None))
        start = getattr(point, "start", None)
        end = getattr(point, "end", None)
        if (
            price is None
            or not isinstance(start, datetime)
            or not isinstance(end, datetime)
        ):
            continue
        overlap = _overlaps_day(start, end, day_start, day_end)
        if overlap is None:
            continue
        prices.append(
            {
                "start": _local_iso(overlap[0]),
                "end": _local_iso(overlap[1]),
                "price": round(price, 6),
            }
        )
    prices.sort(
        key=lambda point: (
            dt_util.parse_datetime(point["start"]).timestamp()
            if dt_util.parse_datetime(point["start"]) is not None
            else 0.0
        )
    )

    charging_windows: list[dict[str, Any]] = []
    charge_overlap = _overlaps_day(charge_start, charge_end, day_start, day_end)
    if charge_overlap is not None:
        charging_windows.append(
            {
                "start": _local_iso(charge_overlap[0]),
                "end": _local_iso(charge_overlap[1]),
                "source": str(charge_source or "learned_plan"),
                "kind": "committed" if charge_committed else "planned",
                "target_soc_pct": _number(charge_target_soc_pct),
                "energy_kwh": _number(charge_energy_kwh),
            }
        )

    discharging_windows: list[dict[str, Any]] = []
    threshold = _number(discharge_threshold)
    if allow_discharge_forecast and threshold is not None:
        for point in prices:
            if point["price"] < threshold:
                continue
            start = dt_util.parse_datetime(point["start"])
            end = dt_util.parse_datetime(point["end"])
            if start is None or end is None or end <= now_local:
                continue
            start = max(start, now_local)
            if discharging_windows:
                previous = discharging_windows[-1]
                previous_end = dt_util.parse_datetime(previous["end"])
                if previous_end is not None and start <= previous_end + timedelta(
                    seconds=1
                ):
                    previous["end"] = _local_iso(end)
                    previous["max_price"] = max(
                        float(previous["max_price"]), point["price"]
                    )
                    continue
            discharging_windows.append(
                {
                    "start": _local_iso(start),
                    "end": _local_iso(end),
                    "kind": "price_forecast",
                    "threshold": threshold,
                    "max_price": point["price"],
                    "is_forecast": True,
                }
            )

    def upcoming(windows: list[dict[str, Any]], action: str) -> list[dict[str, Any]]:
        result = []
        for window in windows:
            end = dt_util.parse_datetime(window.get("end", ""))
            start = dt_util.parse_datetime(window.get("start", ""))
            if end is None or start is None or end <= now_local:
                continue
            effective_start = max(start, now_local)
            result.append(
                {
                    **window,
                    "action": action,
                    "start": _local_iso(effective_start),
                    "start_dt": effective_start,
                }
            )
        return result

    next_action: dict[str, Any] = {
        "type": "none",
        "state": "none",
        "start": None,
        "end": None,
        "is_forecast": False,
    }
    if active_action in {"charging", "discharging"}:
        active_windows = (
            charging_windows if active_action == "charging" else discharging_windows
        )
        active_window = next(
            (
                window
                for window in active_windows
                if (window_start := dt_util.parse_datetime(window.get("start", "")))
                is not None
                and (window_end := dt_util.parse_datetime(window.get("end", "")))
                is not None
                and window_start <= now_local < window_end
            ),
            None,
        )
        next_action = {
            "type": "charge" if active_action == "charging" else "discharge",
            "state": f"{active_action}_active",
            "start": _local_iso(now_local),
            "end": active_window.get("end") if active_window else None,
            "is_forecast": False,
            "target_soc_pct": (
                active_window.get("target_soc_pct") if active_window else None
            ),
        }
    else:
        candidates = upcoming(charging_windows, "charge") + upcoming(
            discharging_windows, "discharge"
        )
        candidates.sort(key=lambda item: item["start_dt"])
        if candidates:
            selected = candidates[0]
            next_action = {
                "type": selected["action"],
                "state": selected["action"],
                "start": selected.get("start"),
                "end": selected.get("end"),
                "is_forecast": selected.get("kind") == "price_forecast",
                "target_soc_pct": selected.get("target_soc_pct"),
                "energy_kwh": selected.get("energy_kwh"),
                "threshold": selected.get("threshold"),
            }

    status = (
        "available"
        if prices
        or charging_windows
        or discharging_windows
        or active_action in {"charging", "discharging"}
        else "no_data"
    )
    return {
        "status": status,
        "updated_at": _local_iso(now_local),
        "day_start": _local_iso(day_start),
        "day_end": _local_iso(day_end),
        "next_day_start": _local_iso(today_end),
        "view_days": view_days,
        "price_unit": str(price_unit or ""),
        "current_soc_pct": _number(current_soc_pct),
        "soc_min_pct": _number(soc_min_pct),
        "soc_max_pct": _number(soc_max_pct),
        "prices": prices,
        "charging_windows": charging_windows,
        "discharging_windows": discharging_windows,
        "next_action": next_action,
    }
