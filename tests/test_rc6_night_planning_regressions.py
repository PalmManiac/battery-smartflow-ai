"""RC6 regressions from Beat's RC5 overnight trace in Discussion #123."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from support import bootstrap


bootstrap()

from custom_components.battery_smartflow_ai.learned_planning import (  # noqa: E402
    actionable_required_charge_energy_kwh,
    build_learned_charge_plan,
    compute_required_charge_energy_kwh,
    compute_window_slots,
    effective_charge_power_w,
    minimum_actionable_charge_energy_kwh,
    optimize_charge_window,
    requested_charge_power_w,
    required_window_slots,
    forecast_pv_credit_until,
    peak_charge_coverage_end,
    LearnedSlotModel,
    LearningReadiness,
)
from custom_components.battery_smartflow_ai.forecast import ForecastSummary  # noqa: E402
from custom_components.battery_smartflow_ai.market_price import (  # noqa: E402
    MarketPrice,
    MarketPriceDirection,
    MarketPriceForecast,
    MarketPricePoint,
    MarketPriceValidity,
)


class Rc6NightPlanningRegressionTests(unittest.TestCase):
    def test_peak_charge_target_covers_the_full_contiguous_price_peak(self) -> None:
        now = datetime(2026, 9, 21, 10, 0, tzinfo=timezone.utc)
        prices = [0.10, 0.10, 0.50, 0.55, 0.10, 0.52]
        points = [
            MarketPricePoint(
                start=now + timedelta(hours=index),
                end=now + timedelta(hours=index + 1),
                price=price,
            )
            for index, price in enumerate(prices)
        ]

        coverage_end = peak_charge_coverage_end(
            now,
            now + timedelta(hours=2),
            points,
            peak_factor=1.0,
        )

        self.assertEqual(coverage_end, now + timedelta(hours=4))

    def test_forecast_credit_reduces_ac_need_before_price_deadline(self) -> None:
        now = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)
        forecast = ForecastSummary(
            status="available",
            next_3h_kwh=1.48,
            next_6h_kwh=2.6,
            remaining_today_kwh=2.6,
            pv_outlook="good",
        )
        credit = forecast_pv_credit_until(forecast, now, now + timedelta(hours=3))
        self.assertAlmostEqual(credit, 1.332)

        raw, required = compute_required_charge_energy_kwh(
            expected_consumption_kwh=1.0,
            reserve_kwh=0.3,
            forecast_adjustment=0.0,
            available_energy_kwh=0.0,
            max_chargeable_kwh=4.0,
            forecast_pv_credit_kwh=credit,
        )
        self.assertAlmostEqual(raw, -0.032)
        self.assertEqual(required, 0.0)

    def test_forecast_credit_is_discounted_or_disabled_by_outlook(self) -> None:
        now = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)
        forecast = ForecastSummary(
            status="available",
            next_3h_kwh=1.48,
            pv_outlook="mixed",
        )
        self.assertAlmostEqual(
            forecast_pv_credit_until(forecast, now, now + timedelta(hours=3)),
            0.74,
        )
        forecast.pv_outlook = "poor"
        self.assertEqual(
            forecast_pv_credit_until(forecast, now, now + timedelta(hours=3)),
            0.0,
        )

    def _overnight_prices(self) -> list[MarketPricePoint]:
        start = datetime(2026, 8, 25, 23, 0, tzinfo=timezone.utc)
        return [
            MarketPricePoint(
                start=start + timedelta(minutes=15 * index),
                end=start + timedelta(minutes=15 * (index + 1)),
                price=0.2386 if index < 28 else 0.3047,
            )
            for index in range(40)
        ]

    def test_equal_price_preference_is_anchored_before_latest_start(self) -> None:
        points = self._overnight_prices()
        deadline = datetime(2026, 8, 26, 9, 0, tzinfo=timezone.utc)

        starts = []
        for now in (
            datetime(2026, 8, 26, 0, 31, tzinfo=timezone.utc),
            datetime(2026, 8, 26, 1, 0, tzinfo=timezone.utc),
        ):
            selected_start, *_ = optimize_charge_window(
                now=now,
                deadline=deadline,
                price_points=points,
                window_slots=16,
            )
            starts.append(selected_start)

        self.assertEqual(starts[0], datetime(2026, 8, 26, 1, 0, tzinfo=timezone.utc))
        self.assertEqual(starts[1], starts[0])

    def test_800_w_device_limit_plans_with_720_w_net_power(self) -> None:
        net_power = effective_charge_power_w(
            profile_charge_limit_w=800.0,
            learned_typical_charge_power_w=999.0,
            current_effective_charge_cap_w=800.0,
        )

        self.assertEqual(net_power, 720.0)
        self.assertEqual(
            required_window_slots(
                required_charge_energy_kwh=3.072,
                available_charge_power_w_value=net_power,
            ),
            18,
        )
        self.assertEqual(
            compute_window_slots(
                required_charge_energy_kwh=3.072,
                effective_charge_power_w_value=net_power,
            ),
            (20, 300),
        )

    def test_requested_input_compensates_for_storage_losses(self) -> None:
        start = datetime(2026, 8, 26, 1, 0, tzinfo=timezone.utc)
        end = start + timedelta(hours=4, minutes=30)

        requested = requested_charge_power_w(
            required_charge_energy_kwh=3.072,
            now=start,
            window_start=start,
            window_end=end,
            available_charge_power_w_value=800.0,
        )

        self.assertAlmostEqual(requested, 758.52, places=2)
        self.assertLessEqual(requested, 800.0)

    def test_joe_trace_ignores_need_below_two_soc_steps(self) -> None:
        minimum = minimum_actionable_charge_energy_kwh(5.32)

        self.assertAlmostEqual(minimum, 0.1064)
        self.assertLess(0.026, minimum)
        for recalculated_need in (0.001, 0.002, 0.01, 0.026, 0.079):
            with self.subTest(recalculated_need=recalculated_need):
                self.assertEqual(
                    actionable_required_charge_energy_kwh(
                        recalculated_need,
                        5.32,
                    ),
                    0.0,
                )

    def test_material_replanned_need_remains_actionable(self) -> None:
        minimum = minimum_actionable_charge_energy_kwh(5.32)

        self.assertGreater(0.141, minimum)
        self.assertEqual(
            actionable_required_charge_energy_kwh(0.141, 5.32),
            0.141,
        )

    def test_small_battery_keeps_physical_minimum_window_floor(self) -> None:
        self.assertEqual(
            minimum_actionable_charge_energy_kwh(1.92),
            0.05,
        )

    def test_joe_poor_forecast_without_pv_credit_does_not_start_ac_charge(self) -> None:
        now = datetime(2026, 11, 28, 15, 10, tzinfo=timezone.utc)
        points = tuple(
            MarketPricePoint(
                start=now + timedelta(minutes=15 * index),
                end=now + timedelta(minutes=15 * (index + 1)),
                price=0.4063,
            )
            for index in range(16)
        )
        market = MarketPrice(
            direction=MarketPriceDirection.IMPORT,
            current_price=0.4063,
            currency="EUR",
            unit="EUR/kWh",
            timestamp=now,
            source="test.joe_trace",
            validity=MarketPriceValidity.VALID,
            is_dynamic=True,
            is_fallback=False,
            forecast=MarketPriceForecast(points=points, timestamp=now),
        )
        model = LearnedSlotModel(
            history_days=14,
            usable_days=14,
            night_window_days=14,
            morning_window_days=14,
            evening_window_days=13,
            data_coverage=0.977,
        )
        readiness = LearningReadiness(
            status="ready",
            history_days=14,
            usable_days=14,
            night_window_days=14,
            morning_window_days=14,
            evening_window_days=13,
            data_coverage=0.977,
        )
        module = "custom_components.battery_smartflow_ai.learned_planning"
        with (
            patch(f"{module}.expected_consumption_until", return_value=2.538),
            patch(f"{module}.available_battery_energy_kwh", return_value=3.221),
            patch(f"{module}.reserve_margin_kwh", return_value=0.381),
            patch(f"{module}.forecast_adjustment_kwh", return_value=0.381),
            patch(f"{module}.forecast_pv_credit_until", return_value=0.0),
        ):
            plan = build_learned_charge_plan(
                model=model,
                readiness=readiness,
                now=now,
                market_price=market,
                forecast=ForecastSummary(pv_outlook="poor"),
                total_battery_capacity_kwh=5.32,
                current_soc=71.0,
                soc_min=10.0,
                soc_max=100.0,
                profile_charge_limit_w=2200.0,
                current_effective_charge_cap_w=2200.0,
            )

        self.assertEqual(plan.forecast_adjustment_kwh, 0.0)
        self.assertEqual(plan.required_charge_energy_kwh, 0.0)
        self.assertEqual(plan.mode, "ready")
        self.assertEqual(plan.requested_charge_power_w, 0.0)

    def test_joe_trace_does_not_build_a_new_micro_charge_window(self) -> None:
        now = datetime(2026, 9, 1, 1, 0, tzinfo=timezone.utc)
        points = tuple(
            MarketPricePoint(
                start=now + timedelta(minutes=15 * index),
                end=now + timedelta(minutes=15 * (index + 1)),
                price=0.33,
            )
            for index in range(24)
        )
        market = MarketPrice(
            direction=MarketPriceDirection.IMPORT,
            current_price=0.33,
            currency="EUR",
            unit="EUR/kWh",
            timestamp=now,
            source="test.joe_trace",
            validity=MarketPriceValidity.VALID,
            is_dynamic=True,
            is_fallback=False,
            forecast=MarketPriceForecast(points=points, timestamp=now),
        )
        model = LearnedSlotModel(
            slot_kwh=[0.01] * 96,
            slot_sample_count=[13] * 96,
            data_coverage=1.0,
            history_days=13,
            usable_days=13,
            night_window_days=13,
            morning_window_days=13,
            evening_window_days=13,
        )
        readiness = LearningReadiness(
            status="ready",
            history_days=13,
            usable_days=13,
            night_window_days=13,
            morning_window_days=13,
            evening_window_days=13,
            data_coverage=1.0,
        )

        with (
            patch(
                "custom_components.battery_smartflow_ai.learned_planning.expected_consumption_until",
                return_value=1.0,
            ),
            patch(
                "custom_components.battery_smartflow_ai.learned_planning.reserve_margin_kwh",
                return_value=0.3,
            ),
            patch(
                "custom_components.battery_smartflow_ai.learned_planning.forecast_adjustment_kwh",
                return_value=0.15,
            ),
            patch(
                "custom_components.battery_smartflow_ai.learned_planning.available_battery_energy_kwh",
                return_value=1.424,
            ),
            patch(
                "custom_components.battery_smartflow_ai.learned_planning.max_chargeable_energy_kwh",
                return_value=4.0,
            ),
        ):
            plan = build_learned_charge_plan(
                model=model,
                readiness=readiness,
                now=now,
                market_price=market,
                forecast=None,
                total_battery_capacity_kwh=5.32,
                current_soc=37.0,
                soc_min=10.0,
                soc_max=100.0,
                profile_charge_limit_w=2000.0,
                current_effective_charge_cap_w=2000.0,
                learned_typical_charge_power_w=2000.0,
            )

        self.assertAlmostEqual(plan.raw_required_charge_energy_kwh, -0.124)
        self.assertEqual(plan.forecast_adjustment_kwh, 0.0)
        self.assertEqual(plan.required_charge_energy_kwh, 0.0)
        self.assertEqual(plan.mode, "ready")
        self.assertEqual(plan.requested_charge_power_w, 0.0)
        self.assertEqual(plan.effective_window_slots, 0)

    def test_control_context_uses_short_non_seasonal_labels(self) -> None:
        root = Path(__file__).resolve().parents[1]
        expected = {
            "de": ("Regelungskontext", "PV", "Preis", "Manuell"),
            "en": ("Control context", "PV", "Price", "Manual"),
            "fr": ("Contexte de régulation", "PV", "Prix", "Manuel"),
            "nl": ("Regelcontext", "PV", "Prijs", "Handmatig"),
        }

        for language, labels in expected.items():
            payload = json.loads(
                (root / "custom_components" / "battery_smartflow_ai" / "translations" / f"{language}.json").read_text(encoding="utf-8")
            )
            context = payload["entity"]["sensor"]["season_mode"]
            self.assertEqual(context["name"], labels[0])
            self.assertEqual(context["state"]["summer"], labels[1])
            self.assertEqual(context["state"]["winter"], labels[2])
            self.assertEqual(context["state"]["manual"], labels[3])


if __name__ == "__main__":
    unittest.main()
