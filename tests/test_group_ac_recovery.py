"""Regression tests for per-device AC flow recovery in groups."""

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
    assert check(second, command(), state(flow=781), 0) is None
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
    assert check(recovery, command(), state(flow=100), 20) is None
    assert check(recovery, command(), device, 31) is False
    device.setpoints = ReportedDeviceSetpoints(
        value(500), value(0), value(1000), value(800), value(15), value(90),
    )
    assert check(recovery, command(), device, 62) is None
