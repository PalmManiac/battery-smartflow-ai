"""Regressions for stopping strategic charging at its committed SoC target."""

from __future__ import annotations

import unittest
from pathlib import Path

from custom_components.battery_smartflow_ai.charge_commit_policy import (
    automatic_peak_reserve_abort_reason,
    completed_charge_stop_decision,
    learned_charge_price_conflict,
    strategic_reserve_price_conflict,
)
from custom_components.battery_smartflow_ai.decision_engine import DecisionResult
from custom_components.battery_smartflow_ai.strategy_state import ChargeCommitState


class LearnedChargePriceConflictTests(unittest.TestCase):
    def test_expensive_day_relative_valley_can_charge(self) -> None:
        self.assertFalse(
            learned_charge_price_conflict(
                reason="learned_charge_window_active",
                price_now=0.4608,
                effective_discharge_threshold=0.42,
                very_expensive_threshold=0.45,
                tolerance=0.001,
                acceptable_charge_price_per_kwh=0.48,
            )
        )

    def test_price_above_planned_window_stays_blocked(self) -> None:
        self.assertTrue(
            learned_charge_price_conflict(
                reason="learned_charge_window_active",
                price_now=0.51,
                effective_discharge_threshold=0.42,
                very_expensive_threshold=0.45,
                tolerance=0.001,
                acceptable_charge_price_per_kwh=0.48,
            )
        )

    def test_missing_plan_price_keeps_existing_guard(self) -> None:
        self.assertTrue(
            learned_charge_price_conflict(
                reason="learned_charge_window_active",
                price_now=0.4608,
                effective_discharge_threshold=0.42,
                very_expensive_threshold=0.45,
                tolerance=0.001,
            )
        )


class CompletedChargeStopDecisionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.charge = DecisionResult(
            action="charge",
            ac_mode="input",
            charge_w=800.0,
            discharge_w=0.0,
            reason="charge_commit_active",
            target_soc=71.0,
            current_peak_threshold=0.30,
            current_valley_threshold=0.15,
            economic_discharge_threshold=0.40,
            effective_discharge_threshold=0.42,
        )

    def test_completed_target_replaces_stale_charge_with_idle(self) -> None:
        result = completed_charge_stop_decision(
            decision=self.charge,
            abort_reason="target_soc_reached",
            target_soc=71.0,
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.action, "idle")
        self.assertEqual(result.ac_mode, "output")
        self.assertEqual(result.charge_w, 0.0)
        self.assertEqual(result.discharge_w, 0.0)
        self.assertEqual(result.reason, "charge_commit_target_reached")
        self.assertEqual(result.target_soc, 71.0)
        self.assertEqual(result.current_peak_threshold, 0.30)
        self.assertEqual(result.current_valley_threshold, 0.15)

    def test_coordinator_uses_stop_decision_when_clearing_completed_commit(self) -> None:
        coordinator = (
            Path(__file__).resolve().parents[1]
            / "custom_components"
            / "battery_smartflow_ai"
            / "coordinator.py"
        ).read_text(encoding="utf-8")
        completed_abort = coordinator.index(
            'if abort_reason != "none":'
        )
        clear_commit = coordinator.index(
            "self._clear_charge_commit(", completed_abort
        )
        stop_decision = coordinator.index(
            "completed_charge_stop_decision(", clear_commit
        )
        stale_return = coordinator.index("return decision", stop_decision)

        self.assertLess(clear_commit, stop_decision)
        self.assertLess(stop_decision, stale_return)

    def test_max_soc_completion_also_stops_charge(self) -> None:
        result = completed_charge_stop_decision(
            decision=self.charge,
            abort_reason="max_soc_reached",
            target_soc=100.0,
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.action, "idle")
        self.assertEqual(result.target_soc, 71.0)

    def test_other_abort_reasons_preserve_current_strategy_decision(self) -> None:
        result = completed_charge_stop_decision(
            decision=self.charge,
            abort_reason="price_condition_lost",
            target_soc=71.0,
        )

        self.assertIsNone(result)

    def test_target_completion_does_not_override_discharge(self) -> None:
        discharge = DecisionResult(
            action="discharge",
            ac_mode="output",
            charge_w=0.0,
            discharge_w=500.0,
            reason="adaptive_peak_discharge",
        )
        result = completed_charge_stop_decision(
            decision=discharge,
            abort_reason="target_soc_reached",
            target_soc=71.0,
        )

        self.assertIsNone(result)


