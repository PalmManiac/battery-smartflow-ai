"""Dev9 regression scenarios for modes, fallbacks and optional data."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from support import bootstrap


bootstrap()

from custom_components.battery_smartflow_ai.const import (  # noqa: E402
    AI_MODE_AUTOMATIC,
    AI_MODE_MANUAL,
    AI_MODE_SUMMER,
    AI_MODES,
    normalize_ai_mode,
)
from custom_components.battery_smartflow_ai.decision_engine import (  # noqa: E402
    DecisionContext,
    DecisionEngine,
    LearnedPlanningRule,
    PvHouseLoadPassthroughRule,
    PvRule,
    PricePoint,
)
from custom_components.battery_smartflow_ai.learned_planning import (  # noqa: E402
    LearnedSlotModel,
    LearningChargePowerSample,
    LearningReadiness,
    build_learned_charge_plan,
    learned_typical_charge_power_w,
    requested_charge_power_w,
)
from custom_components.battery_smartflow_ai.market_price import (  # noqa: E402
    MarketPrice,
    MarketPriceDirection,
    MarketPriceForecast,
    MarketPriceValidity,
)
from custom_components.battery_smartflow_ai.strategy_adapter import (  # noqa: E402
    decision_to_strategy_decision,
)
from custom_components.battery_smartflow_ai.strategy_state import (  # noqa: E402
    StrategicState,
    VisibleState,
)


NOW = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)

PROFILE = {
    "TARGET_IMPORT_W": 20.0,
    "DISCHARGE_TARGET_IMPORT_W": 20.0,
    "TARGET_EXPORT_W": 10.0,
    "EXPORT_GUARD_W": 80.0,
    "CHARGE_DEADBAND_W": 25.0,
    "CHARGE_KP_UP": 0.5,
    "CHARGE_KP_DOWN": 0.7,
    "CHARGE_MAX_STEP_UP": 200.0,
    "CHARGE_MAX_STEP_DOWN": 250.0,
    "DISCHARGE_DEADBAND_W": 25.0,
    "DISCHARGE_KP_UP": 0.5,
    "DISCHARGE_KP_DOWN": 0.7,
    "DISCHARGE_MAX_STEP_UP": 200.0,
    "DISCHARGE_MAX_STEP_DOWN": 250.0,
    "KEEPALIVE_MIN_DEFICIT_W": 40.0,
    "KEEPALIVE_MIN_OUTPUT_W": 60.0,
}


def price_points() -> list[PricePoint]:
    return [
        PricePoint(
            start=NOW,
            end=NOW + timedelta(minutes=15),
            price=0.10,
        ),
        PricePoint(
            start=NOW + timedelta(minutes=15),
            end=NOW + timedelta(minutes=30),
            price=0.12,
        ),
        PricePoint(
            start=NOW + timedelta(minutes=30),
            end=NOW + timedelta(minutes=45),
            price=0.45,
        ),
        PricePoint(
            start=NOW + timedelta(minutes=45),
            end=NOW + timedelta(minutes=60),
            price=0.40,
        ),
    ]


def import_market_price(
    current_price: float | None,
    points: list[PricePoint],
) -> MarketPrice:
    return MarketPrice(
        direction=MarketPriceDirection.IMPORT,
        current_price=current_price,
        currency="EUR",
        unit="EUR/kWh",
        timestamp=NOW,
        source="test.normalized_import",
        validity=(
            MarketPriceValidity.VALID
            if current_price is not None
            else MarketPriceValidity.MISSING
        ),
        is_dynamic=True,
        is_fallback=False,
        forecast=MarketPriceForecast(points=tuple(points), timestamp=NOW),
    )


def export_market_price(current_price: float | None = 0.0) -> MarketPrice:
    return MarketPrice(
        direction=MarketPriceDirection.EXPORT,
        current_price=current_price,
        currency="EUR",
        unit="EUR/kWh",
        timestamp=NOW,
        source="test.normalized_export",
        validity=(
            MarketPriceValidity.VALID
            if current_price is not None
            else MarketPriceValidity.MISSING
        ),
        is_dynamic=False,
        is_fallback=False,
    )


def context(**overrides) -> DecisionContext:
    legacy_price_now = overrides.pop("price_now", 0.10)
    legacy_price_points = overrides.pop("price_points", price_points())
    legacy_feed_in_tariff = overrides.pop("feed_in_tariff", 0.0)
    legacy_market_price = overrides.pop("market_price", None)
    values = {
        "now": NOW,
        "soc": 50.0,
        "soc_min": 5.0,
        "soc_max": 100.0,
        "emergency_soc": 3.0,
        "emergency_charge_w": 300.0,
        "max_charge_w": 1000.0,
        "max_discharge_w": 1000.0,
        "grid_import_w": 500.0,
        "grid_export_w": 0.0,
        "pv_w": 0.0,
        "house_load_w": 500.0,
        "avg_charge_price": 0.20,
        "expensive_threshold": 0.32,
        "very_expensive_threshold": 0.50,
        "profit_margin_pct": 15.0,
        "ai_mode": AI_MODE_AUTOMATIC,
        "manual_action": None,
        "season": "winter",
        "profile": PROFILE,
        "prev_discharge_w": 0.0,
        "prev_charge_w": 0.0,
        "battery_capacity_kwh": 2.0,
        "automatic_strategy_active": True,
        "automatic_discharge_allowed": True,
        "automatic_peak_reserve_allowed": False,
        "automatic_valley_charge_allowed": False,
        "automatic_planning_allowed": True,
    }
    values.update(overrides)
    if "import_market_price" not in overrides:
        values["import_market_price"] = (
            legacy_market_price
            or import_market_price(legacy_price_now, legacy_price_points)
        )
    if "export_market_price" not in overrides:
        values["export_market_price"] = export_market_price(
            legacy_feed_in_tariff
        )
    return DecisionContext(**values)


class Issue1049HighPriceDischargeScenarios(unittest.TestCase):
    def _context(self, available_kwh: float, *, learned: bool = True) -> DecisionContext:
        prices = [
            PricePoint(
                start=NOW + timedelta(minutes=15 * index),
                end=NOW + timedelta(minutes=15 * (index + 1)),
                price=price,
            )
            for index, price in enumerate((0.9726, 1.30, 1.25, 1.10))
        ]
        plan = SimpleNamespace(
            status="ready",
            mode="ready",
            decision_reason="learned_charge_window_no_charge_needed",
            available_battery_energy_kwh=available_kwh,
            expected_consumption_kwh=1.95,
            reserve_margin_kwh=0.30,
            required_charge_energy_kwh=0.0,
        )
        return context(
            soc=88.0,
            soc_min=5.0,
            battery_capacity_kwh=14.0,
            grid_import_w=347.0,
            house_load_w=347.0,
            pv_w=29.0,
            max_discharge_w=2400.0,
            very_expensive_threshold=0.49,
            automatic_planning_allowed=False,
            learned_planning_enabled=learned,
            learned_charge_plan=plan if learned else None,
            import_market_price=import_market_price(0.9726, prices),
        )

    def test_excess_energy_covers_import_before_later_peak(self) -> None:
        engine = DecisionEngine()
        engine._compute_effective_discharge_threshold = lambda _ctx: 0.9146

        result = engine.evaluate(self._context(11.554))

        self.assertEqual(result.action, "discharge")
        self.assertEqual(result.reason, "very_expensive_force_discharge")

    def test_small_reserve_margin_still_waits_for_later_peak(self) -> None:
        engine = DecisionEngine()
        engine._compute_effective_discharge_threshold = lambda _ctx: 0.9146

        result = engine.evaluate(self._context(2.40))

        self.assertNotEqual(result.action, "discharge")

    def test_missing_learned_forecast_keeps_relative_price_guard(self) -> None:
        engine = DecisionEngine()
        engine._compute_effective_discharge_threshold = lambda _ctx: 0.9146

        result = engine.evaluate(self._context(11.554, learned=False))

        self.assertNotEqual(result.action, "discharge")

    def test_planned_charge_need_keeps_relative_price_guard(self) -> None:
        engine = DecisionEngine()
        engine._compute_effective_discharge_threshold = lambda _ctx: 0.9146
        ctx = self._context(11.554)
        ctx.learned_charge_plan.mode = "charge"
        ctx.learned_charge_plan.decision_reason = "learned_charge_window_active"
        ctx.learned_charge_plan.required_charge_energy_kwh = 3.0

        result = engine.evaluate(ctx)

        self.assertNotEqual(result.action, "discharge")


class Dev9ModeScenarios(unittest.TestCase):
    def test_winter_is_migrated_and_no_longer_selectable(self) -> None:
        self.assertEqual(
            AI_MODES,
            [AI_MODE_AUTOMATIC, AI_MODE_SUMMER, AI_MODE_MANUAL],
        )
        self.assertEqual(normalize_ai_mode("winter"), AI_MODE_AUTOMATIC)
        self.assertEqual(normalize_ai_mode("invalid"), AI_MODE_AUTOMATIC)
        self.assertEqual(normalize_ai_mode(AI_MODE_SUMMER), AI_MODE_SUMMER)


    def test_force_discharge_price_wins_over_optional_reserve_charge(self) -> None:
        prices = [
            PricePoint(
                start=NOW,
                end=NOW + timedelta(minutes=15),
                price=0.3545,
            ),
            PricePoint(
                start=NOW + timedelta(minutes=15),
                end=NOW + timedelta(minutes=30),
                price=0.30,
            ),
            PricePoint(
                start=NOW + timedelta(minutes=30),
                end=NOW + timedelta(minutes=45),
                price=0.32,
            ),
            PricePoint(
                start=NOW + timedelta(minutes=45),
                end=NOW + timedelta(minutes=60),
                price=0.31,
            ),
            PricePoint(
                start=NOW + timedelta(minutes=60),
                end=NOW + timedelta(minutes=75),
                price=0.33,
            ),
        ]
        engine = DecisionEngine()
        engine._compute_effective_discharge_threshold = lambda _ctx: 0.369

        result = engine.evaluate(
            context(
                soc=66.0,
                soc_min=10.0,
                soc_max=100.0,
                battery_capacity_kwh=9.22,
                max_charge_w=2400.0,
                max_discharge_w=2400.0,
                very_expensive_threshold=0.25,
                automatic_peak_reserve_allowed=True,
                automatic_peak_reserve_reason=(
                    "weak_pv_and_reserve_need_allow_peak_reserve"
                ),
                automatic_discharge_allowed=True,
                import_market_price=import_market_price(0.3545, prices),
            )
        )

        self.assertEqual(result.action, "discharge")
        self.assertEqual(result.reason, "very_expensive_force_discharge")
        selection = engine.last_strategy_selection
        self.assertEqual(selection["selected_rule"], "PeakRule")
        self.assertNotIn(
            "summer_peak_reserve_charge",
            [candidate["reason"] for candidate in selection["candidates"]],
        )

    def test_weak_reserve_targets_match_hysteresis_exit_soc(self) -> None:
        engine = DecisionEngine()
        base = {
            "soc": 60.0,
            "soc_min": 10.0,
            "soc_max": 100.0,
            "automatic_strategy_active": True,
            "automatic_peak_reserve_allowed": True,
        }

        weak_pv_target = engine._reserve_target_soc(
            context(
                **base,
                automatic_peak_reserve_reason=(
                    "weak_pv_and_reserve_need_allow_peak_reserve"
                ),
            )
        )
        mixed_forecast_target = engine._reserve_target_soc(
            context(
                **base,
                automatic_peak_reserve_reason=(
                    "mixed_forecast_and_reserve_allow_peak_reserve"
                ),
            )
        )
        strong_reason_target = engine._reserve_target_soc(
            context(
                **base,
                automatic_peak_reserve_reason=(
                    "poor_forecast_allows_peak_reserve"
                ),
            )
        )

        self.assertAlmostEqual(weak_pv_target or 0.0, 68.5)
        self.assertAlmostEqual(mixed_forecast_target or 0.0, 59.5)
        self.assertEqual(strong_reason_target, 100.0)

    def test_reserve_charge_does_not_restart_inside_completion_tolerance(self) -> None:
        engine = DecisionEngine()
        engine.evaluate(
            context(
                soc=68.4,
                soc_min=10.0,
                soc_max=100.0,
                automatic_strategy_active=True,
                automatic_peak_reserve_allowed=True,
                automatic_peak_reserve_reason=(
                    "weak_pv_and_reserve_need_allow_peak_reserve"
                ),
            )
        )

        self.assertNotIn(
            "summer_peak_reserve_charge",
            [
                candidate["reason"]
                for candidate in engine.last_strategy_selection["candidates"]
            ],
        )

    def test_automatic_decision_is_not_switched_by_season(self) -> None:
        engine = DecisionEngine()
        winter = engine.evaluate(context(season="winter"))
        summer = engine.evaluate(context(season="summer"))

        self.assertEqual(winter.reason, summer.reason)
        self.assertEqual(winter.action, summer.action)
        self.assertEqual(winter.charge_w, summer.charge_w)
        self.assertEqual(winter.discharge_w, summer.discharge_w)

    def test_autarky_covers_load_but_never_starts_price_planning(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                ai_mode=AI_MODE_SUMMER,
                season="summer",
                automatic_planning_allowed=True,
            )
        )

        self.assertEqual(result.reason, "summer_cover_deficit")

    def test_active_pv_charge_reduces_input_before_autarky_handover(self) -> None:
        """Issue #190: 53 W import must not collapse 278 W INPUT to zero."""

        result = DecisionEngine().evaluate(
            context(
                ai_mode=AI_MODE_SUMMER,
                soc=45.0,
                soc_min=12.0,
                grid_import_w=53.0,
                grid_export_w=0.0,
                pv_w=417.0,
                house_load_w=179.0,
                prev_charge_w=278.0,
                # Reproduce the stale prior OUTPUT evidence from the trace.
                # Before #360 this prevents the PV-charge keepalive and lets
                # Autarky request the blocked INPUT -> OUTPUT handover.
                last_output_w=800.0,
                pv_charge_start_export_w=0.0,
                pv_charge_latched=True,
                pv_charge_stop_counter=0,
                profile={
                    **PROFILE,
                    "PV_HOUSELOAD_PASSTHROUGH": True,
                },
            )
        )

        self.assertEqual(result.action, "charge")
        self.assertEqual(result.reason, "pv_surplus_charge")
        self.assertGreater(result.charge_w, 0.0)
        self.assertLess(result.charge_w, 278.0)

    def test_real_deficit_still_hands_active_pv_charge_to_autarky(self) -> None:
        """A load deficit remaining after INPUT removal still permits OUTPUT."""

        result = DecisionEngine().evaluate(
            context(
                ai_mode=AI_MODE_SUMMER,
                soc=45.0,
                soc_min=12.0,
                grid_import_w=1073.0,
                grid_export_w=0.0,
                pv_w=1232.0,
                house_load_w=1748.0,
                prev_charge_w=566.0,
                pv_charge_start_export_w=0.0,
                pv_charge_latched=True,
                pv_charge_stop_counter=8,
                profile={
                    **PROFILE,
                    "PV_HOUSELOAD_PASSTHROUGH": True,
                },
            )
        )

        self.assertEqual(result.action, "discharge")
        self.assertEqual(result.reason, "summer_cover_deficit")
        self.assertEqual(result.action, "discharge")
        self.assertGreater(result.discharge_w, 0.0)


