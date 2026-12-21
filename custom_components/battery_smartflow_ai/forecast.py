from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
import math
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import (
    FORECAST_STATUS_AVAILABLE,
    FORECAST_STATUS_NOT_CONFIGURED,
    FORECAST_STATUS_UNAVAILABLE,
    PV_OUTLOOK_GOOD,
    PV_OUTLOOK_MIXED,
    PV_OUTLOOK_POOR,
    PV_OUTLOOK_UNKNOWN,
)
from .core.clock import SystemClock
from .core.ports import Clock

_LOGGER = logging.getLogger(__name__)


@dataclass
class ForecastSummary:
    status: str = FORECAST_STATUS_NOT_CONFIGURED
    source_name: str | None = None

    remaining_today_kwh: float = 0.0
    tomorrow_kwh: float = 0.0
    gross_remaining_today_kwh: float = 0.0
    gross_tomorrow_kwh: float = 0.0

    next_3h_kwh: float = 0.0
    next_6h_kwh: float = 0.0
    gross_next_3h_kwh: float = 0.0
    gross_next_6h_kwh: float = 0.0

    peak_today_w: float = 0.0
    peak_tomorrow_w: float = 0.0

    pv_outlook: str = PV_OUTLOOK_UNKNOWN
    source_diagnostics: dict[str, dict[str, Any]] = field(default_factory=dict)


def _to_float(v: Any, default: float | None = None) -> float | None:
    try:
        if v is None:
            return default
        if isinstance(v, (int, float)):
            return float(v)
        s = str(v).strip()
        if s == "" or s.lower() in ("unknown", "unavailable", "none"):
            return default
        return float(s)
    except Exception:
        return default


def _normalize_dt(value: Any) -> datetime | None:
    if value is None:
        return None

    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = dt_util.parse_datetime(str(value))
        except Exception:
            return None

    if dt is None:
        return None

    return dt_util.as_local(dt)


def _classify_pv_outlook(
    remaining_today_kwh: float,
    next_6h_kwh: float,
    tomorrow_kwh: float,
    installed_pv_wp: float,
) -> str:
    installed_wp = max(0.0, float(installed_pv_wp or 0.0))

    if installed_wp <= 0:
        if next_6h_kwh <= 0.05 and remaining_today_kwh <= 0.10 and tomorrow_kwh <= 0.10:
            return PV_OUTLOOK_POOR
        if next_6h_kwh >= 2.5 or remaining_today_kwh >= 4.0 or tomorrow_kwh >= 5.0:
            return PV_OUTLOOK_GOOD
        if next_6h_kwh > 0.10 or remaining_today_kwh > 0.20 or tomorrow_kwh > 0.20:
            return PV_OUTLOOK_MIXED
        return PV_OUTLOOK_UNKNOWN

    reference_day_kwh = installed_wp / 1000.0 * 3.0
    reference_6h_kwh = installed_wp / 1000.0 * 1.5

    good_now = (
        next_6h_kwh >= reference_6h_kwh * 0.55
        or remaining_today_kwh >= reference_day_kwh * 0.55
        or tomorrow_kwh >= reference_day_kwh * 0.70
    )

    poor_now = (
        next_6h_kwh <= max(0.15, reference_6h_kwh * 0.08)
        and remaining_today_kwh <= max(0.20, reference_day_kwh * 0.10)
        and tomorrow_kwh <= max(0.30, reference_day_kwh * 0.12)
    )

    if good_now:
        return PV_OUTLOOK_GOOD
    if poor_now:
        return PV_OUTLOOK_POOR

    return PV_OUTLOOK_MIXED


def _read_sensor_kwh(
    hass: HomeAssistant,
    entity_id: str | None,
) -> tuple[float | None, bool]:
    if not entity_id:
        return None, False

    st = hass.states.get(entity_id)
    if st is None:
        return None, False

    return _to_float(st.state, None), True


def _read_sensor_attrs(
    hass: HomeAssistant,
    entity_id: str | None,
) -> tuple[dict[str, Any], bool]:
    if not entity_id:
        return {}, False

    st = hass.states.get(entity_id)
    if st is None:
        return {}, False

    attrs = st.attributes or {}
    if not isinstance(attrs, dict):
        return {}, False

    return attrs, True


