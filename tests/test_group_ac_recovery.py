"""Regression tests for per-device AC flow recovery in groups."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.core.models import (
    DeviceCommand,
    MeasuredValue,
    ReportedDeviceSetpoints,
)
from custom_components.battery_smartflow_ai.group_ac_recovery import (
    GroupAcRecoveryState,
    group_ac_recovery_diagnostics,
    group_ac_recovery_needed,
    record_group_ac_retry,
)

NOW = datetime.now(UTC)


def value(item, at=NOW):
    return MeasuredValue.available(item, observed_at=at)


def state(direction="input", flow=0):
    return SimpleNamespace(
        mode=value("charge" if direction == "input" else "discharge"),
        soc_pct=value(64),
        protection_active=value(False),
        # Native PV can charge the battery without any AC input.
        charge_power_w=value(33),
        ac_input_power_w=value(flow if direction == "input" else 0),
        ac_output_power_w=value(flow if direction == "output" else 0),
        setpoints=ReportedDeviceSetpoints(
            value(1000 if direction == "input" else 0),
            value(800 if direction == "output" else 0),
            value(1000), value(800), value(15), value(90),
        ),
    )


def command(direction="input", group=True):
    return DeviceCommand(
        direction, input_limit_w=1000 if direction == "input" else 0,
        output_limit_w=800 if direction == "output" else 0,
        metadata={"group_allocation": group},
    )


def check(recovery, cmd, device, elapsed):
    return group_ac_recovery_needed(
        recovery, cmd, device, now=NOW, monotonic_now=elapsed,
    )


def test_pv_charge_does_not_hide_missing_ac_and_retries_are_bounded():
    recovery = GroupAcRecoveryState()
    cmd, device = command(), state()
    assert check(recovery, cmd, device, 0) is False
    assert check(recovery, cmd, device, 29) is False
    assert check(recovery, cmd, device, 30) is True
    record_group_ac_retry(recovery, 30)
    assert check(recovery, cmd, device, 89) is False
    assert check(recovery, cmd, device, 90) is True
    record_group_ac_retry(recovery, 90)
    record_group_ac_retry(recovery, 150)
    assert check(recovery, cmd, device, 300) is False


def test_other_device_flow_cannot_confirm_this_device():
    first, second = GroupAcRecoveryState(), GroupAcRecoveryState()
    assert check(first, command(), state(flow=0), 0) is False
    assert check(second, command(), state(flow=1000), 0) is None
    assert check(first, command(), state(flow=0), 31) is True


def test_output_and_safe_exclusions():
    recovery = GroupAcRecoveryState()
    cmd, device = command("output"), state("output")
    assert check(recovery, cmd, device, 0) is False
    assert check(recovery, cmd, device, 31) is True
    device.protection_active = value(True)
    assert check(recovery, cmd, device, 32) is None
    device.protection_active = value(False)
    device.soc_pct = value(15)
    assert check(recovery, cmd, device, 33) is None
    device.soc_pct = value(64)
    device.ac_output_power_w = value(0, NOW - timedelta(seconds=31))
    assert check(recovery, cmd, device, 34) is None
    assert check(recovery, command("output", group=False), device, 35) is None


def test_reported_limit_must_match_and_flow_resets_confirmation():
    recovery = GroupAcRecoveryState()
    device = state()
    assert check(recovery, command(), device, 0) is False
    assert check(recovery, command(), state(flow=1000), 20) is None
    assert check(recovery, command(), device, 31) is False
    device.setpoints = ReportedDeviceSetpoints(
        value(500), value(0), value(1000), value(800), value(15), value(90),
    )
    assert check(recovery, command(), device, 62) is None


def test_stable_recovery_replenishes_budget_for_later_fault():
    recovery = GroupAcRecoveryState()
    cmd, device = command("output"), state("output")
    assert check(recovery, cmd, device, 0) is False
    for when in (30, 90, 150):
        assert check(recovery, cmd, device, when) is True
        record_group_ac_retry(recovery, when)
    assert check(recovery, cmd, device, 151) is False
    assert recovery.reason == "retry_budget_exhausted"

    device.ac_output_power_w = value(800)
    for when in (160, 190, 220):
        assert check(recovery, cmd, device, when) is None
    assert recovery.reason == "flow_confirmed"
    assert recovery.retries == 0
    device.ac_output_power_w = value(0)
    assert check(recovery, cmd, device, 221) is False
    assert check(recovery, cmd, device, 251) is True


def test_partial_or_interrupted_flow_does_not_replenish_budget():
    recovery = GroupAcRecoveryState()
    cmd, device = command("output"), state("output")
    check(recovery, cmd, device, 0)
    record_group_ac_retry(recovery, 30)
    device.ac_output_power_w = value(58)
    assert check(recovery, cmd, device, 40) is False
    assert recovery.reason == "retry_cooldown"
    assert check(recovery, cmd, device, 100) is True
    assert recovery.retries == 1
    device.ac_output_power_w = value(800)
    check(recovery, cmd, device, 110)
    check(recovery, cmd, device, 180)  # No observations during the gap.
    assert recovery.retries == 1
    device.protection_active = value(True)
    check(recovery, cmd, device, 190)
    assert recovery.reason == "safety_or_telemetry_blocked"
    assert recovery.retries == 1
    assert group_ac_recovery_diagnostics(recovery, 200)["last_retry_age_seconds"] == 170


def test_stable_tracking_can_replenish_budget_while_target_changes():
    recovery = GroupAcRecoveryState(retries=3)
    cmd, device = command("output"), state("output", flow=800)
    check(recovery, cmd, device, 0)
    for when, target in ((30, 700), (60, 650)):
        cmd = replace(cmd, output_limit_w=target)
        device.setpoints = replace(device.setpoints, output_limit_w=value(target))
        device.ac_output_power_w = value(target)
        check(recovery, cmd, device, when)
    assert recovery.retries == 0
    assert recovery.reason == "flow_confirmed"
