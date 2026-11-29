"""Zonneplan tariff sensor current price and interval contracts."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.market_price import (  # noqa: E402
    GenericStatePriceSource,
    MarketPriceDirection,
    MarketPriceSourceAdapter,
    NumericPriceNormalizer,
    ZonneplanForecastAdapter,
    planning_price_points,
    read_import_price_forecast,
)


NOW = datetime(2026, 11, 28, 11, 5, tzinfo=timezone.utc)


def parse_date(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def adapter() -> ZonneplanForecastAdapter:
    return ZonneplanForecastAdapter(
        now=NOW, default_timezone=timezone(timedelta(hours=1)),
        parse_datetime=parse_date,
    )


class ZonneplanPriceAdapterTests(unittest.TestCase):
    def test_datetime_forecast_timestamps_are_accepted(self):
        start = datetime(2026, 11, 28, 12, 0, tzinfo=timezone(timedelta(hours=1)))
        attributes = {"forecast": [{
            "start_date": start,
            "end_date": start + timedelta(minutes=15),
            "price_tax_included": {"amount": 3322150},
        }]}
        trace = {}
        forecast = adapter().normalize(
            attributes,
            direction=MarketPriceDirection.IMPORT,
            active_currency="EUR",
            diagnostics=trace,
        )
        self.assertEqual(len(forecast.points), 1)
        self.assertEqual(trace["start_date_type"], "datetime")
        self.assertEqual(trace["datetime_inputs"], 2)
        self.assertEqual(trace["invalid_timestamps"], 0)

    def test_iso_parser_fallback_keeps_valid_forecast(self):
        source = ZonneplanForecastAdapter(
            now=NOW,
            default_timezone=timezone(timedelta(hours=1)),
            parse_datetime=lambda _: None,
        )
        trace = {}
        forecast = source.normalize(
            {"forecast": [{
                "start_date": "2026-11-28T12:00:00+01:00",
                "end_date": "2026-11-28T12:15:00+01:00",
                "price_tax_included": {"amount": 3322150},
            }]},
            direction=MarketPriceDirection.IMPORT,
            active_currency="EUR",
            diagnostics=trace,
        )
        self.assertEqual(len(forecast.points), 1)
        self.assertEqual(trace["start_date_type"], "str")
        self.assertEqual(trace["iso_fallbacks"], 2)

    def test_trace_counts_usable_and_past_zonneplan_intervals(self):
        now = datetime(2026, 11, 29, 13, 54, tzinfo=timezone.utc)
        attributes = {"forecast": [
            {
                "start_date": "2026-11-28T12:00:00+01:00",
                "end_date": "2026-11-28T12:15:00+01:00",
                "price_tax_included": {"amount": 3301702},
            },
            {
                "start_date": "2026-11-29T14:45:00+01:00",
                "end_date": "2026-11-29T15:00:00+01:00",
                "price_tax_included": {"amount": 3861569},
            },
        ]}
        states = {"sensor.zonneplan": SimpleNamespace(attributes=attributes)}
        trace = {}
        forecast = read_import_price_forecast(
            entity_ids=("sensor.zonneplan", "sensor.zonneplan"),
            state_getter=states.get,
            now=now,
            default_timezone=timezone(timedelta(hours=1)),
            parse_datetime=parse_date,
            active_currency="EUR",
            diagnostics=trace,
        )
        self.assertEqual(len(forecast.points), 1)
        self.assertEqual(trace["result"], "forecast_available")
        self.assertEqual(trace["selected_adapter"], "zonneplan_forecast")
        self.assertEqual(len(trace["sources"]), 1)
        self.assertEqual(trace["sources"][0]["forecast_item_count"], 2)
        self.assertEqual(trace["sources"][0]["past_intervals"], 1)
        self.assertEqual(trace["sources"][0]["accepted_points"], 1)
        self.assertNotIn("sensor.zonneplan", str(trace))

    def test_trace_distinguishes_missing_attribute_and_invalid_timestamp(self):
        states = {
            "sensor.empty": SimpleNamespace(attributes={}),
            "sensor.bad": SimpleNamespace(attributes={"forecast": [{
                "start_date": "not-a-date",
                "price_tax_included": {"amount": 3301702},
            }]}),
        }
        trace = {}
        forecast = read_import_price_forecast(
            entity_ids=states,
            state_getter=states.get,
            now=NOW,
            default_timezone=timezone(timedelta(hours=1)),
            parse_datetime=parse_date,
            active_currency="EUR",
            diagnostics=trace,
        )
        self.assertEqual(forecast.points, ())
        self.assertEqual(trace["result"], "no_usable_forecast")
        self.assertEqual(trace["sources"][0]["result"], "unsupported_attributes")
        self.assertEqual(trace["sources"][1]["invalid_timestamps"], 1)

    def test_existing_legacy_forecast_source_keeps_priority(self):
        states = {
            "sensor.legacy": SimpleNamespace(attributes={"rates": [{
                "start": "2026-11-28T12:00:00+01:00",
                "end": "2026-11-28T13:00:00+01:00",
                "price": 0.21,
            }]}),
            "sensor.zonneplan": SimpleNamespace(attributes={"forecast": [{
                "start_date": "2026-11-28T12:00:00+01:00",
                "end_date": "2026-11-28T12:15:00+01:00",
                "price_tax_included": {"amount": 3322150},
            }]}),
        }
        forecast = read_import_price_forecast(
            entity_ids=("sensor.legacy", "sensor.zonneplan"),
            state_getter=states.get,
            now=NOW,
            default_timezone=timezone(timedelta(hours=1)),
            parse_datetime=parse_date,
            active_currency="EUR",
        )
        self.assertIsNotNone(forecast)
        self.assertEqual(forecast.points[0].price, 0.21)

    def test_forecast_falls_back_to_current_sensor_when_separate_source_has_none(self):
        states = {
            "sensor.separate": SimpleNamespace(attributes={}),
            "sensor.zonneplan": SimpleNamespace(attributes={"forecast": [{
                "start_date": "2026-11-28T12:00:00+01:00",
                "end_date": "2026-11-28T12:15:00+01:00",
                "price_tax_included": {"amount": 3322150},
            }]}),
        }
        forecast = read_import_price_forecast(
            entity_ids=("sensor.separate", "sensor.zonneplan"),
            state_getter=states.get,
            now=NOW,
            default_timezone=timezone(timedelta(hours=1)),
            parse_datetime=parse_date,
            active_currency="EUR",
        )
        self.assertIsNotNone(forecast)
        self.assertAlmostEqual(forecast.points[0].price, 0.332215)

    def test_quarter_hour_tariff_uses_tax_inclusive_amount_and_actual_intervals(self):
        attributes = {"forecast": [
            {
                "start_date": "2026-11-28T12:00:00+01:00",
                "end_date": "2026-11-28T12:15:00+01:00",
                "price_tax_included": {"amount": 3322150},
                "price_tax_excluded": {"amount": 2213669},
            },
            {
                "start_date": "2026-11-28T12:15:00+01:00",
                "end_date": "2026-11-28T12:30:00+01:00",
                "price_tax_included": {"amount": 3297587},
            },
        ]}
        source = SimpleNamespace(
            state="0.332215", attributes={"unit_of_measurement": "€/kWh", **attributes},
            last_updated=NOW,
        )
        current = MarketPriceSourceAdapter(
            source=GenericStatePriceSource("sensor.zonneplan", lambda _: source),
            normalizer=NumericPriceNormalizer(now=NOW),
            direction=MarketPriceDirection.IMPORT,
            active_currency="EUR",
        ).read()
        self.assertTrue(current.valid)
        self.assertAlmostEqual(current.current_price, 0.332215)
        self.assertTrue(adapter().supports(attributes))
        forecast = adapter().normalize(
            attributes, direction=MarketPriceDirection.IMPORT,
            active_currency="EUR",
        )
        self.assertEqual(len(forecast.points), 2)
        self.assertAlmostEqual(forecast.points[0].price, 0.332215)
        self.assertEqual(
            forecast.points[0].end - forecast.points[0].start,
            timedelta(minutes=15),
        )
        self.assertEqual(len(planning_price_points(replace(current, forecast=forecast))), 2)

    def test_legacy_flat_zonneplan_hourly_forecast_infers_last_end(self):
        forecast = adapter().normalize({"forecast": [
            {"start_date": "2026-11-28T12:00:00+01:00", "electricity_price": 3301702},
            {"start_date": "2026-11-28T13:00:00+01:00", "electricity_price": 3364077},
        ]}, direction=MarketPriceDirection.IMPORT, active_currency="EUR")
        self.assertEqual(len(forecast.points), 2)
        self.assertAlmostEqual(forecast.points[1].price, 0.3364077)
        self.assertEqual((forecast.points[1].end - forecast.points[1].start).total_seconds(), 3600)

    def test_invalid_or_other_currency_forecasts_do_not_create_prices(self):
        attributes = {"forecast": [
            {"start_date": "2026-11-28T12:00:00+01:00",
             "end_date": "2026-11-28T12:15:00+01:00",
             "price_tax_included": {"amount": "nan"}},
        ]}
        self.assertEqual(adapter().normalize(
            attributes, direction=MarketPriceDirection.IMPORT,
            active_currency="EUR",
        ).points, ())
        self.assertEqual(adapter().normalize(
            {"forecast": [{"start_date": "2026-11-28T12:00:00+01:00",
                           "electricity_price": 3301702}]},
            direction=MarketPriceDirection.IMPORT, active_currency="USD",
        ).points, ())
        self.assertFalse(adapter().supports({"forecast": [{"price": 0.33}]}))


if __name__ == "__main__":
    unittest.main()