class Dev9FallbackScenarios(unittest.TestCase):
    def test_invalid_grid_data_forces_safe_idle(self) -> None:
        result = DecisionEngine().evaluate(
            context(grid_sensor_valid=False)
        )
        strategy = decision_to_strategy_decision(result)

        self.assertEqual(result.reason, "grid_sensor_invalid")
        self.assertEqual(strategy.state, StrategicState.IDLE_SAFE)
        self.assertEqual(strategy.visible_state, VisibleState.SAFE_IDLE)
        self.assertEqual(strategy.requested_mode, "idle")

    def test_emergency_charge_overrides_grid_sensor_outage(self) -> None:
        result = DecisionEngine().evaluate(
            context(soc=2.0, grid_sensor_valid=False)
        )

        self.assertIn(
            result.reason,
            {"emergency_latched_charge", "cell_voltage_emergency_charge"},
        )
        self.assertEqual(result.action, "emergency")
        self.assertGreater(result.charge_w, 0.0)

    def test_invalid_soc_limits_force_safe_idle(self) -> None:
        result = DecisionEngine().evaluate(
            context(soc_limits_valid=False)
        )
        strategy = decision_to_strategy_decision(result)

        self.assertEqual(result.reason, "soc_limits_invalid")
        self.assertEqual(strategy.state, StrategicState.IDLE_SAFE)

    def test_invalid_power_limits_force_safe_idle(self) -> None:
        result = DecisionEngine().evaluate(
            context(power_limits_valid=False)
        )

        self.assertEqual(result.reason, "power_limits_invalid")
        self.assertEqual(result.action, "idle")

    def test_manual_action_remains_available_without_grid_sensor(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                ai_mode=AI_MODE_MANUAL,
                manual_action="discharge",
                grid_sensor_configured=False,
                grid_sensor_valid=False,
            )
        )

        self.assertEqual(result.reason, "manual_discharge")
        self.assertEqual(result.action, "discharge")

    def test_manual_load_following_uses_aggregate_group_ceiling(self) -> None:
        common = dict(
            ai_mode=AI_MODE_MANUAL,
            manual_action="discharge",
            grid_import_w=1490.0,
            house_load_w=1790.0,
            prev_discharge_w=1200.0,
        )
        selected_device_result = DecisionEngine().evaluate(
            context(**common, max_discharge_w=1200.0)
        )
        group_result = DecisionEngine().evaluate(
            context(**common, max_discharge_w=2400.0)
        )

        self.assertEqual(selected_device_result.discharge_w, 1200.0)
        self.assertGreater(group_result.discharge_w, 1200.0)
        self.assertLessEqual(group_result.discharge_w, 2400.0)

    def test_manual_pv_surplus_action_uses_existing_confirmed_surplus_logic(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                ai_mode=AI_MODE_MANUAL,
                manual_action="pv_surplus",
                pv_sensor_valid=True,
                pv_w=1200.0,
                house_load_w=500.0,
                grid_export_w=250.0,
                grid_import_w=0.0,
                pv_charge_start_export_w=80.0,
                pv_charge_start_counter=2,
                automatic_planning_allowed=False,
            )
        )

        self.assertEqual(result.reason, "pv_surplus_charge")
        self.assertEqual(result.action, "charge")
        self.assertGreater(result.charge_w, 0.0)

    def test_manual_pv_surplus_action_never_falls_back_to_grid_charge(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                ai_mode=AI_MODE_MANUAL,
                manual_action="pv_surplus",
                pv_sensor_valid=True,
                pv_w=250.0,
                house_load_w=600.0,
                grid_export_w=0.0,
                grid_import_w=350.0,
                automatic_planning_allowed=False,
            )
        )

        self.assertNotEqual(result.action, "charge")
        self.assertNotIn(result.reason, {"manual_charge", "pv_surplus_charge"})

    def test_automatic_requires_a_configured_grid_sensor(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                grid_sensor_configured=False,
                grid_sensor_valid=False,
            )
        )

        self.assertEqual(result.reason, "grid_sensor_invalid")
        self.assertEqual(result.action, "idle")


