"""Diagnostics for an automatic idle decision, including learned charge waits."""

from datetime import timedelta
from types import SimpleNamespace

from test_dev9_scenarios import NOW, PricePoint, context

from custom_components.battery_smartflow_ai.decision_engine import DecisionEngine


def test_wait_exposes_price_gates_without_changing_decision() -> None:
    engine = DecisionEngine()
    ctx = context(
        price_now=0.302022,
        avg_charge_price=0.287792,
        profit_margin_pct=10.0,
        very_expensive_threshold=0.34,
        learned_planning_enabled=True,
        learned_charge_plan=SimpleNamespace(
            status="ready",
            mode="wait",
            decision_reason="learned_charge_window_wait",
            required_charge_energy_kwh=0.576,
        ),
    )
    result = engine.evaluate(ctx)
    assert result.action == "idle"
    assert result.reason == "learned_charge_window_wait"
    diagnostics = engine.last_discharge_diagnostics
    assert diagnostics["status"] == "evaluated"
    assert diagnostics["current_price"] == 0.302022
    assert diagnostics["checks"]["price_available"]
    assert diagnostics["checks"]["soc_above_minimum"]
    assert not diagnostics["checks"]["very_expensive_reached"]
    assert diagnostics["checks"]["relative_price_reached"] == (
        engine._relative_discharge_price_reached(ctx)
    )
    assert diagnostics["checks"]["effective_price_reached"] == (
        engine._is_effective_discharge_price_reached(ctx)
    )


def test_manual_and_invalid_context_do_not_report_automatic_gates() -> None:
    engine = DecisionEngine()
    assert engine._automatic_discharge_checks(context(ai_mode="manual")) == {
        "status": "not_automatic"
    }
    engine.evaluate(context(soc_limits_valid=False))
    assert engine.last_discharge_diagnostics == {"status": "invalid_context"}


def test_additional_battery_stopping_does_not_itself_force_automatic_discharge() -> None:
    points = [
        PricePoint(NOW, NOW + timedelta(minutes=15), 0.302022),
        PricePoint(NOW + timedelta(minutes=15), NOW + timedelta(minutes=30), 0.45),
    ]
    ctx = context(
        price_now=0.302022,
        price_points=points,
        grid_import_w=4800,
        house_load_w=4800,
        additional_battery_discharge_w=0,
        learned_planning_enabled=True,
        learned_charge_plan=SimpleNamespace(
            status="ready",
            mode="wait",
            decision_reason="learned_charge_window_wait",
            required_charge_energy_kwh=0.576,
        ),
    )
    engine = DecisionEngine()
    result = engine.evaluate(ctx)
    assert result.action == "idle"
    assert not engine.last_discharge_diagnostics["checks"]["relative_price_reached"]
