"""Offline group delivery regressions based on the SF800 Pro/Plus report."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.group_delivery import (
    GroupDeliveryMonitor,
    confirmed_ac_stop,
)
from custom_components.battery_smartflow_ai.shadow_allocator import (
    ShadowDevice,
    allocate_staged_efficiency,
)

START = datetime(2026, 12, 18, 10, tzinfo=UTC)


def value(number, seconds=0, valid=True):
    return NS(value=number, valid=valid, observed_at=START + timedelta(seconds=seconds))


def state(seconds=0, flow=0, pv=63, limit=600, protected=False):
    return NS(
        mode=value("discharge", seconds), soc_pct=value(77, seconds),
        protection_active=value(protected, seconds),
        ac_input_power_w=value(0, seconds), ac_output_power_w=value(flow, seconds),
        charge_power_w=value(pv, seconds), discharge_power_w=value(flow, seconds),
        setpoints=NS(input_limit_w=value(0, seconds), output_limit_w=value(limit, seconds),
                     min_soc_pct=value(15, seconds), max_soc_pct=value(100, seconds)),
    )


def evaluate(monitor, seconds, device_state, previous=None):
    return monitor.evaluate(
        "group", ("pro", "plus"), "discharge",
        previous if previous is not None else {"pro": {"direction": "discharge", "power_w": -600}},
        {"pro": device_state, "plus": state(seconds, flow=195, limit=196)},
        now=START + timedelta(seconds=seconds), monotonic_now=seconds,
    )


def test_missing_ac_delivery_is_quarantined_then_probed_and_restored():
    monitor = GroupDeliveryMonitor()
    for seconds in range(0, 210, 10):
        assert evaluate(monitor, seconds, state(seconds)) == {}
    assert evaluate(monitor, 210, state(210)) == {"pro": 0}

    devices = [ShadowDevice(name, name, True, True, True, False, False,
                            soc, 15, 100, capacity, 1000, maximum)
               for name, soc, capacity, maximum in (("pro", 77, 5.76, 0), ("plus", 59, 3.84, 800))]
    allocation = allocate_staged_efficiency(-756.7, devices, preferred_lead_device_id="pro")
    assert allocation.proposed_power_w == 756.7
    assert next(item for item in allocation.devices if item["device_id"] == "plus")["proposed_power_w"] == 756.7
    previous = {"pro": {"direction": "discharge", "power_w": 0}}
    assert evaluate(monitor, 509, state(509, limit=0), previous) == {"pro": 0}
    assert evaluate(monitor, 510, state(510, limit=0), previous) == {"pro": 100}
    previous = {"pro": {"direction": "discharge", "power_w": -100}}
    for seconds in (520, 530, 540):
        assert evaluate(monitor, seconds, state(seconds, flow=100, limit=100), previous) == {"pro": 100}
    assert evaluate(monitor, 550, state(550, flow=100, limit=100), previous) == {}


def test_stale_protected_or_pv_only_readings_do_not_confirm_delivery():
    monitor = GroupDeliveryMonitor()
    evaluate(monitor, 0, state())
    for seconds in range(10, 250, 10):
        assert evaluate(monitor, seconds, state(0)) == {}
    assert evaluate(monitor, 260, state(260, protected=True)) == {}
    for seconds in range(270, 460, 10):
        assert evaluate(monitor, seconds, state(seconds)) == {}


def test_failed_probe_returns_to_quarantine():
    monitor = GroupDeliveryMonitor()
    for seconds in range(0, 211, 10):
        caps = evaluate(monitor, seconds, state(seconds))
    assert caps == {"pro": 0}
    previous = {"pro": {"direction": "discharge", "power_w": -100}}
    for seconds in range(510, 610, 10):
        caps = evaluate(monitor, seconds, state(seconds, limit=100), previous)
    assert caps == {"pro": 0}


def test_missing_ac_charge_is_not_mistaken_for_pv_charging():
    monitor = GroupDeliveryMonitor()
    previous = {"pro": {"direction": "charge", "power_w": 600}}
    for seconds in range(0, 211, 10):
        device = state(seconds, pv=63, limit=0)
        device.mode = value("charge", seconds)
        device.setpoints.input_limit_w = value(600, seconds)
        caps = monitor.evaluate(
            "group", ("pro",), "charge", previous, {"pro": device},
            now=START + timedelta(seconds=seconds), monotonic_now=seconds,
        )
    assert caps == {"pro": 0}


def test_delivered_ac_charge_does_not_trigger_a_limit():
    monitor = GroupDeliveryMonitor()
    previous = {"pro": {"direction": "charge", "power_w": 600}}
    for seconds in range(0, 251, 10):
        device = state(seconds, limit=0)
        device.mode = value("charge", seconds)
        device.setpoints.input_limit_w = value(600, seconds)
        device.ac_input_power_w = value(600, seconds)
        assert monitor.evaluate(
            "group", ("pro",), "charge", previous, {"pro": device},
            now=START + timedelta(seconds=seconds), monotonic_now=seconds,
        ) == {}


def test_sustained_partial_charge_is_limited_without_stopping_the_group():
    monitor = GroupDeliveryMonitor()
    previous = {"pro": {"direction": "charge", "power_w": 2400}}
    for seconds in range(0, 211, 10):
        device = state(seconds)
        device.mode = value("charge", seconds)
        device.setpoints.input_limit_w = value(2400, seconds)
        device.ac_input_power_w = value(1800, seconds)
        caps = monitor.evaluate(
            "group", ("pro",), "charge", previous, {"pro": device},
            now=START + timedelta(seconds=seconds), monotonic_now=seconds,
        )
    assert caps == {"pro": 1980}
    previous = {"pro": {"direction": "charge", "power_w": 1980}}
    for seconds in range(220, 510, 10):
        device = state(seconds)
        device.mode = value("charge", seconds)
        device.setpoints.input_limit_w = value(1980, seconds)
        device.ac_input_power_w = value(1800, seconds)
        assert monitor.evaluate(
            "group", ("pro",), "charge", previous, {"pro": device},
            now=START + timedelta(seconds=seconds), monotonic_now=seconds,
        ) == {"pro": 1980}
    device = state(510)
    device.mode = value("charge", 510)
    device.setpoints.input_limit_w = value(1980, 510)
    device.ac_input_power_w = value(1800, 510)
    assert monitor.evaluate(
        "group", ("pro",), "charge", previous, {"pro": device},
        now=START + timedelta(seconds=510), monotonic_now=510,
    ) == {"pro": 2178}


def test_stop_requires_new_physical_ac_and_setpoint_evidence():
    requested = START + timedelta(seconds=5)
    now = START + timedelta(seconds=10)
    assert confirmed_ac_stop(state(10, limit=0), now=now, requested_at=requested)
    assert not confirmed_ac_stop(state(0, limit=0), now=now, requested_at=requested)
    assert not confirmed_ac_stop(state(10, limit=600), now=now, requested_at=requested)
    assert not confirmed_ac_stop(state(10, limit=0, flow=100), now=now, requested_at=requested)
    assert not confirmed_ac_stop(None, now=now, requested_at=requested)


def test_productive_group_allocation_uses_delivery_limit():
    from test_dev1_5_cell_voltage_and_house_load import ZendureSmartFlowCoordinator

    from custom_components.battery_smartflow_ai.core.models import DeviceCommand

    coordinator = ZendureSmartFlowCoordinator.__new__(ZendureSmartFlowCoordinator)
    coordinator.entry = NS(options={
        "battery_groups": {"version": 1, "groups": {
            "home": {"name": "Home", "members": ["pro", "plus"], "control_enabled": True},
        }},
        "electrical_topology": {"version": 1, "circuits": {
            "a": {"name": "A", "max_power_w": 2990},
            "b": {"name": "B", "max_power_w": 3680},
        }, "connections": [
            {"id": device, "device_id": device, "output_id": "ac", "kind": "grid", "circuit_id": circuit}
            for device, circuit in (("pro", "a"), ("plus", "b"))
        ]},
    })
    elapsed = [0]
    coordinator._clock = NS(utc_now=lambda: START + timedelta(seconds=elapsed[0]),
                            monotonic=lambda: elapsed[0])
    coordinator._persist = {"group_control_lead_state": {
        "group_id": "home", "device_id": "pro", "selected_at": START.isoformat(),
        "last_active_at": START.isoformat(),
    }, "group_control_last_targets": {
        "pro": {"direction": "discharge", "power_w": -600},
        "plus": {"direction": "discharge", "power_w": -156.7},
    }}
    coordinator.runtime_mode = {"ai_mode": "manual"}
    coordinator._selected_energy_scope = lambda _: {"group_ids": ["home"], "grid_mode": "signed"}
    coordinator._get_setting = lambda _, default: default
    coordinator._get_grid = lambda: (0, 0)
    snapshots = [{"device_id": name, "name": name, "available": True, "configured": True,
                  "supported": True, "hems_blocked": False, "protected": False,
                  "soc_pct": soc, "reserve_soc_pct": 15, "maximum_soc_pct": 100,
                  "capacity_kwh": cap, "max_charge_w": 1000, "max_discharge_w": 800}
                 for name, soc, cap in (("pro", 77, 5.76), ("plus", 59, 3.84))]
    runtime = NS(selected_device_id="pro", shadow_allocation_snapshots=lambda **_: snapshots,
                 fresh_device_state_map=lambda: {
                     "pro": state(elapsed[0]), "plus": state(elapsed[0], flow=156.7, limit=156.7),
                 })
    command = DeviceCommand("output", output_limit_w=756.7)
    for seconds in range(0, 211, 10):
        elapsed[0] = seconds
        status, targets = coordinator._productive_group_targets(command, runtime)
        assert status == "group_control_active"
    assert targets["pro"].output_limit_w == 0
    assert targets["plus"].output_limit_w == 756.7
    assert coordinator._group_delivery_caps == {"pro": 0}


def test_group_handover_waits_for_physical_stop_before_increasing_other_member():
    import asyncio

    from test_dev1_5_cell_voltage_and_house_load import ZendureSmartFlowCoordinator

    from custom_components.battery_smartflow_ai.core.models import (
        CommandExecutionResult,
        CommandExecutionStatus,
        DeviceCommand,
    )

    coordinator = ZendureSmartFlowCoordinator.__new__(ZendureSmartFlowCoordinator)
    elapsed = [0]
    coordinator._clock = NS(utc_now=lambda: START + timedelta(seconds=elapsed[0]))
    coordinator._persist = {"group_control_lead_state": {"group_id": "home"},
                            "group_control_last_targets": {
                                "pro": {"direction": "discharge", "power_w": -600},
                                "plus": {"direction": "discharge", "power_w": -156.7},
                            }}
    commands = {"pro": DeviceCommand("output", output_limit_w=0),
                "plus": DeviceCommand("output", output_limit_w=756.7)}
    states = {"pro": state(0), "plus": state(0, flow=156.7, limit=156.7)}
    writes = []

    async def write(command, *, device_id):
        writes.append((device_id, command.output_limit_w))
        return CommandExecutionResult(status=CommandExecutionStatus.APPLIED, reason="sent")

    runtime = NS(control_enabled=True, fresh_device_state_map=lambda: states,
                 async_execute_device_command=write)
    coordinator.native_zendure = runtime

    def plan(*args, **kwargs):
        coordinator._group_delivery_caps = {"pro": 0}
        return "group_control_active", commands

    coordinator._productive_group_targets = plan
    command = DeviceCommand("output", output_limit_w=756.7)
    first = asyncio.run(coordinator._execute_device_command(command))
    assert first.reason == "group_control_handover_waiting_for_zero"
    assert writes == [("pro", 0)]
    elapsed[0] = 10
    states["pro"] = state(10, flow=0, limit=600)
    asyncio.run(coordinator._execute_device_command(command))
    assert all(device == "pro" for device, _ in writes)
    elapsed[0] = 20
    states["pro"] = state(20, flow=0, limit=0)
    asyncio.run(coordinator._execute_device_command(command))
    assert ("plus", 756.7) in writes