def _iter_hourly_intervals(attrs: dict[str, Any]) -> list[dict[str, Any]]:
    raw = attrs.get("detailedHourly")
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    return []


def _iter_halfhour_intervals(attrs: dict[str, Any]) -> list[dict[str, Any]]:
    raw = attrs.get("detailedForecast")
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    return []


def _get_interval_power_kw(item: dict[str, Any]) -> float | None:
    return _to_float(item.get("pv_estimate"), None)


def _net_interval_energy_kwh(
    energy_kwh: float,
    duration_h: float,
    base_load_w: float,
) -> float:
    base_kwh = (max(0.0, float(base_load_w or 0.0)) / 1000.0) * max(0.0, float(duration_h or 0.0))
    return max(0.0, float(energy_kwh or 0.0) - base_kwh)


def _compute_window_energy_from_intervals(
    intervals: list[dict[str, Any]],
    now_local: datetime,
    hours_ahead: float,
    slot_minutes: int,
    forecast_base_load_w: float,
) -> float:
    if not intervals:
        return 0.0

    window_end = now_local + timedelta(hours=float(hours_ahead))
    total_kwh = 0.0
    slot_td = timedelta(minutes=slot_minutes)

    for item in intervals:
        start = _normalize_dt(item.get("period_start"))
        if start is None:
            continue

        end = start + slot_td
        if end <= now_local or start >= window_end:
            continue

        power_kw = _get_interval_power_kw(item)
        if power_kw is None or power_kw <= 0:
            continue

        overlap_start = max(start, now_local)
        overlap_end = min(end, window_end)
        overlap_h = max(0.0, (overlap_end - overlap_start).total_seconds() / 3600.0)
        if overlap_h <= 0:
            continue

        gross_kwh = float(power_kw) * overlap_h
        net_kwh = _net_interval_energy_kwh(
            energy_kwh=gross_kwh,
            duration_h=overlap_h,
            base_load_w=forecast_base_load_w,
        )
        total_kwh += net_kwh

    return total_kwh


def _compute_peak_kw_for_date(
    intervals: list[dict[str, Any]],
    target_date,
) -> float:
    peak_kw = 0.0

    for item in intervals:
        start = _normalize_dt(item.get("period_start"))
        if start is None or start.date() != target_date:
            continue

        power_kw = _get_interval_power_kw(item)
        if power_kw is None:
            continue

        peak_kw = max(peak_kw, float(power_kw))

    return peak_kw


def _compute_peaks_for_sensor(
    hass: HomeAssistant,
    entity_id: str | None,
    now_local: datetime,
) -> tuple[float, float]:
    """
    Returns:
        peak_today_w, peak_tomorrow_w
    """
    attrs, found = _read_sensor_attrs(hass, entity_id)
    if not found:
        return 0.0, 0.0

    today = now_local.date()
    tomorrow = (now_local + timedelta(days=1)).date()

    hourly = _iter_hourly_intervals(attrs)
    if hourly:
        peak_today_w = _compute_peak_kw_for_date(hourly, today) * 1000.0
        peak_tomorrow_w = _compute_peak_kw_for_date(hourly, tomorrow) * 1000.0
        return peak_today_w, peak_tomorrow_w

    halfhour = _iter_halfhour_intervals(attrs)
    if halfhour:
        peak_today_w = _compute_peak_kw_for_date(halfhour, today) * 1000.0
        peak_tomorrow_w = _compute_peak_kw_for_date(halfhour, tomorrow) * 1000.0
        return peak_today_w, peak_tomorrow_w

    return 0.0, 0.0


