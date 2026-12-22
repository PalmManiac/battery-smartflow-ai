"""Phase-aware group planning and backward-compatible configuration."""

import unittest

from custom_components.battery_smartflow_ai.battery_groups import (
    reconcile_group_config,
    save_group,
)
from custom_components.battery_smartflow_ai.energy_scopes import (
    normalize_energy_scope_config,
)
from custom_components.battery_smartflow_ai.phase_group_control import phase_group_targets
from custom_components.battery_smartflow_ai.shadow_allocator import (
    ShadowDevice,
    allocate_staged_efficiency,
)


class PhaseGroupTests(unittest.TestCase):
    def test_existing_groups_keep_aggregate_and_phase_settings_round_trip(self):
        config = {"version": 1, "groups": {"g": {"name": "Group", "members": ["a"]}}}
        self.assertEqual(reconcile_group_config(config)["groups"]["g"]["control_mode"], "aggregate")
        saved = save_group(
            config, group_id="g", name="Group", members=["a"],
            control_mode="phase_aware", phase_source="ha",
            phase_entities={"l1": "sensor.l1", "l2": "sensor.l2"},
        )
        group = reconcile_group_config(saved)["groups"]["g"]
        self.assertEqual(group["control_mode"], "phase_aware")
        self.assertEqual(group["phase_entities"]["l2"], "sensor.l2")

    def test_phase_targets_restore_existing_output_without_cross_phase_netting(self):
        targets = phase_group_targets(
            {"l1": 500, "l2": -400, "l3": 900},
            {"a": (0, 300), "b": (0, 200), "c": (0, 0)},
            {"a": {"l1"}, "b": {"l1"}, "c": {"l2"}}, "discharge",
        )
        self.assertEqual(targets, {"l1": 1000, "l2": 0})

    def test_charging_removes_current_input_and_does_not_use_uncovered_phase(self):
        self.assertEqual(phase_group_targets(
            {"l1": -200, "l2": -900}, {"a": (300, 0)},
            {"a": {"l1"}}, "charge",
        ), {"l1": 500})

    def test_missing_invalid_or_ambiguous_measurements_pause(self):
        for grid, samples, phases in (
            ({}, {"a": (0, 0)}, {"a": {"l1"}}),
            ({"l1": float("nan")}, {"a": (0, 0)}, {"a": {"l1"}}),
            ({"l1": 100}, {}, {"a": {"l1"}}),
            ({"l1": 100}, {"a": (0, 0)}, {"a": {"l1", "l2"}}),
            ({"l1": 100}, {"a": (0, 0)}, {"a": set()}),
        ):
            self.assertIsNone(phase_group_targets(grid, samples, phases, "discharge"))

    def test_shared_circuit_and_phase_budgets_are_both_respected(self):
        devices = [
            ShadowDevice(d, d, True, True, True, False, False, 70, 10, 100, 5,
                         2000, 2000, ("c",))
            for d in ("a", "b", "c")
        ]
        topology = {"circuits": {"c": {"max_power_w": 1200}}}
        allocation = allocate_staged_efficiency(
            -1600, devices, topology, phase_targets_w={"l1": 600, "l2": 1000},
            device_phases={"a": "l1", "b": "l1", "c": "l2"},
        )
        powers = {d["device_id"]: d["proposed_power_w"] for d in allocation.devices}
        self.assertLessEqual(powers["a"] + powers["b"], 600)
        self.assertLessEqual(sum(powers.values()), 1200)
        self.assertEqual(allocation.status, "partial")

    def test_direct_shelly_scope_round_trips_without_ha_sensors(self):
        config = {"version": 1, "scopes": {"s": {
            "name": "Grid", "group_ids": ["g"], "grid_mode": "signed",
            "grid_direct_shelly": True,
        }}}
        self.assertTrue(normalize_energy_scope_config(config)["scopes"]["s"]["grid_direct_shelly"])
