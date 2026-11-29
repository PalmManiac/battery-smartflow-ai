"""Select an import-price forecast from configured sensor attributes."""

from __future__ import annotations

from datetime import datetime, tzinfo
from typing import Callable, Iterable, Mapping, Protocol

from .legacy_import import LegacyImportForecastAdapter
from .models import MarketPriceDirection, MarketPriceForecast
from .zonneplan import ZonneplanForecastAdapter


class ForecastState(Protocol):
    attributes: Mapping[str, object]


def read_import_price_forecast(
    *,
    entity_ids: Iterable[str | None],
    state_getter: Callable[[str], ForecastState | None],
    now: datetime,
    default_timezone: tzinfo,
    parse_datetime: Callable[[str], datetime | None],
    active_currency: str,
    diagnostics: dict[str, object] | None = None,
) -> MarketPriceForecast | None:
    """Prefer a configured forecast sensor, then the current-price sensor."""

    adapters = (
        ZonneplanForecastAdapter(now, default_timezone, parse_datetime),
        LegacyImportForecastAdapter(now, default_timezone, parse_datetime),
    )
    empty_forecast = None
    attempts: list[dict[str, object]] = []
    if diagnostics is not None:
        diagnostics["sources"] = attempts
        diagnostics["result"] = "no_configured_source"
    for source_index, entity_id in enumerate(
        dict.fromkeys(item for item in entity_ids if item)
    ):
        attempt: dict[str, object] = {"source_index": source_index}
        if diagnostics is not None:
            attempts.append(attempt)
        state = state_getter(entity_id)
        if state is None:
            attempt["result"] = "state_missing"
            continue
        attributes = state.attributes or {}
        raw_forecast = attributes.get("forecast")
        if diagnostics is not None:
            attempt["forecast_attribute_type"] = type(raw_forecast).__name__
            attempt["forecast_item_count"] = (
                len(raw_forecast)
                if isinstance(raw_forecast, (list, tuple))
                else None
            )
        for adapter in adapters:
            if not adapter.supports(attributes):
                continue
            attempt["adapter"] = adapter.name
            if isinstance(adapter, ZonneplanForecastAdapter):
                candidate = adapter.normalize(
                    attributes,
                    direction=MarketPriceDirection.IMPORT,
                    active_currency=active_currency,
                    diagnostics=attempt if diagnostics is not None else None,
                )
            else:
                candidate = adapter.normalize(
                    attributes,
                    direction=MarketPriceDirection.IMPORT,
                    active_currency=active_currency,
                )
            attempt["point_count"] = len(candidate.points)
            if candidate.points:
                if diagnostics is not None:
                    diagnostics["result"] = "forecast_available"
                    diagnostics["selected_source_index"] = source_index
                    diagnostics["selected_adapter"] = adapter.name
                return candidate
            empty_forecast = candidate
        if "adapter" not in attempt:
            attempt["result"] = "unsupported_attributes"
    if diagnostics is not None and attempts:
        diagnostics["result"] = "no_usable_forecast"
    return empty_forecast