def _compute_daily_net_energy_for_sensor(
    hass: HomeAssistant,
    entity_id: str | None,
    fallback_state_kwh: float | None,
    target_date,
    forecast_base_load_w: float,
    now_local: datetime | None = None,
) -> float:
    attrs, found = _read_sensor_attrs(hass, entity_id)
    if not found:
        return max(0.0, float(fallback_state_kwh or 0.0))

    now_local = _normalize_dt(now_local) if now_local is not None else None

    hourly = _iter_hourly_intervals(attrs)
    if hourly:
        total_kwh = 0.0
        for item in hourly:
            start = _normalize_dt(item.get("period_start"))
            if start is None or start.date() != target_date:
                continue

            power_kw = _get_interval_power_kw(item)
            if power_kw is None or power_kw <= 0:
                continue

            duration_h = 1.0
            if now_local is not None:
                interval_end = start + timedelta(hours=duration_h)
                if interval_end <= now_local:
                    continue
                duration_h = max(
                    0.0,
                    (interval_end - max(start, now_local)).total_seconds()
                    / 3600.0,
                )
            if duration_h <= 0.0:
                continue

            gross_kwh = float(power_kw) * duration_h
            total_kwh += _net_interval_energy_kwh(
                energy_kwh=gross_kwh,
                duration_h=duration_h,
                base_load_w=forecast_base_load_w,
            )
        return total_kwh

    halfhour = _iter_halfhour_intervals(attrs)
    if halfhour:
        total_kwh = 0.0
        for item in halfhour:
            start = _normalize_dt(item.get("period_start"))
            if start is None or start.date() != target_date:
                continue

            power_kw = _get_interval_power_kw(item)
            if power_kw is None or power_kw <= 0:
                continue

            duration_h = 0.5
            if now_local is not None:
                interval_end = start + timedelta(minutes=30)
                if interval_end <= now_local:
                    continue
                duration_h = max(
                    0.0,
                    (interval_end - max(start, now_local)).total_seconds()
                    / 3600.0,
                )
            if duration_h <= 0.0:
                continue

            gross_kwh = float(power_kw) * duration_h
            total_kwh += _net_interval_energy_kwh(
                energy_kwh=gross_kwh,
                duration_h=duration_h,
                base_load_w=forecast_base_load_w,
            )
        return total_kwh

    return max(0.0, float(fallback_state_kwh or 0.0))


def _compute_subday_metrics(
    hass: HomeAssistant,
    today_entity_id: str | None,
    tomorrow_entity_id: str | None,
    forecast_base_load_w: float,
    now_local: datetime,
) -> tuple[float, float, float, float]:
    """
    Returns:
        next_3h_kwh, next_6h_kwh, peak_today_w, peak_tomorrow_w

    - next_3h / next_6h are NET after base load
    - peaks remain gross W
    """
    attrs, found = _read_sensor_attrs(hass, today_entity_id)
    if not found:
        _, peak_tomorrow_w = _compute_peaks_for_sensor(
            hass, tomorrow_entity_id, now_local
        )
        return 0.0, 0.0, 0.0, peak_tomorrow_w

    hourly = _iter_hourly_intervals(attrs)
    if hourly:
        next_3h_kwh = _compute_window_energy_from_intervals(
            hourly,
            now_local=now_local,
            hours_ahead=3.0,
            slot_minutes=60,
            forecast_base_load_w=forecast_base_load_w,
        )
        next_6h_kwh = _compute_window_energy_from_intervals(
            hourly,
            now_local=now_local,
            hours_ahead=6.0,
            slot_minutes=60,
            forecast_base_load_w=forecast_base_load_w,
        )
        peak_today_w, _ = _compute_peaks_for_sensor(
            hass, today_entity_id, now_local
        )
        _, peak_tomorrow_w = _compute_peaks_for_sensor(
            hass, tomorrow_entity_id, now_local
        )
        return next_3h_kwh, next_6h_kwh, peak_today_w, peak_tomorrow_w

    halfhour = _iter_halfhour_intervals(attrs)
    if halfhour:
        next_3h_kwh = _compute_window_energy_from_intervals(
            halfhour,
            now_local=now_local,
            hours_ahead=3.0,
            slot_minutes=30,
            forecast_base_load_w=forecast_base_load_w,
        )
        next_6h_kwh = _compute_window_energy_from_intervals(
            halfhour,
            now_local=now_local,
            hours_ahead=6.0,
            slot_minutes=30,
            forecast_base_load_w=forecast_base_load_w,
        )
        peak_today_w, _ = _compute_peaks_for_sensor(
            hass, today_entity_id, now_local
        )
        _, peak_tomorrow_w = _compute_peaks_for_sensor(
            hass, tomorrow_entity_id, now_local
        )
        return next_3h_kwh, next_6h_kwh, peak_today_w, peak_tomorrow_w

    _, peak_tomorrow_w = _compute_peaks_for_sensor(
        hass, tomorrow_entity_id, now_local
    )
    return 0.0, 0.0, 0.0, peak_tomorrow_w


