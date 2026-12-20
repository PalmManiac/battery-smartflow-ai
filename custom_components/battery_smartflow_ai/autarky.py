"""Conservative household autonomy accounting and source attribution."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from math import isfinite
from typing import Any

_PERIODS = ("today", "week", "month", "quarter", "year")
_MAX_INTERVAL_SECONDS = 300.0


def native_direct_pv_power(
    readings: list[tuple[float, float, float, float]],
) -> float | None:
    """Sum measured direct AC output per device, excluding battery flows.

    Each tuple contains native PV, battery charge, battery discharge and AC
    output. Missing or invalid measurements make the total unavailable.
    """
    total = 0.0
    try:
        for pv, charge, discharge, ac in readings:
            values = tuple(float(value) for value in (pv, charge, discharge, ac))
            if any(not isfinite(value) or value < 0 for value in values):
                return None
            pv, charge, discharge, ac = values
            total += min(max(0.0, pv - charge), max(0.0, ac - discharge))
    except (TypeError, ValueError, OverflowError):
        return None
    return total if isfinite(total) else None


def aggregate_charge_sources(
    *,
    total_charge_w: float,
    measured_charge_w: float,
    pricing: Any | None,
    grid_import_w: float,
    grid_export_w: float,
) -> tuple[float, float]:
    """Attribute total measured charging, falling back conservatively.

    The supplied pricing sample should describe the measured total charge
    across the group. If no measured split is available, charging during a
    material grid import is treated as grid charging. This conservative split
    keeps grid charging out of the direct-PV-to-home estimate.
    """

    try:
        total = max(0.0, float(total_charge_w))
        measured = max(0.0, float(measured_charge_w))
    except (TypeError, ValueError):
        return 0.0, 0.0
    if not isfinite(total) or not isfinite(measured) or total <= 0.0:
        return 0.0, 0.0

    if pricing is not None and bool(getattr(pricing, "active", False)):
        try:
            grid_part = max(0.0, float(pricing.grid_part_w))
            pv_part = max(0.0, float(pricing.pv_part_w))
        except (AttributeError, TypeError, ValueError):
            grid_part = pv_part = 0.0
        priced_total = grid_part + pv_part
        if priced_total > 0.0 and measured > 0.0:
            grid_ratio = min(1.0, grid_part / priced_total)
            grid_total = total * grid_ratio
            return grid_total, total - grid_total

    try:
        import_w = max(0.0, float(grid_import_w))
        export_w = max(0.0, float(grid_export_w))
    except (TypeError, ValueError):
        import_w = export_w = 0.0
    if export_w >= 40.0 or import_w <= 60.0:
        return 0.0, total
    return total, 0.0


def household_source_power(
    *,
    house_load_w: float,
    pv_w: float,
    grid_import_w: float,
    grid_export_w: float,
    battery_charge_w: float,
    battery_discharge_w: float,
    grid_charge_w: float,
    pv_charge_w: float,
) -> tuple[float, float]:
    """Return conservative direct-PV-to-home and battery-to-home power."""

    house = max(0.0, float(house_load_w))
    pv = max(0.0, float(pv_w))
    grid_import = max(0.0, float(grid_import_w))
    grid_export = max(0.0, float(grid_export_w))
    charge = max(0.0, float(battery_charge_w))
    discharge = max(0.0, float(battery_discharge_w))
    grid_charge = min(charge, max(0.0, float(grid_charge_w)))
    pv_charge = min(max(0.0, charge - grid_charge), max(0.0, float(pv_charge_w)))

    battery_to_grid = min(discharge, grid_export)
    pv_to_grid = max(0.0, grid_export - battery_to_grid)
    direct_pv = min(
        house,
        max(0.0, pv - pv_to_grid - pv_charge),
    )
    direct_grid = min(
        house,
        max(0.0, grid_import - grid_charge),
    )
    battery_to_home = min(
        max(0.0, discharge - battery_to_grid),
        max(0.0, house - direct_pv - direct_grid),
    )
    return direct_pv, battery_to_home


class AutarkyAccumulator:
    """Persist current and calendar-period grid-independence percentages.

    Battery discharge counts as supply independent of the grid at the time it
    serves household load. Grid charging is counted as grid consumption in the
    interval when it occurs. Period totals net grid charging against battery
    discharge only inside the same selected calendar period.
    """

    STATE_VERSION = 2

    def __init__(
        self,
        *,
        day_timezone: tzinfo = UTC,
        max_interval_seconds: float = _MAX_INTERVAL_SECONDS,
    ) -> None:
        maximum = float(max_interval_seconds)
        if not isfinite(maximum) or maximum <= 0.0:
            raise ValueError("max_interval_seconds must be finite and positive")
        self._day_timezone = day_timezone
        self._max_interval_seconds = maximum
        self._last_sample_at: datetime | None = None
        self._periods: dict[str, dict[str, float | str | None]] = {
            period: {
                "key": None,
                "load_kwh": 0.0,
                "direct_pv_kwh": 0.0,
                "battery_to_home_kwh": 0.0,
                "grid_charge_kwh": 0.0,
            }
            for period in _PERIODS
        }

    @classmethod
    def from_state(
        cls,
        raw: Mapping[str, Any] | None,
        *,
        day_timezone: tzinfo = UTC,
        max_interval_seconds: float = _MAX_INTERVAL_SECONDS,
    ) -> AutarkyAccumulator:
        """Restore matching period totals without backfilling downtime."""

        accumulator = cls(
            day_timezone=day_timezone,
            max_interval_seconds=max_interval_seconds,
        )
        if not isinstance(raw, Mapping) or raw.get("version") != cls.STATE_VERSION:
            return accumulator
        try:
            period_state = raw.get("periods")
            if isinstance(period_state, Mapping):
                for period in _PERIODS:
                    item = period_state.get(period)
                    if not isinstance(item, Mapping):
                        continue
                    accumulator._periods[period] = {
                        "key": str(item["key"]) if item.get("key") else None,
                        "load_kwh": _finite_nonnegative(item.get("load_kwh")),
                        "direct_pv_kwh": _finite_nonnegative(
                            item.get("direct_pv_kwh")
                        ),
                        "battery_to_home_kwh": _finite_nonnegative(
                            item.get("battery_to_home_kwh")
                        ),
                        "grid_charge_kwh": _finite_nonnegative(
                            item.get("grid_charge_kwh")
                        ),
                    }
        except (TypeError, ValueError):
            return cls(
                day_timezone=day_timezone,
                max_interval_seconds=max_interval_seconds,
            )
        # The prior timestamp is intentionally ignored so HA downtime is not
        # added. A fresh sample begins a new bounded measurement interval.
        accumulator._last_sample_at = None
        return accumulator

    def add_sample(
        self,
        *,
        sampled_at: datetime,
        valid: bool,
        house_load_w: float,
        direct_pv_to_home_w: float,
        battery_to_home_w: float,
        grid_charge_w: float,
    ) -> dict[str, float | None]:
        """Record one valid power sample and return the six display values."""

        if sampled_at.tzinfo is None or sampled_at.utcoffset() is None:
            raise ValueError("sampled_at must be timezone-aware")
        self._ensure_periods(sampled_at.astimezone(self._day_timezone))

        if not valid:
            self._last_sample_at = None
            return self.values(current=None)

        house = _finite_nonnegative(house_load_w)
        direct_pv = min(house, _finite_nonnegative(direct_pv_to_home_w))
        battery_home = min(
            max(0.0, house - direct_pv),
            _finite_nonnegative(battery_to_home_w),
        )
        grid_charge = _finite_nonnegative(grid_charge_w)

        previous = self._last_sample_at
        if previous is not None:
            sampled_at_utc = sampled_at.astimezone(UTC)
            previous_utc = previous.astimezone(UTC)
            elapsed = (sampled_at_utc - previous_utc).total_seconds()
            if elapsed <= 0.0:
                return self.values(
                    current=self._current_pct(
                        house, direct_pv, battery_home, grid_charge
                    )
                )
            accounted = min(elapsed, self._max_interval_seconds)
            interval_start = sampled_at_utc - timedelta(seconds=accounted)
            self._accumulate_periods(
                interval_start,
                sampled_at,
                house_load_w=house,
                direct_pv_w=direct_pv,
                battery_to_home_w=battery_home,
                grid_charge_w=grid_charge,
            )

        current_pct = self._current_pct(
            house, direct_pv, battery_home, grid_charge
        )
        self._last_sample_at = sampled_at
        return self.values(current=current_pct)

    def values(self, *, current: float | None = None) -> dict[str, float | None]:
        """Return rounded current and current-period autonomy percentages."""

        result: dict[str, float | None] = {"autarky_now_pct": current}
        for period in _PERIODS:
            item = self._periods[period]
            house_load = _finite_nonnegative(item.get("load_kwh"))
            direct_pv = _finite_nonnegative(item.get("direct_pv_kwh"))
            battery_to_home = _finite_nonnegative(
                item.get("battery_to_home_kwh")
            )
            grid_charge = _finite_nonnegative(item.get("grid_charge_kwh"))
            total_consumption = house_load + grid_charge
            independent = direct_pv + max(0.0, battery_to_home - grid_charge)
            percentage = (
                100.0 * independent / total_consumption
                if total_consumption > 0.000001
                else 0.0
            )
            key = (
                "autarky_today_pct"
                if period == "today"
                else f"autarky_{period}_pct"
            )
            result[key] = round(min(100.0, max(0.0, percentage)), 1)
        return result

    def to_state(self) -> dict[str, Any]:
        """Serialize time-period totals under the current accounting model."""

        return {
            "version": self.STATE_VERSION,
            "periods": {
                period: {
                    "key": self._periods[period]["key"],
                    "load_kwh": self._periods[period]["load_kwh"],
                    "direct_pv_kwh": self._periods[period]["direct_pv_kwh"],
                    "battery_to_home_kwh": self._periods[period][
                        "battery_to_home_kwh"
                    ],
                    "grid_charge_kwh": self._periods[period]["grid_charge_kwh"],
                }
                for period in _PERIODS
            },
        }

    def _current_pct(
        self,
        house_load_w: float,
        direct_pv_to_home_w: float,
        battery_to_home_w: float,
        grid_charge_w: float,
    ) -> float:
        house = _finite_nonnegative(house_load_w)
        total_consumption = house + _finite_nonnegative(grid_charge_w)
        if total_consumption <= 0.0:
            return 0.0
        independent = (
            _finite_nonnegative(direct_pv_to_home_w)
            + _finite_nonnegative(battery_to_home_w)
        )
        return round(
            min(100.0, max(0.0, 100.0 * independent / total_consumption)), 1
        )

    def _accumulate_periods(
        self,
        start: datetime,
        end: datetime,
        *,
        house_load_w: float,
        direct_pv_w: float,
        battery_to_home_w: float,
        grid_charge_w: float,
    ) -> None:
        cursor = start.astimezone(UTC)
        end_utc = end.astimezone(UTC)
        while cursor < end_utc:
            local = cursor.astimezone(self._day_timezone)
            self._ensure_periods(local)
            next_boundary = min(
                self._next_period_boundary(local, period)
                for period in _PERIODS
            ).astimezone(UTC)
            if next_boundary <= cursor:
                next_boundary = end_utc
            segment_end = min(end_utc, next_boundary)
            seconds = max(0.0, (segment_end - cursor).total_seconds())
            if seconds <= 0.0:
                break
            kwh_factor = seconds / 3_600_000.0
            load_kwh = house_load_w * kwh_factor
            direct_pv_kwh = direct_pv_w * kwh_factor
            battery_to_home_kwh = battery_to_home_w * kwh_factor
            grid_charge_kwh = grid_charge_w * kwh_factor
            for period in _PERIODS:
                item = self._periods[period]
                item["load_kwh"] = _finite_nonnegative(item.get("load_kwh")) + load_kwh
                item["direct_pv_kwh"] = (
                    _finite_nonnegative(item.get("direct_pv_kwh"))
                    + direct_pv_kwh
                )
                item["battery_to_home_kwh"] = (
                    _finite_nonnegative(item.get("battery_to_home_kwh"))
                    + battery_to_home_kwh
                )
                item["grid_charge_kwh"] = (
                    _finite_nonnegative(item.get("grid_charge_kwh"))
                    + grid_charge_kwh
                )
            cursor = segment_end

    def _ensure_periods(self, local: datetime) -> None:
        keys = _period_keys(local)
        for period, key in keys.items():
            if self._periods[period].get("key") != key:
                self._periods[period] = {
                    "key": key,
                    "load_kwh": 0.0,
                    "direct_pv_kwh": 0.0,
                    "battery_to_home_kwh": 0.0,
                    "grid_charge_kwh": 0.0,
                }

    def _next_period_boundary(self, local: datetime, period: str) -> datetime:
        current_date = local.date()
        if period == "today":
            next_date = current_date + timedelta(days=1)
        elif period == "week":
            next_date = current_date + timedelta(days=7 - current_date.weekday())
        elif period == "month":
            next_date = date(
                current_date.year + (1 if current_date.month == 12 else 0),
                1 if current_date.month == 12 else current_date.month + 1,
                1,
            )
        elif period == "quarter":
            next_month = ((current_date.month - 1) // 3 + 1) * 3 + 1
            next_date = date(
                current_date.year + (1 if next_month > 12 else 0),
                1 if next_month > 12 else next_month,
                1,
            )
        else:
            next_date = date(current_date.year + 1, 1, 1)
        return datetime.combine(next_date, time.min, tzinfo=self._day_timezone)


def _period_keys(local: datetime) -> dict[str, str]:
    current_date = local.date()
    iso = current_date.isocalendar()
    quarter = (current_date.month - 1) // 3 + 1
    return {
        "today": current_date.isoformat(),
        "week": f"{iso.year}-W{iso.week:02d}",
        "month": f"{current_date.year:04d}-{current_date.month:02d}",
        "quarter": f"{current_date.year:04d}-Q{quarter}",
        "year": f"{current_date.year:04d}",
    }


def _finite_nonnegative(value: Any) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, result) if isfinite(result) else 0.0
