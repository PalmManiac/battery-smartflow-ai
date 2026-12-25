"""Regression coverage for group energy in learned charge planning."""

import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.decision_engine import DecisionEngine
from custom_components.battery_smartflow_ai.group_planning_energy import (
    group_planning_energy,
)
from custom_components.battery_smartflow_ai.learned_planning import (
    LearnedSlotModel,
    LearningReadiness,
    build_learned_charge_plan,
)
from custom_components.battery_smartflow_ai.market_price import (
    MarketPrice,
    MarketPriceDirection,
    MarketPriceForecast,
    MarketPricePoint,
    MarketPriceValidity,
)


class GroupPlanningEnergyTests(unittest.TestCase):
    def test_issue_1161_uses_both_systems(self):
        energy = group_planning_energy(
            ["large", "small"], {"large": (3.84, 38), "small": (1.92, 58)}, 12, 100
        )
        self.assertAlmostEqual(energy.capacity_kwh, 5.76)
        self.assertAlmostEqual(energy.soc_pct, 44 + 2 / 3)
        self.assertAlmostEqual(energy.available_kwh, 1.8816)
        self.assertAlmostEqual(energy.chargeable_kwh, 3.1872)

        now = datetime(2026, 12, 17, tzinfo=UTC)
        points = tuple(
            MarketPricePoint(now + timedelta(hours=i), now + timedelta(hours=i + 1), p)
            for i, p in enumerate((0.2, 0.2, 0.5, 0.5))
        )
        market = MarketPrice(
            direction=MarketPriceDirection.IMPORT, current_price=0.2,
            currency="EUR", unit="EUR/kWh", timestamp=now, source="test",
            validity=MarketPriceValidity.VALID, is_dynamic=True, is_fallback=False,
            forecast=MarketPriceForecast(points=points, timestamp=now),
        )
        model = LearnedSlotModel(history_days=14, usable_days=14, data_coverage=1.0)
        readiness = LearningReadiness(status="ready")
        args = {
            "model": model, "readiness": readiness, "now": now, "market_price": market,
            "forecast": None, "soc_min": 12, "soc_max": 100,
            "profile_charge_limit_w": 1000, "current_effective_charge_cap_w": 1000,
        }
        module = "custom_components.battery_smartflow_ai.learned_planning"
        with patch(f"{module}.expected_consumption_until", return_value=1.294):
            single = build_learned_charge_plan(
                **args, total_battery_capacity_kwh=3.84, current_soc=38
            )
            group = build_learned_charge_plan(
                **args, total_battery_capacity_kwh=energy.capacity_kwh,
                current_soc=energy.soc_pct,
                available_energy_kwh_override=energy.available_kwh,
                chargeable_energy_kwh_override=energy.chargeable_kwh,
            )
        self.assertAlmostEqual(single.available_battery_energy_kwh, 0.998)
        self.assertGreater(single.required_charge_energy_kwh, 0)
        self.assertEqual(group.available_battery_energy_kwh, 1.882)
        self.assertEqual(group.max_chargeable_energy_kwh, 3.187)
        self.assertEqual(group.required_charge_energy_kwh, 0)

    def test_planning_guard_uses_group_soc_when_available(self):
        engine = DecisionEngine()
        plan = SimpleNamespace(status="ready", required_charge_energy_kwh=1,
                               planning_soc_pct=40)
        ctx = SimpleNamespace(
            learned_planning_enabled=True, learned_charge_plan=plan,
            ai_mode="automatic", automatic_strategy_active=True,
            soc=99, soc_max=100, battery_capacity_kwh=2, max_charge_w=1000,
        )
        with (
            patch.object(engine, "_current_import_price", return_value=0.2),
            patch.object(engine, "_import_price_points", return_value=[1]),
        ):
            self.assertTrue(engine._learned_planning_has_usable_charge_need(ctx))
            plan.planning_soc_pct = None
            self.assertFalse(engine._learned_planning_has_usable_charge_need(ctx))

    def test_limits_are_applied_per_system(self):
        energy = group_planning_energy(
            ["a", "b"], {"a": (2, 5), "b": (2, 95)}, 10, 90
        )
        self.assertAlmostEqual(energy.available_kwh, 1.7)
        self.assertAlmostEqual(energy.chargeable_kwh, 1.7)

    def test_incomplete_or_invalid_readings_are_not_summed(self):
        for readings in (
            {"a": (2, 50)},
            {"a": (2, 50), "b": (None, 50)},
            {"a": (2, 50), "b": (2, None)},
            {"a": (2, 50), "b": (2, float("nan"))},
            {"a": (2, 50), "b": (0, 40)},
            {"a": (2, 50), "b": (2, 101)},
        ):
            with self.subTest(readings=readings):
                self.assertIsNone(group_planning_energy(["a", "b"], readings, 12, 100))
        self.assertIsNone(group_planning_energy(["a", "a"], {"a": (2, 50)}, 12, 100))
        self.assertIsNone(group_planning_energy(["a"], {"a": (2, 50)}, 90, 10))