def build_forecast_summary(
    hass: HomeAssistant,
    today_entity_id: str | None,
    tomorrow_entity_id: str | None,
    installed_pv_wp: float = 0.0,
    forecast_base_load_w: float = 300.0,
    *,
    clock: Clock | None = None,
) -> ForecastSummary:
    """
    Build a normalized optional forecast summary from two daily forecast sensors.

    - today/tomorrow totals are NET after base load where interval data is available
    - next_3h / next_6h are NET after base load
    - peaks remain gross W
    - forecast remains optional
    """
    if not today_entity_id and not tomorrow_entity_id:
        return ForecastSummary(
            status=FORECAST_STATUS_NOT_CONFIGURED,
            source_name=None,
            pv_outlook=PV_OUTLOOK_UNKNOWN,
        )

    today_kwh_raw, today_found = _read_sensor_kwh(hass, today_entity_id)
    tomorrow_kwh_raw, tomorrow_found = _read_sensor_kwh(hass, tomorrow_entity_id)

    any_configured = bool(today_entity_id or tomorrow_entity_id)
    any_found = bool(today_found or tomorrow_found)
    any_valid = today_kwh_raw is not None or tomorrow_kwh_raw is not None

    if any_configured and (not any_found or not any_valid):
        return ForecastSummary(
            status=FORECAST_STATUS_UNAVAILABLE,
            source_name="Configured Home Assistant forecast sensors",
            pv_outlook=PV_OUTLOOK_UNKNOWN,
        )

    now_local = (clock or SystemClock()).local_now()
    today = now_local.date()
    tomorrow = (now_local + timedelta(days=1)).date()

    remaining_today_kwh = _compute_daily_net_energy_for_sensor(
        hass=hass,
        entity_id=today_entity_id,
        fallback_state_kwh=today_kwh_raw,
        target_date=today,
        forecast_base_load_w=forecast_base_load_w,
        now_local=now_local,
    )

    tomorrow_kwh_val = _compute_daily_net_energy_for_sensor(
        hass=hass,
        entity_id=tomorrow_entity_id,
        fallback_state_kwh=tomorrow_kwh_raw,
        target_date=tomorrow,
        forecast_base_load_w=forecast_base_load_w,
    )

    next_3h_kwh, next_6h_kwh, peak_today_w, peak_tomorrow_w = _compute_subday_metrics(
        hass=hass,
        today_entity_id=today_entity_id,
        tomorrow_entity_id=tomorrow_entity_id,
        forecast_base_load_w=forecast_base_load_w,
        now_local=now_local,
    )
    gross_remaining_today_kwh = _compute_daily_net_energy_for_sensor(
        hass, today_entity_id, today_kwh_raw, today, 0.0, now_local
    )
    gross_tomorrow_kwh = _compute_daily_net_energy_for_sensor(
        hass, tomorrow_entity_id, tomorrow_kwh_raw, tomorrow, 0.0
    )
    gross_next_3h_kwh, gross_next_6h_kwh, _, _ = _compute_subday_metrics(
        hass, today_entity_id, tomorrow_entity_id, 0.0, now_local
    )

    pv_outlook = _classify_pv_outlook(
        remaining_today_kwh=remaining_today_kwh,
        next_6h_kwh=next_6h_kwh,
        tomorrow_kwh=tomorrow_kwh_val,
        installed_pv_wp=float(installed_pv_wp or 0.0),
    )

    return ForecastSummary(
        status=FORECAST_STATUS_AVAILABLE,
        source_name="Configured Home Assistant forecast sensors",
        remaining_today_kwh=round(float(remaining_today_kwh), 3),
        tomorrow_kwh=round(float(tomorrow_kwh_val), 3),
        gross_remaining_today_kwh=round(float(gross_remaining_today_kwh), 3),
        gross_tomorrow_kwh=round(float(gross_tomorrow_kwh), 3),
        next_3h_kwh=round(float(next_3h_kwh), 3),
        next_6h_kwh=round(float(next_6h_kwh), 3),
        gross_next_3h_kwh=round(float(gross_next_3h_kwh), 3),
        gross_next_6h_kwh=round(float(gross_next_6h_kwh), 3),
        peak_today_w=round(float(peak_today_w), 1),
        peak_tomorrow_w=round(float(peak_tomorrow_w), 1),
        pv_outlook=pv_outlook,
    )


