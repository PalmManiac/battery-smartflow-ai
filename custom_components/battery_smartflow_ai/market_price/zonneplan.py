"""Import-price forecasts from Zonneplan's hourly and quarter-hour sensors."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
import math
from typing import Callable, Mapping

from .models import MarketPriceDirection, MarketPriceForecast, MarketPricePoint


_PRICE_DIVISOR = 10_000_000.0
_MIN_SLOT = timedelta(minutes=15)
_MAX_SLOT = timedelta(hours=2)


@dataclass(frozen=True, slots=True)
class ZonneplanForecastAdapter:
    """Read tax-inclusive Zonneplan prices without changing other providers."""

    now: datetime
    default_timezone: tzinfo
    parse_datetime: Callable[[str], datetime | None]

    @property
    def name(self) -> str:
        return "zonneplan_forecast"

    def supports(self, attributes: Mapping[str, object]) -> bool:
        items = attributes.get("forecast")
        return bool(
            isinstance(items, (list, tuple))
            and any(
                isinstance(item, Mapping)
                and "start_date" in item
                and ("price_tax_included" in item or "electricity_price" in item)
                for item in items
            )
        )

    def normalize(
        self,
        attributes: Mapping[str, object],
        *,
        direction: MarketPriceDirection,
        active_currency: str,
        diagnostics: dict[str, object] | None = None,
    ) -> MarketPriceForecast:
        if diagnostics is not None:
            diagnostics.update({
                "parsed_items": 0,
                "invalid_timestamps": 0,
                "datetime_inputs": 0,
                "iso_fallbacks": 0,
                "invalid_prices": 0,
                "invalid_intervals": 0,
                "past_intervals": 0,
                "accepted_points": 0,
            })
        if (
            direction is not MarketPriceDirection.IMPORT
            or active_currency.upper() != "EUR"
        ):
            if diagnostics is not None:
                diagnostics["reason"] = "unsupported_direction_or_currency"
            return MarketPriceForecast.empty(timestamp=self.now)
        raw_items = attributes.get("forecast")
        if not isinstance(raw_items, (list, tuple)):
            if diagnostics is not None:
                diagnostics["reason"] = "forecast_not_sequence"
            return MarketPriceForecast.empty(timestamp=self.now)

        candidates: list[tuple[datetime, datetime | None, float]] = []
        for item in raw_items:
            if not isinstance(item, Mapping):
                continue
            if diagnostics is not None and "start_date_type" not in diagnostics:
                diagnostics["start_date_type"] = type(item.get("start_date")).__name__
                diagnostics["end_date_type"] = type(item.get("end_date")).__name__
            start = self._date(item.get("start_date"), diagnostics)
            end = (
                self._date(item.get("end_date"), diagnostics)
                if item.get("end_date") else None
            )
            price = item.get("price_tax_included")
            amount = (
                price.get("amount")
                if isinstance(price, Mapping)
                else item.get("electricity_price")
            )
            if start is None or (item.get("end_date") and end is None):
                if diagnostics is not None:
                    diagnostics["invalid_timestamps"] += 1
                continue
            if isinstance(amount, bool):
                if diagnostics is not None:
                    diagnostics["invalid_prices"] += 1
                continue
            try:
                numeric = float(amount)
            except (TypeError, ValueError, OverflowError):
                if diagnostics is not None:
                    diagnostics["invalid_prices"] += 1
                continue
            if not math.isfinite(numeric):
                if diagnostics is not None:
                    diagnostics["invalid_prices"] += 1
                continue
            candidates.append((start, end, numeric / _PRICE_DIVISOR))

        if diagnostics is not None:
            diagnostics["parsed_items"] = len(candidates)

        candidates.sort(key=lambda point: point[0])
        intervals = [
            following[0] - point[0]
            for point, following in zip(candidates, candidates[1:])
            if _MIN_SLOT <= following[0] - point[0] <= _MAX_SLOT
        ]
        fallback = intervals[-1] if intervals else timedelta(hours=1)
        local_now = self.now.astimezone(self.default_timezone)
        day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        points: list[MarketPricePoint] = []
        seen: set[tuple[datetime, datetime]] = set()
        for index, (start, explicit_end, price) in enumerate(candidates):
            next_start = candidates[index + 1][0] if index + 1 < len(candidates) else None
            end = explicit_end or next_start or start + fallback
            if end <= day_start:
                if diagnostics is not None:
                    diagnostics["past_intervals"] += 1
                continue
            if (
                end <= start
                or not _MIN_SLOT <= end - start <= _MAX_SLOT
                or (next_start is not None and end > next_start)
                or (start, end) in seen
            ):
                if diagnostics is not None:
                    diagnostics["invalid_intervals"] += 1
                continue
            seen.add((start, end))
            points.append(MarketPricePoint(start=start, end=end, price=price))
        if diagnostics is not None:
            diagnostics["accepted_points"] = len(points)
            diagnostics["reason"] = "accepted" if points else "no_usable_intervals"
        return MarketPriceForecast(points=tuple(points), timestamp=self.now)

    def _date(
        self, raw: object, diagnostics: dict[str, object] | None = None
    ) -> datetime | None:
        if isinstance(raw, datetime):
            parsed = raw
            if diagnostics is not None:
                diagnostics["datetime_inputs"] += 1
        elif isinstance(raw, str):
            value = raw.strip()
            try:
                parsed = self.parse_datetime(value)
            except (TypeError, ValueError):
                parsed = None
            if parsed is None:
                try:
                    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                except ValueError:
                    return None
                if diagnostics is not None:
                    diagnostics["iso_fallbacks"] += 1
        else:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=self.default_timezone)
        try:
            return parsed.astimezone(self.default_timezone)
        except (OverflowError, ValueError):
            return None