class AutomaticPeakReserveAbortTests(unittest.TestCase):
    def setUp(self) -> None:
        self.reserve_commit = ChargeCommitState(
            active=True,
            commit_type="reserve",
            source_reason="summer_peak_reserve_charge",
            target_soc=100.0,
        )

    def test_disallowed_automatic_peak_reserve_aborts_active_binding(self) -> None:
        self.assertEqual(
            automatic_peak_reserve_abort_reason(
                commit=self.reserve_commit,
                automatic_peak_reserve_allowed=False,
            ),
            "automatic_peak_reserve_no_longer_allowed",
        )

    def test_allowed_peak_reserve_keeps_binding(self) -> None:
        self.assertIsNone(
            automatic_peak_reserve_abort_reason(
                commit=self.reserve_commit,
                automatic_peak_reserve_allowed=True,
            )
        )

    def test_learned_binding_is_not_affected(self) -> None:
        learned_commit = ChargeCommitState(
            active=True,
            commit_type="learned",
            source_reason="learned_charge_window_active",
        )
        self.assertIsNone(
            automatic_peak_reserve_abort_reason(
                commit=learned_commit,
                automatic_peak_reserve_allowed=False,
            )
        )

    def test_other_reserve_reason_is_not_affected(self) -> None:
        other_reserve_commit = ChargeCommitState(
            active=True,
            commit_type="reserve",
            source_reason="other_reserve_charge",
        )
        self.assertIsNone(
            automatic_peak_reserve_abort_reason(
                commit=other_reserve_commit,
                automatic_peak_reserve_allowed=False,
            )
        )

    def test_coordinator_uses_peak_reserve_abort_policy(self) -> None:
        coordinator = (
            Path(__file__).resolve().parents[1]
            / "custom_components"
            / "battery_smartflow_ai"
            / "coordinator.py"
        ).read_text(encoding="utf-8")
        abort_start = coordinator.index(
            "def _charge_commit_abort_reason("
        )
        abort_end = coordinator.index(
            "def _committed_charge_decision(", abort_start
        )
        abort_method = coordinator[abort_start:abort_end]

        self.assertIn("automatic_peak_reserve_abort_reason(", abort_method)
        self.assertIn("automatic_peak_reserve_allowed", abort_method)

    def test_target_completion_precedes_hysteresis_abort(self) -> None:
        coordinator = (
            Path(__file__).resolve().parents[1]
            / "custom_components"
            / "battery_smartflow_ai"
            / "coordinator.py"
        ).read_text(encoding="utf-8")
        abort_start = coordinator.index(
            "def _charge_commit_abort_reason("
        )
        abort_end = coordinator.index(
            "def _committed_charge_decision(", abort_start
        )
        abort_method = coordinator[abort_start:abort_end]

        target_check = abort_method.index(
            "if float(soc) >= effective_target_soc - 0.2:"
        )
        reserve_check = abort_method.index(
            "peak_reserve_abort_reason = automatic_peak_reserve_abort_reason("
        )
        self.assertLess(target_check, reserve_check)


class StrategicReservePriceConflictTests(unittest.TestCase):
    def test_configured_force_discharge_price_blocks_reserve(self) -> None:
        self.assertTrue(
            strategic_reserve_price_conflict(
                reason="summer_peak_reserve_charge",
                price_now=0.3545,
                effective_discharge_threshold=0.369,
                very_expensive_threshold=0.25,
                tolerance=0.001,
            )
        )

    def test_effective_discharge_price_still_blocks_reserve(self) -> None:
        self.assertTrue(
            strategic_reserve_price_conflict(
                reason="summer_peak_reserve_charge",
                price_now=0.370,
                effective_discharge_threshold=0.369,
                very_expensive_threshold=0.40,
                tolerance=0.001,
            )
        )

    def test_other_charge_sources_are_not_affected(self) -> None:
        self.assertFalse(
            strategic_reserve_price_conflict(
                reason="learned_charge_window_active",
                price_now=0.50,
                effective_discharge_threshold=0.3,
                very_expensive_threshold=0.25,
                tolerance=0.001,
            )
        )


if __name__ == "__main__":
    unittest.main()