def _energy_forecast_intervals(
    forecasts: list[dict[str, Any]],
) -> list[tuple[datetime, float, float]]:
    """Merge forecasts into the same hourly Wh buckets as HA Energy."""

    merged: dict[datetime, float] = {}
    for forecast in forecasts:
        values = forecast.get("wh_hours") if isinstance(forecast, dict) else None
        if not isinstance(values, dict):
            continue
        for raw_timestamp, raw_wh in values.items():
            timestamp = _normalize_dt(raw_timestamp)
            wh = _to_float(raw_wh, None)
            if timestamp is None or wh is None or not math.isfinite(wh) or wh < 0:
                continue
            bucket = timestamp.replace(minute=0, second=0, microsecond=0)
            merged[bucket] = merged.get(bucket, 0.0) + wh

    return [(start, 1.0, merged[start]) for start in sorted(merged)]


def _energy_window_kwh(
    intervals: list[tuple[datetime, float, float]],
    window_start: datetime,
    window_end: datetime,
    base_load_w: float,
) -> float:
    total = 0.0
    for start, duration_h, energy_wh in intervals:
        end = start + timedelta(hours=duration_h)
        overlap_start = max(start, window_start)
        overlap_end = min(end, window_end)
        overlap_h = max(
            0.0, (overlap_end - overlap_start).total_seconds() / 3600.0
        )
        if overlap_h <= 0 or duration_h <= 0:
            continue
        gross_kwh = (energy_wh / 1000.0) * (overlap_h / duration_h)
        total += _net_interval_energy_kwh(
            gross_kwh, overlap_h, base_load_w
        )
    return total


def build_energy_forecast_summary(
    forecasts: list[dict[str, Any]],
    *,
    now_local: datetime,
    installed_pv_wp: float = 0.0,
    forecast_base_load_w: float = 300.0,
    source_name: str | None = None,
) -> ForecastSummary:
    """Normalize the standard Home Assistant Energy solar-forecast contract."""

    intervals = _energy_forecast_intervals(forecasts)
    if not intervals:
        return ForecastSummary(
            status=FORECAST_STATUS_UNAVAILABLE,
            source_name=source_name,
            pv_outlook=PV_OUTLOOK_UNKNOWN,
        )

    today_start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow_start = today_start + timedelta(days=1)
    day_after_tomorrow = tomorrow_start + timedelta(days=1)
    remaining_today = _energy_window_kwh(
        intervals, now_local, tomorrow_start, forecast_base_load_w
    )
    tomorrow = _energy_window_kwh(
        intervals, tomorrow_start, day_after_tomorrow, forecast_base_load_w
    )
    next_3h = _energy_window_kwh(
        intervals, now_local, now_local + timedelta(hours=3), forecast_base_load_w
    )
    next_6h = _energy_window_kwh(
        intervals, now_local, now_local + timedelta(hours=6), forecast_base_load_w
    )
    gross_remaining_today = _energy_window_kwh(
        intervals, now_local, tomorrow_start, 0.0
    )
    gross_tomorrow = _energy_window_kwh(
        intervals, tomorrow_start, day_after_tomorrow, 0.0
    )
    gross_next_3h = _energy_window_kwh(
        intervals, now_local, now_local + timedelta(hours=3), 0.0
    )
    gross_next_6h = _energy_window_kwh(
        intervals, now_local, now_local + timedelta(hours=6), 0.0
    )

    peak_today_w = 0.0
    peak_tomorrow_w = 0.0
    for start, duration_h, energy_wh in intervals:
        if duration_h <= 0:
            continue
        power_w = energy_wh / duration_h
        if start.date() == today_start.date():
            peak_today_w = max(peak_today_w, power_w)
        elif start.date() == tomorrow_start.date():
            peak_tomorrow_w = max(peak_tomorrow_w, power_w)

    outlook = _classify_pv_outlook(
        remaining_today, next_6h, tomorrow, installed_pv_wp
    )
    return ForecastSummary(
        status=FORECAST_STATUS_AVAILABLE,
        source_name=source_name,
        remaining_today_kwh=round(remaining_today, 3),
        tomorrow_kwh=round(tomorrow, 3),
        gross_remaining_today_kwh=round(gross_remaining_today, 3),
        gross_tomorrow_kwh=round(gross_tomorrow, 3),
        next_3h_kwh=round(next_3h, 3),
        next_6h_kwh=round(next_6h, 3),
        gross_next_3h_kwh=round(gross_next_3h, 3),
        gross_next_6h_kwh=round(gross_next_6h, 3),
        peak_today_w=round(peak_today_w, 1),
        peak_tomorrow_w=round(peak_tomorrow_w, 1),
        pv_outlook=outlook,
    )


