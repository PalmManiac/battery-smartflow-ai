"""Tests for Home Assistant Energy solar forecast normalization."""

from datetime import datetime, timezone
from types import ModuleType, SimpleNamespace
import sys
import unittest

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.const import (  # noqa: E402
    FORECAST_STATUS_AVAILABLE,
    FORECAST_STATUS_UNAVAILABLE,
)
from custom_components.battery_smartflow_ai.forecast import (  # noqa: E402
    _compute_daily_net_energy_for_sensor,
    async_build_forecast_summary,
    async_energy_forecast_sources,
    build_energy_forecast_summary,
    device_forecast_energy_until,
    forecast_covers_planned_charge,
)
from custom_components.battery_smartflow_ai.energy_scopes import (  # noqa: E402
    normalize_energy_scope_config,
)


class FixedClock:
    def local_now(self):
        return datetime(2026, 9, 9, 10, 0, tzinfo=timezone.utc)


class EnergyForecastTests(unittest.TestCase):
    def test_only_sufficient_own_forecast_defers_planned_grid_charge(self):
        self.assertTrue(forecast_covers_planned_charge(2.0, 4.0, 20.0, 60.0))
        self.assertFalse(forecast_covers_planned_charge(0.5, 4.0, 20.0, 60.0))
        self.assertFalse(forecast_covers_planned_charge(None, 4.0, 20.0, 60.0))
        self.assertFalse(forecast_covers_planned_charge(2.0, None, 20.0, 60.0))

    def test_pv_source_device_binding_survives_scope_normalization(self):
        source = {
            "id": "roof", "name": "East roof", "mode": "aggregate",
            "power_entities": [], "forecast_entry_ids": ["roof_east"],
            "device_id": "hyper_east",
        }
        scope = {
            "name": "Home", "group_ids": ["home"], "grid_mode": "none",
            "pv_sources": [source],
        }
        normalized = normalize_energy_scope_config({"scopes": {"home": scope}})
        self.assertEqual(
            normalized["scopes"]["home"]["pv_sources"][0]["device_id"],
            "hyper_east",
        )
        del source["device_id"]
        legacy = normalize_energy_scope_config({"scopes": {"home": scope}})
        self.assertNotIn("device_id", legacy["scopes"]["home"]["pv_sources"][0])

    def test_identically_named_device_sources_stay_separate(self):
        sources = [
            {"id": "east", "name": "Hyper 2000", "mode": "aggregate",
             "power_entities": [], "forecast_entry_ids": ["east_forecast"],
             "device_id": "hyper_east"},
            {"id": "south", "name": "Hyper 2000", "mode": "aggregate",
             "power_entities": [], "forecast_entry_ids": ["south_forecast"],
             "device_id": "hyper_south"},
        ]
        scope = {"name": "Home", "group_ids": ["home"],
                 "grid_mode": "none", "pv_sources": sources}
        config = {"scopes": {"home": scope}}
        self.assertEqual(len(normalize_energy_scope_config(config)["scopes"]["home"]["pv_sources"]), 2)
        sources[1]["forecast_entry_ids"] = ["east_forecast"]
        with self.assertRaisesRegex(ValueError, "duplicate_pv_forecast"):
            normalize_energy_scope_config(config)
        sources[1]["forecast_entry_ids"] = ["south_forecast"]
        sources[1]["device_id"] = "hyper_east"
        with self.assertRaisesRegex(ValueError, "duplicate_pv_source_name"):
            normalize_energy_scope_config(config)

    def test_device_forecast_keeps_roofs_separate_and_missing_data_open(self):
        now = datetime(2026, 9, 9, 10, tzinfo=timezone.utc)
        sources = [
            {"device_id": "east", "forecast_entry_ids": ["roof_east"]},
            {"device_id": "south", "forecast_entry_ids": ["roof_south"]},
            {"device_id": "missing", "forecast_entry_ids": ["offline"]},
            {"forecast_entry_ids": ["shared"]},
        ]
        forecasts = {
            "roof_east": {"wh_hours": {now.isoformat(): 2000}},
            "roof_south": {"wh_hours": {now.isoformat(): 500}},
            "shared": {"wh_hours": {now.isoformat(): 9000}},
        }
        result = device_forecast_energy_until(
            sources, forecasts, now_local=now,
            deadline=now.replace(hour=11), forecast_base_load_w=0,
        )
        self.assertEqual(result, {"east": 2.0, "south": 0.5, "missing": None})
        self.assertIsNone(device_forecast_energy_until(
            [{"device_id": "east", "forecast_entry_ids": ["roof_east"]}],
            forecasts, now_local=now, deadline=now.replace(hour=9),
            forecast_base_load_w=0,
        )["east"])

    def test_remaining_daily_forecast_ignores_elapsed_intervals(self):
        intervals = [
            {"period_start": "2026-09-09T09:00:00+00:00", "pv_estimate": 1.0},
            {"period_start": "2026-09-09T10:00:00+00:00", "pv_estimate": 1.0},
            {"period_start": "2026-09-09T11:00:00+00:00", "pv_estimate": 1.0},
        ]
        state = SimpleNamespace(attributes={"detailedHourly": intervals})
        hass = SimpleNamespace(states=SimpleNamespace(get=lambda _entity_id: state))

        remaining = _compute_daily_net_energy_for_sensor(
            hass=hass,
            entity_id="sensor.pv_forecast",
            fallback_state_kwh=3.0,
            target_date=datetime(2026, 9, 9, tzinfo=timezone.utc).date(),
            forecast_base_load_w=0.0,
            now_local=datetime(2026, 9, 9, 10, 30, tzinfo=timezone.utc),
        )

        self.assertEqual(remaining, 1.5)

    def test_multiple_energy_forecasts_are_aggregated_and_windowed(self):
        now = datetime(2026, 9, 9, 10, 30, tzinfo=timezone.utc)
        first = {
            "wh_hours": {
                "2026-09-09T10:00:00+00:00": 600,
                "2026-09-09T11:00:00+00:00": 1200,
                "2026-09-09T12:00:00+00:00": 600,
                "2026-09-10T10:00:00+00:00": 600,
            }
        }
        second = {
            "wh_hours": {
                "2026-09-09T10:00:00+00:00": 400,
                "2026-09-09T11:00:00+00:00": 800,
                "2026-09-09T12:00:00+00:00": 400,
                "2026-09-10T10:00:00+00:00": 400,
            }
        }

        result = build_energy_forecast_summary(
            [first, second],
            now_local=now,
            forecast_base_load_w=300,
            source_name="East, West",
        )

        self.assertEqual(result.status, FORECAST_STATUS_AVAILABLE)
        self.assertEqual(result.source_name, "East, West")
        self.assertEqual(result.next_3h_kwh, 2.75)
        self.assertEqual(result.next_6h_kwh, 2.75)
        self.assertEqual(result.tomorrow_kwh, 0.7)
        self.assertEqual(result.gross_remaining_today_kwh, 3.5)
        self.assertEqual(result.gross_tomorrow_kwh, 1.0)
        self.assertEqual(result.gross_next_3h_kwh, 3.5)
        self.assertEqual(result.gross_next_6h_kwh, 3.5)
        self.assertEqual(result.peak_today_w, 2000.0)

    def test_empty_or_invalid_energy_forecast_is_unavailable(self):
        result = build_energy_forecast_summary(
            [{"wh_hours": {"invalid": "unknown"}}],
            now_local=datetime(2026, 9, 9, tzinfo=timezone.utc),
            source_name="Forecast",
        )
        self.assertEqual(result.status, FORECAST_STATUS_UNAVAILABLE)
        self.assertEqual(result.source_name, "Forecast")


class EnergyForecastApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        components = ModuleType("homeassistant.components")
        components.__path__ = []
        energy = ModuleType("homeassistant.components.energy")
        energy.__path__ = []
        websocket = ModuleType("homeassistant.components.energy.websocket_api")

        async def get_platforms(_hass):
            async def forecast(_hass, entry_id):
                if entry_id == "broken":
                    raise RuntimeError("provider failed")
                return {
                    "wh_hours": {"2026-09-09T10:00:00+00:00": 1000}
                }

            return {
                "forecast_solar": forecast,
                "helios_forecast": forecast,
            }

        websocket.async_get_energy_platforms = get_platforms
        sys.modules["homeassistant.components"] = components
        sys.modules["homeassistant.components.energy"] = energy
        sys.modules["homeassistant.components.energy.websocket_api"] = websocket

        entries = {
            "east": SimpleNamespace(
                entry_id="east", title="East roof", domain="forecast_solar"
            ),
            "helios": SimpleNamespace(
                entry_id="helios", title="Terrassendach", domain="helios_forecast"
            ),
            "broken": SimpleNamespace(
                entry_id="broken", title="Broken roof", domain="forecast_solar"
            ),
            "other": SimpleNamespace(
                entry_id="other", title="Weather", domain="weather"
            ),
        }
        self.hass = SimpleNamespace(
            config_entries=SimpleNamespace(
                async_entries=lambda: list(entries.values()),
                async_get_entry=entries.get,
            )
        )

    async def test_lists_only_energy_forecast_config_entries(self):
        options = await async_energy_forecast_sources(self.hass)
        self.assertEqual(
            [item["value"] for item in options], ["broken", "east", "helios"]
        )

    async def test_helios_energy_provider_uses_standard_wh_hours_contract(self):
        result = await async_build_forecast_summary(
            self.hass,
            ("helios",),
            None,
            None,
            forecast_base_load_w=0,
            clock=FixedClock(),
        )

        self.assertEqual(result.status, FORECAST_STATUS_AVAILABLE)
        self.assertEqual(result.gross_remaining_today_kwh, 1.0)
        self.assertEqual(result.source_name, "Terrassendach")

    async def test_one_failed_source_does_not_discard_available_forecast(self):
        result = await async_build_forecast_summary(
            self.hass,
            ("broken", "east"),
            None,
            None,
            forecast_base_load_w=0,
            clock=FixedClock(),
        )
        self.assertEqual(result.status, FORECAST_STATUS_UNAVAILABLE)
        self.assertEqual(result.remaining_today_kwh, 1.0)
        self.assertEqual(result.gross_remaining_today_kwh, 1.0)
        self.assertEqual(result.source_name, "Broken roof, East roof")
        self.assertEqual(result.source_diagnostics["broken"]["status"], "provider_error")
        self.assertEqual(result.source_diagnostics["east"]["status"], "available")
        self.assertEqual(result.source_diagnostics["east"]["hour_count"], 1)

    async def test_two_forecast_solar_entries_are_combined_and_kept_separate(self):
        from unittest.mock import patch
        async def forecast(_hass, entry_id):
            value = 100 if entry_id == "east" else 150
            return {"wh_hours": {"2026-09-10T10:00:00+00:00": value}}
        async def platforms(_hass):
            return {"forecast_solar": forecast}
        import homeassistant.components.energy.websocket_api as websocket
        by_entry = {}
        with patch.object(websocket, "async_get_energy_platforms", platforms):
            result = await async_build_forecast_summary(
                self.hass, ("east", "broken"), None, None,
                forecast_base_load_w=300, clock=FixedClock(), forecast_by_entry=by_entry,
            )
        self.assertEqual(result.status, FORECAST_STATUS_AVAILABLE)
        self.assertEqual(result.gross_tomorrow_kwh, 0.25)
        self.assertEqual(result.tomorrow_kwh, 0)
        self.assertEqual(result.source_diagnostics["east"]["gross_tomorrow_kwh"], 0.1)
        self.assertEqual(result.source_diagnostics["broken"]["gross_tomorrow_kwh"], 0.15)
        self.assertEqual(set(by_entry), {"east", "broken"})

    async def test_missing_and_unsupported_sources_are_reported(self):
        result = await async_build_forecast_summary(
            self.hass, ("missing", "other", "east"), None, None,
            forecast_base_load_w=0, clock=FixedClock(),
        )
        self.assertEqual(result.status, FORECAST_STATUS_UNAVAILABLE)
        self.assertEqual(result.source_diagnostics["missing"]["status"], "missing_entry")
        self.assertEqual(result.source_diagnostics["other"]["status"], "unsupported_provider")
        self.assertEqual(result.source_diagnostics["east"]["status"], "available")

    async def test_two_winter_sources_keep_gross_values_when_usable_is_zero(self):
        result = build_energy_forecast_summary(
            [
                {"wh_hours": {"2026-09-10T10:00:00+00:00": 100}},
                {"wh_hours": {"2026-09-10T10:00:00+00:00": 150}},
            ],
            now_local=FixedClock().local_now(), forecast_base_load_w=300,
        )
        self.assertEqual(result.status, FORECAST_STATUS_AVAILABLE)
        self.assertEqual(result.gross_tomorrow_kwh, 0.25)
        self.assertEqual(result.tomorrow_kwh, 0.0)

    async def test_expired_or_invalid_source_does_not_count_as_zero(self):
        from unittest.mock import patch
        async def stale(_hass, _entry_id):
            return {"wh_hours": {"2026-09-08T10:00:00+00:00": 100}}
        async def invalid(_hass, _entry_id):
            return {"wh_hours": {"2026-09-09T10:00:00+00:00": float("nan")}}
        async def platforms(_hass):
            return {"forecast_solar": stale, "helios_forecast": invalid}
        import homeassistant.components.energy.websocket_api as websocket
        with patch.object(websocket, "async_get_energy_platforms", platforms):
            result = await async_build_forecast_summary(
                self.hass, ("east", "helios"), None, None, clock=FixedClock(),
            )
        self.assertEqual(result.status, FORECAST_STATUS_UNAVAILABLE)
        self.assertEqual(result.source_diagnostics["east"]["status"], "expired")
        self.assertEqual(result.source_diagnostics["helios"]["status"], "invalid_or_empty")


if __name__ == "__main__":
    unittest.main()