class Dev9OptionalDataScenarios(unittest.TestCase):
    @staticmethod
    def _waiting_learned_plan() -> SimpleNamespace:
        return SimpleNamespace(
            status="ready",
            mode="wait",
            decision_reason="learned_charge_window_wait",
            required_charge_energy_kwh=1.0,
            requested_charge_power_w=1000.0,
        )

    def test_issue_255_very_cheap_near_zero_price_overrides_learned_wait(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                price_now=-0.00001,
                very_cheap_price=0.02,
                pv_w=1000.0,
                house_load_w=200.0,
                grid_import_w=0.0,
                feed_in_tariff=0.0,
                learned_planning_enabled=True,
                learned_charge_plan=self._waiting_learned_plan(),
            )
        )

        self.assertEqual(result.reason, "very_cheap_force_charge")
        self.assertEqual(result.action, "charge")
        self.assertEqual(result.charge_w, 1000.0)

    def test_zero_price_is_equivalent_to_pv_without_feed_in_tariff(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                price_now=0.0,
                very_cheap_price=0.02,
                pv_w=1000.0,
                house_load_w=200.0,
                grid_import_w=0.0,
                feed_in_tariff=0.0,
            )
        )

        self.assertEqual(result.reason, "very_cheap_force_charge")

    def test_normal_price_still_respects_waiting_learned_window(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                price_now=0.10,
                very_cheap_price=0.02,
                learned_planning_enabled=True,
                learned_charge_plan=self._waiting_learned_plan(),
            )
        )

        self.assertEqual(result.reason, "learned_charge_window_wait")
        self.assertEqual(result.action, "idle")

    def test_active_learned_window_bypasses_coarse_pv_planning_gate(self) -> None:
        plan = SimpleNamespace(
            status="ready",
            mode="charge",
            decision_reason="learned_charge_window_active",
            required_charge_energy_kwh=1.5,
            requested_charge_power_w=1000.0,
        )

        result = DecisionEngine().evaluate(
            context(
                learned_planning_enabled=True,
                learned_charge_plan=plan,
                automatic_planning_allowed=False,
            )
        )

        self.assertEqual(result.reason, "learned_charge_window_active")
        self.assertEqual(result.action, "charge")
        self.assertEqual(result.charge_w, 1000.0)

    def test_missing_price_only_blocks_price_strategies(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                ai_mode=AI_MODE_SUMMER,
                season="summer",
                price_now=None,
                price_points=[],
            )
        )

        self.assertEqual(result.reason, "summer_cover_deficit")
        self.assertEqual(result.action, "discharge")

    def test_missing_forecast_does_not_block_classic_planning(self) -> None:
        base = context(forecast=None)
        result = DecisionEngine().evaluate(
            replace(
                base,
                battery_capacity_kwh=10.0,
                soc=20.0,
            )
        )

        self.assertEqual(result.reason, "planning_latest_start")
        self.assertEqual(result.action, "charge")

    def test_invalid_pv_sensor_cannot_create_pv_charge(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                pv_sensor_valid=False,
                pv_w=0.0,
                grid_import_w=0.0,
                grid_export_w=900.0,
                price_now=None,
                price_points=[],
                automatic_planning_allowed=False,
            )
        )

        self.assertNotEqual(result.reason, "pv_surplus_charge")

    def test_partial_pv_requires_independent_export_evidence(self) -> None:
        base = context(
            pv_sensor_valid=False,
            pv_partial_w=1460.0,
            pv_w=0.0,
            grid_import_w=0.0,
            grid_export_w=500.0,
            pv_charge_start_counter=10,
            automatic_planning_allowed=False,
        )
        rule = PvRule()
        result = rule.evaluate(DecisionEngine(), base)
        self.assertIsNotNone(result)
        self.assertEqual(result.reason, "pv_surplus_charge")
        for changes in (
            {"grid_sensor_valid": False},
            {"grid_export_w": 0.0},
            {"battery_discharge_w": 500.0},
            {"pv_partial_w": None},
            {"pv_partial_w": 0.0},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(rule.evaluate(DecisionEngine(), replace(base, **changes)))

    def test_legacy_reasons_have_neutral_strategic_labels(self) -> None:
        autarky = DecisionEngine().evaluate(
            context(ai_mode=AI_MODE_SUMMER, season="summer")
        )
        strategy = decision_to_strategy_decision(autarky)

        self.assertEqual(strategy.source_reason, "summer_cover_deficit")
        self.assertEqual(strategy.strategic_reason, "load_coverage")


class Dev6ToDev8RegressionScenarios(unittest.TestCase):
    def test_planned_prepeak_charge_can_exit_active_passthrough(self) -> None:
        plan = SimpleNamespace(
            status="active",
            mode="charge",
            decision_reason="learned_charge_window_latest_start_reached",
            required_charge_energy_kwh=0.8,
        )
        ctx = context(
            pv_sensor_valid=True,
            profile={**PROFILE, "PV_HOUSELOAD_PASSTHROUGH": True},
            pv_houseload_passthrough_active=True,
            pv_houseload_passthrough_target_w=600.0,
            learned_planning_enabled=True,
            learned_charge_plan=plan,
        )

        result = PvHouseLoadPassthroughRule().evaluate(DecisionEngine(), ctx)

        self.assertIsNone(result)

    def test_dev7_directional_blocker_keeps_valid_pv_charge(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                additional_battery_charge_w=400.0,
                grid_import_w=0.0,
                grid_export_w=500.0,
                pv_w=1200.0,
                house_load_w=300.0,
                pv_charge_start_counter=3,
                automatic_planning_allowed=False,
            )
        )

        self.assertEqual(result.reason, "pv_surplus_charge")
        self.assertEqual(result.action, "charge")

    def test_dev8_full_soc_passthrough_remains_selected(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                soc=100.0,
                pv_w=900.0,
                house_load_w=600.0,
                profile={
                    **PROFILE,
                    "PV_HOUSELOAD_PASSTHROUGH": True,
                },
                pv_houseload_passthrough_active=True,
                pv_houseload_passthrough_target_w=600.0,
                automatic_planning_allowed=False,
            )
        )

        self.assertEqual(result.reason, "pv_house_load_passthrough")
        self.assertEqual(result.action, "passthrough")
        self.assertEqual(result.discharge_w, 600.0)

    def test_dev8_2_offgrid_load_does_not_block_planned_charge(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                battery_capacity_kwh=10.0,
                soc=20.0,
                offgrid_load_active=True,
                offgrid_active=True,
            )
        )

        self.assertEqual(result.reason, "planning_latest_start")
        self.assertEqual(result.action, "charge")

    def test_dev8_3_has_no_hidden_reserve_discharge_floor(self) -> None:
        result = DecisionEngine().evaluate(
            context(
                soc=10.0,
                price_now=0.45,
                avg_charge_price=0.10,
                automatic_planning_allowed=False,
            )
        )

        self.assertIn(
            result.reason,
            {
                "adaptive_peak_discharge",
                "price_based_discharge",
            },
        )
        self.assertEqual(result.action, "discharge")