async def async_energy_forecast_sources(
    hass: HomeAssistant,
) -> list[dict[str, str]]:
    """Return selectable config entries supported by HA's Energy forecast API."""

    from homeassistant.components.energy.websocket_api import (
        async_get_energy_platforms,
    )

    platforms = await async_get_energy_platforms(hass)
    result = []
    for entry in hass.config_entries.async_entries():
        if entry.domain not in platforms:
            continue
        result.append(
            {
                "value": entry.entry_id,
                "label": f"{entry.title} ({entry.domain})",
            }
        )
    return sorted(result, key=lambda item: item["label"].casefold())


async def async_build_forecast_summary(
    hass: HomeAssistant,
    config_entry_ids: tuple[str, ...],
    today_entity_id: str | None,
    tomorrow_entity_id: str | None,
    installed_pv_wp: float = 0.0,
    forecast_base_load_w: float = 300.0,
    *,
    clock: Clock | None = None,
    forecast_by_entry: dict[str, Any] | None = None,
) -> ForecastSummary:
    """Prefer HA Energy forecasts and retain legacy sensor compatibility."""

    if not config_entry_ids:
        return build_forecast_summary(
            hass,
            today_entity_id,
            tomorrow_entity_id,
            installed_pv_wp,
            forecast_base_load_w,
            clock=clock,
        )

    from homeassistant.components.energy.websocket_api import (
        async_get_energy_platforms,
    )

    diagnostics: dict[str, dict[str, Any]] = {}
    now_local = (clock or SystemClock()).local_now()
    try:
        platforms = await async_get_energy_platforms(hass)
        forecasts = []
        source_names = []
        for entry_id in dict.fromkeys(config_entry_ids):
            entry = hass.config_entries.async_get_entry(entry_id)
            source: dict[str, Any] = {"status": "missing_entry", "hour_count": 0}
            diagnostics[entry_id] = source
            if entry is None:
                continue
            source_names.append(entry.title)
            if entry.domain not in platforms:
                source["status"] = "unsupported_provider"
                continue
            try:
                forecast = await platforms[entry.domain](hass, entry_id)
            except Exception as error:
                _LOGGER.warning("Unable to read solar forecast %s: %s", entry.title, error)
                source["status"] = "provider_error"
                continue
            if forecast is None:
                source["status"] = "no_data"
                continue
            intervals = _energy_forecast_intervals([forecast])
            source["hour_count"] = len(intervals)
            if not intervals:
                source["status"] = "invalid_or_empty"
                continue
            horizon_end = (now_local + timedelta(days=2)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            if not any(
                start < horizon_end and start + timedelta(hours=duration) > now_local
                for start, duration, _ in intervals
            ):
                source["status"] = "expired"
                continue
            source["status"] = "available"
            source["first_hour"] = intervals[0][0].isoformat()
            source["last_hour"] = intervals[-1][0].isoformat()
            source["gross_remaining_today_kwh"] = round(
                _energy_window_kwh(
                    intervals, now_local,
                    (now_local + timedelta(days=1)).replace(
                        hour=0, minute=0, second=0, microsecond=0
                    ), 0.0,
                ), 3,
            )
            source["gross_tomorrow_kwh"] = round(
                _energy_window_kwh(
                    intervals,
                    (now_local + timedelta(days=1)).replace(
                        hour=0, minute=0, second=0, microsecond=0
                    ), horizon_end, 0.0,
                ), 3,
            )
            forecasts.append(forecast)
            if forecast_by_entry is not None:
                forecast_by_entry[entry_id] = forecast

        summary = build_energy_forecast_summary(
            forecasts,
            now_local=now_local,
            installed_pv_wp=installed_pv_wp,
            forecast_base_load_w=forecast_base_load_w,
            source_name=", ".join(source_names) or "Home Assistant Energy",
        )
        summary.source_diagnostics = diagnostics
        # A partial sum can be useful for diagnosis, but is unsafe as a complete
        # forecast for automatic planning. Preserve its values for inspection.
        if any(source["status"] != "available" for source in diagnostics.values()):
            summary.status = FORECAST_STATUS_UNAVAILABLE
            summary.pv_outlook = PV_OUTLOOK_UNKNOWN
        return summary
    except Exception as error:
        _LOGGER.warning("Unable to read Home Assistant solar forecast: %s", error)
        return ForecastSummary(
            status=FORECAST_STATUS_UNAVAILABLE,
            source_name="Home Assistant Energy",
            source_diagnostics=diagnostics,
            pv_outlook=PV_OUTLOOK_UNKNOWN,
        )


def device_forecast_energy_until(
    pv_sources: list[dict[str, Any]],
    forecast_by_entry: dict[str, Any],
    *,
    now_local: datetime,
    deadline: datetime,
    forecast_base_load_w: float,
) -> dict[str, float | None]:
    """Return usable forecast energy per explicitly bound battery system.

    A missing provider leaves the device without a forecast-based block.
    Unbound sources remain part of the shared forecast only.
    """
    bound = [source for source in pv_sources if source.get("device_id")]
    if not bound:
        return {}
    per_source_load_w = max(0.0, forecast_base_load_w) / len(bound)
    result: dict[str, float | None] = {}
    for source in bound:
        device_id = str(source["device_id"])
        entry_ids = source.get("forecast_entry_ids", ())
        if not entry_ids or any(entry_id not in forecast_by_entry for entry_id in entry_ids):
            result[device_id] = None
            continue
        intervals = _energy_forecast_intervals(
            [forecast_by_entry[entry_id] for entry_id in entry_ids]
        )
        if not any(
            start < deadline and start + timedelta(hours=duration) > now_local
            for start, duration, _ in intervals
        ):
            result[device_id] = None
            continue
        energy = _energy_window_kwh(
            intervals, now_local, deadline, per_source_load_w
        )
        if result.get(device_id) is not None:
            result[device_id] = float(result[device_id]) + energy
        elif device_id not in result:
            result[device_id] = energy
    return result


def forecast_covers_planned_charge(
    forecast_kwh: float | None,
    capacity_kwh: float | None,
    soc_pct: float | None,
    target_soc_pct: float | None,
) -> bool:
    """Conservatively compare a device's usable PV forecast with its charge need."""

    if any(
        value is None
        for value in (forecast_kwh, capacity_kwh, soc_pct, target_soc_pct)
    ):
        return False
    if not all(
        math.isfinite(float(value))
        for value in (forecast_kwh, capacity_kwh, soc_pct, target_soc_pct)
    ):
        return False
    if capacity_kwh <= 0 or target_soc_pct <= soc_pct:
        return False
    required_kwh = capacity_kwh * (target_soc_pct - soc_pct) / 100.0
    return forecast_kwh * 0.9 >= required_kwh
