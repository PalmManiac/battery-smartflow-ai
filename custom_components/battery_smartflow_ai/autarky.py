"""Conservative household autonomy accounting and source attribution."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from math import isfinite
from typing import Any

from .native_capacity import native_capacity

_PERIODS = ("today", "week", "month", "quarter", "year")
_MAX_INTERVAL_SECONDS = 300.0
_CHARGE_EFFICIENCY = 0.90
_DISCHARGE_EFFICIENCY = 0.90


def aggregate_stored_energy_kwh(
    states: Sequence[Any] = (),
    *,
    fallback_capacity_kwh: float | None = None,
    fallback_soc_pct: float | None = None,
) -> float | None:
    """Return measured battery energy for all fresh native systems if known."""

    if states:
        total_kwh = 0.0
        states_complete = True
        for state in states:
            soc = getattr(state, "soc_pct", None)
            if soc is None or not getattr(soc, "valid", False):
                states_complete = False
                break
            capacity = native_capacity(
                state,
                require_fresh_pack_soc=False,
            ).capacity_kwh
            if capacity is None or capacity <= 0.0:
                states_complete = False
                break
            try:
                soc_pct = float(soc.value)
            except (TypeError, ValueError):
                states_complete = False
                break
            if not isfinite(soc_pct) or not 0.0 <= soc_pct <= 100.0:
                states_complete = False
                break
            total_kwh += capacity * soc_pct / 100.0
        if states_complete:
            return total_kwh if total_kwh > 0.0 else 0.0
        if len(states) > 1:
            return None

    try:
        capacity = float(fallback_capacity_kwh)
        soc_pct = float(fallback_soc_pct)
    except (TypeError, ValueError):
        return None
    if (
        not isfinite(capacity)
        or not isfinite(soc_pct)
        or capacity <= 0.0
        or not 0.0 <= soc_pct <= 100.0
    ):
        return None
    return capacity * soc_pct / 100.0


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
    material grid import is treated as grid-origin. This can understate
    autonomy, but it never labels uncertain energy as PV-origin.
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
    """Persist current and calendar-period autonomy percentages.

    Existing battery energy is initially unknown and is not counted as PV
    energy. New PV/grid charge and discharge measurements update provenance
    pools. The source fraction is only credited when the stored-energy baseline
    is known; restarts rebase against current SoC without filling downtime.
    """

    STATE_VERSION = 1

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
            period: {"key": None, "load_kwh": 0.0, "autonomous_kwh": 0.0}
            for period in _PERIODS
        }
        self._pv_inventory_kwh = 0.0
        self._grid_inventory_kwh = 0.0
        self._unknown_inventory_kwh = 0.0
        self._inventory_initialized = False
        self._needs_reconcile = True

    @classmethod
    def from_state(
        cls,
        raw: Mapping[str, Any] | None,
        *,
        day_timezone: tzinfo = UTC,
        max_interval_seconds: float = _MAX_INTERVAL_SECONDS,
    ) -> AutarkyAccumulator:
        """Restore period totals and source pools without backfilling downtime."""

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
                        "autonomous_kwh": _finite_nonnegative(
                            item.get("autonomous_kwh")
                        ),
                    }
            inventory = raw.get("inventory")
            if isinstance(inventory, Mapping):
                accumulator._pv_inventory_kwh = _finite_nonnegative(
                    inventory.get("pv_kwh")
                )
                accumulator._grid_inventory_kwh = _finite_nonnegative(
                    inventory.get("grid_kwh")
                )
                accumulator._unknown_inventory_kwh = _finite_nonnegative(
                    inventory.get("unknown_kwh")
                )
                accumulator._inventory_initialized = bool(
                    inventory.get("initialized", False)
                )
        except (TypeError, ValueError):
            return cls(
                day_timezone=day_timezone,
                max_interval_seconds=max_interval_seconds,
            )
        # A fresh SoC reading will reconcile the persisted source pools. The
        # prior timestamp is intentionally ignored so HA downtime is not added.
        accumulator._last_sample_at = None
        accumulator._needs_reconcile = True
        return accumulator

    def add_sample(
        self,
        *,
        sampled_at: datetime,
        valid: bool,
        house_load_w: float,
        direct_pv_to_home_w: float,
        battery_to_home_w: float,
        pv_charge_w: float,
        grid_charge_w: float,
        battery_discharge_w: float,
        stored_energy_kwh: float | None,
    ) -> dict[str, float | None]:
        """Record one valid power sample and return the six display values."""

        if sampled_at.tzinfo is None or sampled_at.utcoffset() is None:
            raise ValueError("sampled_at must be timezone-aware")
        self._ensure_periods(sampled_at.astimezone(self._day_timezone))
        stored = _optional_finite_nonnegative(stored_energy_kwh)

        if not valid:
            self._last_sample_at = None
            self._needs_reconcile = True
            return self.values(current=None)

        house = _finite_nonnegative(house_load_w)
        direct_pv = min(house, _finite_nonnegative(direct_pv_to_home_w))
        battery_home = min(
            max(0.0, house - direct_pv),
            _finite_nonnegative(battery_to_home_w),
        )
        pv_charge = _finite_nonnegative(pv_charge_w)
        grid_charge = _finite_nonnegative(grid_charge_w)
        discharge = _finite_nonnegative(battery_discharge_w)

        previous = self._last_sample_at
        if self._needs_reconcile:
            self._reconcile_inventory(stored)
            self._needs_reconcile = not self._inventory_initialized

        elapsed = 0.0
        accounted = 0.0
        if previous is not None:
            sampled_at_utc = sampled_at.astimezone(UTC)
            previous_utc = previous.astimezone(UTC)
            elapsed = (sampled_at_utc - previous_utc).total_seconds()
            if elapsed <= 0.0:
                return self.values(current=self._current_pct(house, direct_pv, battery_home))
            accounted = min(elapsed, self._max_interval_seconds)
            if elapsed > self._max_interval_seconds:
                # Rebase after a long interruption and do not guess the source
                # of energy that moved while samples were missing.
                self._reconcile_inventory(stored)
                self._needs_reconcile = False
            pv_share = self._pv_share()
            autonomous = min(house, direct_pv + battery_home * pv_share)
            interval_start = sampled_at_utc - timedelta(seconds=accounted)
            self._accumulate_periods(
                interval_start,
                sampled_at,
                house_load_w=house,
                autonomous_w=autonomous,
            )
            if elapsed <= self._max_interval_seconds:
                self._update_inventory(
                    pv_charge_w=pv_charge,
                    grid_charge_w=grid_charge,
                    battery_discharge_w=discharge,
                    duration_seconds=accounted,
                )

        current_pct = self._current_pct(house, direct_pv, battery_home)
        self._last_sample_at = sampled_at
        return self.values(current=current_pct)

    def values(self, *, current: float | None = None) -> dict[str, float | None]:
        """Return rounded current and current-period autonomy percentages."""

        result: dict[str, float | None] = {"autarky_now_pct": current}
        for period in _PERIODS:
            item = self._periods[period]
            load = _finite_nonnegative(item.get("load_kwh"))
            autonomous = _finite_nonnegative(item.get("autonomous_kwh"))
            percentage = (100.0 * autonomous / load) if load > 0.000001 else 0.0
            key = "autarky_today_pct" if period == "today" else f"autarky_{period}_pct"
            result[key] = round(min(100.0, max(0.0, percentage)), 1)
        return result

    def to_state(self) -> dict[str, Any]:
        """Serialize periods and battery-source provenance."""

        return {
            "version": self.STATE_VERSION,
            "periods": {
                period: {
                    "key": self._periods[period]["key"],
                    "load_kwh": self._periods[period]["load_kwh"],
                    "autonomous_kwh": self._periods[period]["autonomous_kwh"],
                }
                for period in _PERIODS
            },
            "inventory": {
                "pv_kwh": self._pv_inventory_kwh,
                "grid_kwh": self._grid_inventory_kwh,
                "unknown_kwh": self._unknown_inventory_kwh,
                "initialized": self._inventory_initialized,
            },
        }

    def _current_pct(
        self,
        house_load_w: float,
        direct_pv_to_home_w: float,
        battery_to_home_w: float,
    ) -> float:
        house = _finite_nonnegative(house_load_w)
        if house <= 0.0:
            return 0.0
        autonomous = direct_pv_to_home_w + battery_to_home_w * self._pv_share()
        return round(min(100.0, max(0.0, 100.0 * autonomous / house)), 1)

    def _pv_share(self) -> float:
        if not self._inventory_initialized:
            return 0.0
        total = (
            self._pv_inventory_kwh
            + self._grid_inventory_kwh
            + self._unknown_inventory_kwh
        )
        if total <= 0.000001:
            return 0.0
        return min(1.0, max(0.0, self._pv_inventory_kwh / total))

    def _reconcile_inventory(self, stored_energy_kwh: float | None) -> None:
        if stored_energy_kwh is None:
            return
        stored = max(0.0, stored_energy_kwh)
        total = (
            self._pv_inventory_kwh
            + self._grid_inventory_kwh
            + self._unknown_inventory_kwh
        )
        if not self._inventory_initialized:
            self._unknown_inventory_kwh += max(0.0, stored - total)
            if total > stored and total > 0.0:
                self._scale_inventory(stored / total)
            self._inventory_initialized = True
            return
        if stored > total:
            self._unknown_inventory_kwh += stored - total
        elif total > stored and total > 0.0:
            # SoC is the best available inventory boundary after downtime.
            self._scale_inventory(stored / total)

    def _scale_inventory(self, factor: float) -> None:
        ratio = min(1.0, max(0.0, factor))
        self._pv_inventory_kwh *= ratio
        self._grid_inventory_kwh *= ratio
        self._unknown_inventory_kwh *= ratio

    def _update_inventory(
        self,
        *,
        pv_charge_w: float,
        grid_charge_w: float,
        battery_discharge_w: float,
        duration_seconds: float,
    ) -> None:
        hours = max(0.0, duration_seconds) / 3600.0
        self._pv_inventory_kwh += (
            max(0.0, pv_charge_w) * hours * _CHARGE_EFFICIENCY / 1000.0
        )
        self._grid_inventory_kwh += (
            max(0.0, grid_charge_w) * hours * _CHARGE_EFFICIENCY / 1000.0
        )
        stored_out = (
            max(0.0, battery_discharge_w)
            * hours
            / _DISCHARGE_EFFICIENCY
            / 1000.0
        )
        total = (
            self._pv_inventory_kwh
            + self._grid_inventory_kwh
            + self._unknown_inventory_kwh
        )
        if total <= 0.000001 or stored_out <= 0.0:
            return
        remaining_ratio = max(0.0, 1.0 - stored_out / total)
        self._scale_inventory(remaining_ratio)

    def _accumulate_periods(
        self,
        start: datetime,
        end: datetime,
        *,
        house_load_w: float,
        autonomous_w: float,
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
            load_kwh = house_load_w * seconds / 3_600_000.0
            autonomous_kwh = autonomous_w * seconds / 3_600_000.0
            for period in _PERIODS:
                item = self._periods[period]
                item["load_kwh"] = _finite_nonnegative(item.get("load_kwh")) + load_kwh
                item["autonomous_kwh"] = (
                    _finite_nonnegative(item.get("autonomous_kwh"))
                    + autonomous_kwh
                )
            cursor = segment_end

    def _ensure_periods(self, local: datetime) -> None:
        keys = _period_keys(local)
        for period, key in keys.items():
            if self._periods[period].get("key") != key:
                self._periods[period] = {
                    "key": key,
                    "load_kwh": 0.0,
                    "autonomous_kwh": 0.0,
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


def _optional_finite_nonnegative(value: Any) -> float | None:
    if value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, result) if isfinite(result) else None