class Dev9Point1ChargePowerScenarios(unittest.TestCase):
    def test_discharge_threshold_prefers_current_cycle_price(self) -> None:
        engine = DecisionEngine()
        points = [
            PricePoint(
                start=NOW + timedelta(minutes=15 * index),
                end=NOW + timedelta(minutes=15 * (index + 1)),
                price=price,
            )
            for index, price in enumerate((0.2699, 0.28, 0.3035, 0.29))
        ]
        ctx = context(
            avg_charge_price=0.219093865830298,
            economics_average_battery_charge_price=0.311635183542317,
            profit_margin_pct=20.0,
            price_now=0.2699,
            price_points=points,
            peak_factor=1.35,
            valley_factor=0.8,
        )

        self.assertAlmostEqual(
            engine._compute_economic_discharge_threshold(ctx),
            0.2629126389963576,
        )
        current_cycle_effective = engine._compute_effective_discharge_threshold(
            ctx
        )
        lifetime_fallback_effective = engine._compute_effective_discharge_threshold(
            context(
                avg_charge_price=None,
                economics_average_battery_charge_price=0.311635183542317,
                profit_margin_pct=20.0,
                price_now=0.2699,
                price_points=points,
                peak_factor=1.35,
                valley_factor=0.8,
            )
        )
        self.assertLess(current_cycle_effective, 0.3035)
        self.assertGreater(lifetime_fallback_effective, 0.3035)

    def test_discharge_threshold_falls_back_to_lifetime_economics_price(
        self,
    ) -> None:
        engine = DecisionEngine()
        ctx = context(
            avg_charge_price=None,
            economics_average_battery_charge_price=0.30,
            profit_margin_pct=20.0,
        )

        self.assertAlmostEqual(
            engine._compute_economic_discharge_threshold(ctx),
            0.36,
        )

    def test_discharge_threshold_falls_back_to_current_price_without_lifetime(
        self,
    ) -> None:
        engine = DecisionEngine()
        ctx = context(
            avg_charge_price=0.10,
            economics_average_battery_charge_price=None,
            profit_margin_pct=20.0,
        )

        self.assertAlmostEqual(
            engine._compute_economic_discharge_threshold(ctx),
            0.12,
        )

    def test_remaining_cheap_window_raises_charge_power(self) -> None:
        requested = requested_charge_power_w(
            required_charge_energy_kwh=1.16,
            now=NOW,
            window_start=NOW,
            window_end=NOW + timedelta(minutes=30),
            available_charge_power_w_value=2400.0,
        )

        self.assertEqual(requested, 2400.0)

    def test_learned_rule_uses_request_instead_of_learned_estimate(self) -> None:
        plan = SimpleNamespace(
            status="active",
            mode="charge",
            decision_reason="learned_charge_window_active",
            required_charge_energy_kwh=1.16,
            effective_charge_power_w=1161.0,
            requested_charge_power_w=2320.0,
        )

        result = LearnedPlanningRule().evaluate(
            DecisionEngine(),
            context(
                max_charge_w=2400.0,
                battery_capacity_kwh=5.76,
                learned_planning_enabled=True,
                learned_charge_plan=plan,
            ),
        )

        self.assertIsNotNone(result)
        self.assertEqual(result.charge_w, 2320.0)

    def test_learned_charge_waits_when_all_future_prices_are_neutral(self) -> None:
        plan = SimpleNamespace(
            status="ready",
            mode="charge",
            decision_reason="learned_charge_window_active",
            required_charge_energy_kwh=1.0,
            requested_charge_power_w=1200.0,
        )
        neutral_prices = [
            PricePoint(
                start=NOW + timedelta(minutes=15 * index),
                end=NOW + timedelta(minutes=15 * (index + 1)),
                price=price,
            )
            for index, price in enumerate((0.1536, 0.16, 0.17, 0.16))
        ]
        result = LearnedPlanningRule().evaluate(
            DecisionEngine(),
            context(
                soc=15.0,
                profit_margin_pct=30.0,
                avg_charge_price=0.17,
                learned_planning_enabled=True,
                learned_charge_plan=plan,
                price_now=0.1536,
                price_points=neutral_prices,
            ),
        )
        self.assertIsNone(result)

    def test_complete_plan_separates_estimate_from_power_request(self) -> None:
        model = LearnedSlotModel(
            slot_kwh=[0.05] * 96,
            slot_sample_count=[7] * 96,
            data_coverage=1.0,
            history_days=7,
            usable_days=7,
            night_window_days=7,
            morning_window_days=7,
            evening_window_days=7,
        )
        readiness = LearningReadiness(
            status="ready",
            history_days=7,
            usable_days=7,
            night_window_days=7,
            morning_window_days=7,
            evening_window_days=7,
            data_coverage=1.0,
        )

        plan = build_learned_charge_plan(
            model=model,
            readiness=readiness,
            now=NOW,
            market_price=import_market_price(0.10, price_points()),
            forecast=None,
            total_battery_capacity_kwh=5.76,
            current_soc=5.0,
            soc_min=5.0,
            soc_max=100.0,
            profile_charge_limit_w=2400.0,
            current_effective_charge_cap_w=2400.0,
            learned_typical_charge_power_w=1161.0,
        )

        self.assertEqual(plan.mode, "charge")
        self.assertEqual(plan.effective_charge_power_w, 1044.9)
        self.assertGreater(plan.requested_charge_power_w, 0.0)
        self.assertLessEqual(plan.requested_charge_power_w, 2400.0)

    def test_only_unthrottled_samples_define_reachable_power(self) -> None:
        legacy_limited = [
            LearningChargePowerSample(
                ts=NOW - timedelta(minutes=index),
                power_w=1161.0,
            )
            for index in range(8)
        ]
        unthrottled = [
            LearningChargePowerSample(
                ts=NOW - timedelta(minutes=20 + index),
                power_w=2300.0,
                commanded_power_w=2400.0,
                charge_cap_w=2400.0,
            )
            for index in range(4)
        ]

        learned = learned_typical_charge_power_w(
            samples=legacy_limited + unthrottled,
            now=NOW,
        )

        self.assertEqual(learned, 2300.0)

    def test_learning_uses_sustained_upper_power_not_taper_median(self) -> None:
        measured_values = [900.0] * 12 + [2250.0, 2280.0, 2300.0, 2320.0]
        samples = [
            LearningChargePowerSample(
                ts=NOW - timedelta(minutes=index),
                power_w=power_w,
                commanded_power_w=2400.0,
                charge_cap_w=2400.0,
            )
            for index, power_w in enumerate(measured_values)
        ]

        learned = learned_typical_charge_power_w(
            samples=samples,
            now=NOW,
        )

        self.assertEqual(learned, 2290.0)


if __name__ == "__main__":
    unittest.main()
