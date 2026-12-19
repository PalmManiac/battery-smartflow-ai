"""Regression tests for the read-only mains connection warning."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.core.models import (
    DeviceCommand,
    MeasuredValue,
)
from custom_components.battery_smartflow_ai.grid_connection_diagnostic import (
    GridConnectionDiagnostic,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def sample(seconds=0, grid=0, flow=0):
    at = NOW + timedelta(seconds=seconds)
    def value(number):
        return MeasuredValue.available(number, observed_at=at)

    return SimpleNamespace(
        diagnostics={"gridState": value(grid)} if grid is not None else {},
        ac_input_power_w=value(flow),
        ac_output_power_w=value(flow),
    )


def request(direction="output", watts=800):
    return DeviceCommand(
        direction,
        input_limit_w=watts if direction == "input" else 0,
        output_limit_w=watts if direction == "output" else 0,
    )


def observe(diagnostic, seconds, *, grid=0, flow=0, direction="output", watts=800):
    diagnostic.observe(
        sample(seconds, grid, flow), request(direction, watts),
        now=NOW + timedelta(seconds=seconds),
    )


def test_confirm_requires_distinct_fresh_samples_in_both_directions():
    for direction in ("input", "output"):
        diagnostic = GridConnectionDiagnostic()
        observe(diagnostic, 0, direction=direction)
        diagnostic.observe(sample(0), request(direction), now=NOW + timedelta(seconds=20))
        assert not diagnostic.active
        observe(diagnostic, 20, direction=direction)
        observe(diagnostic, 30, direction=direction)
        assert diagnostic.is_active(sample(30), now=NOW + timedelta(seconds=30))


def test_connected_unknown_or_flowing_never_confirm():
    for grid, flow in ((1, 0), (None, 0), (0, 100)):
        diagnostic = GridConnectionDiagnostic()
        for seconds in (0, 15, 30, 45):
            observe(diagnostic, seconds, grid=grid, flow=flow)
        assert not diagnostic.active


def test_stale_samples_gaps_and_idle_do_not_confirm():
    diagnostic = GridConnectionDiagnostic()
    observe(diagnostic, 0)
    diagnostic.observe(sample(0), request(), now=NOW + timedelta(seconds=31))
    assert not diagnostic.active
    observe(diagnostic, 40)
    observe(diagnostic, 80)
    assert not diagnostic.active
    observe(diagnostic, 100, watts=0)
    observe(diagnostic, 120)
    assert not diagnostic.active


def test_warning_clears_on_reconnection_flow_or_expiration():
    diagnostic = GridConnectionDiagnostic()
    for seconds in (0, 15, 30):
        observe(diagnostic, seconds)
    assert diagnostic.active
    assert not diagnostic.is_active(sample(31, grid=1), now=NOW + timedelta(seconds=31))
    assert not diagnostic.is_active(sample(31, flow=100), now=NOW + timedelta(seconds=31))
    assert not diagnostic.is_active(sample(331), now=NOW + timedelta(seconds=331))
    observe(diagnostic, 31, grid=1)
    assert not diagnostic.active


def test_direction_change_restarts_confirmation():
    diagnostic = GridConnectionDiagnostic()
    observe(diagnostic, 0, direction="input")
    observe(diagnostic, 20, direction="input")
    observe(diagnostic, 30, direction="output")
    assert not diagnostic.active
    observe(diagnostic, 45, direction="output")
    observe(diagnostic, 60, direction="output")
    assert diagnostic.active
