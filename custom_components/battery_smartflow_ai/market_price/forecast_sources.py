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
) -> MarketPriceForecast | None:
    """Prefer a configured forecast sensor, then the current-price sensor."""

    adapters = (
        ZonneplanForecastAdapter(now, default_timezone, parse_datetime),
        LegacyImportForecastAdapter(now, default_timezone, parse_datetime),
    )
    empty_forecast = None
    for entity_id in dict.fromkeys(item for item in entity_ids if item):
        state = state_getter(entity_id)
        if state is None:
            continue
        attributes = state.attributes or {}
        for adapter in adapters:
            if not adapter.supports(attributes):
                continue
            candidate = adapter.normalize(
                attributes,
                direction=MarketPriceDirection.IMPORT,
                active_currency=active_currency,
            )
            if candidate.points:
                return candidate
            empty_forecast = candidate
    return empty_forecast
