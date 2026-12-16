"""Regression tests for configured PV sources and inactive manual actions."""

import unittest

from custom_components.battery_smartflow_ai.const import (
    AI_MODE_MANUAL,
    AI_MODES,
    MANUAL_ACTIONS,
    MANUAL_STANDBY,
    effective_manual_action,
)
from custom_components.battery_smartflow_ai.pv_measurements import (
    normalize_pv_reading,
    resolve_pv_measurement,
)


class PVScopeAndManualActionTests(unittest.TestCase):
    def test_saved_action_only_applies_in_manual_mode(self) -> None:
        for action in MANUAL_ACTIONS:
            for mode in AI_MODES:
                with self.subTest(mode=mode, action=action):
                    expected = action if mode == AI_MODE_MANUAL else MANUAL_STANDBY
                    self.assertEqual(effective_manual_action(mode, action), expected)
        self.assertEqual(effective_manual_action("manual", "invalid"), MANUAL_STANDBY)
        self.assertEqual(effective_manual_action("winter", "charge"), MANUAL_STANDBY)

    def test_all_configured_sources_are_summed_including_zero(self) -> None:
        result = resolve_pv_measurement(
            [
                ("sensor.pv_east", "600"),
                ("sensor.pv_south", "373"),
                ("sensor.pv_aux", "0"),
            ],
            native_power_w=61,
        )
        self.assertEqual(result.source, "external")
        self.assertEqual(result.power_w, 973)
        self.assertEqual([r["status"] for r in result.readings], ["valid"] * 3)

    def test_incomplete_scope_never_silently_uses_native_pv(self) -> None:
        for raw, status in (
            (None, "missing"),
            ("unavailable", "unavailable"),
            ("unknown", "unknown"),
            ("NaN", "invalid"),
            ("inf", "invalid"),
        ):
            with self.subTest(raw=raw):
                result = resolve_pv_measurement(
                    [("sensor.pv_a", "500"), ("sensor.pv_b", raw)], native_power_w=61
                )
                self.assertIsNone(result.power_w)
                self.assertEqual(result.source, "external_incomplete")
                self.assertEqual(result.readings[1]["status"], status)
                self.assertEqual(result.partial_power_w, 500)

    def test_partial_subtotal_distinguishes_zero_from_no_readings(self) -> None:
        zero = resolve_pv_measurement([("sensor.a", "0"), ("sensor.b", None)], native_power_w=90)
        absent = resolve_pv_measurement([("sensor.a", None)], native_power_w=90)
        complete = resolve_pv_measurement([("sensor.a", "0")], native_power_w=90)
        self.assertEqual(zero.partial_power_w, 0)
        self.assertIsNone(absent.partial_power_w)
        self.assertIsNone(complete.partial_power_w)

    def test_pv_readings_are_normalized_to_watts(self) -> None:
        self.assertEqual(normalize_pv_reading("1.4", "kW"), 1400)
        self.assertEqual(normalize_pv_reading("35", "W"), 35)
        self.assertEqual(normalize_pv_reading("unavailable", "kW"), "unavailable")
        result = resolve_pv_measurement([("sensor.a", normalize_pv_reading("7", "kWh"))], native_power_w=None)
        self.assertEqual(result.readings[0]["status"], "invalid")

    def test_native_fallback_only_without_configured_external_sources(self) -> None:
        self.assertEqual(resolve_pv_measurement([], native_power_w=61).power_w, 61)
        self.assertEqual(resolve_pv_measurement([], native_power_w=0).source, "native")
        self.assertEqual(
            resolve_pv_measurement([], native_power_w=None).source, "unavailable"
        )
