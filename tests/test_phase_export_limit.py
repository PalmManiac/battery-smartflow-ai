"""Tests for the optional per-phase export limit (discharge cap)."""

from __future__ import annotations

import unittest

from support import bootstrap


bootstrap()

from custom_components.battery_smartflow_ai.phase_export_limit import (  # noqa: E402
    PhaseExportFeedbackHold,
    PhaseExportCommandHistory,
    PhaseExportCommandTracker,
    PhaseExportPlausibility,
    PhaseExportReadingGuard,
    PhaseExportUrgentTrigger,
    active_phase_export_limits,
    allowed_phase_export_w,
    build_phase_export_status,
    compute_phase_export_cap_w,
    device_phases,
    evaluate_phase_export_limit,
    normalize_phase_export_limits,
    phase_assignment_status,
    phase_assignment_unknown,
    phase_export_exceeds_limit,
    phase_export_limit_input_error,
    phase_reading_is_stale,
    power_to_watts,
    repeated_phase_export_hold_w,
    resolve_phase_pv_power,
    select_phase_limits_for_device,
    topology_with_phase_export_caps,
)
from custom_components.battery_smartflow_ai.energy_scopes import (  # noqa: E402
    normalize_energy_scope_config,
)
from custom_components.battery_smartflow_ai.shadow_allocator import (  # noqa: E402
    ShadowDevice,
    allocate_staged_efficiency,
)


def cap(phase, last, limit=800.0, buffer=200.0):
    return compute_phase_export_cap_w(
        phase_power_w=phase, last_output_w=last, limit_w=limit, buffer_w=buffer
    )


class PhaseExportCapTests(unittest.TestCase):
    def test_disabled_limit_returns_none(self):
        self.assertIsNone(cap(-2000.0, 2400.0, limit=0.0))
        self.assertIsNone(cap(-2000.0, 2400.0, limit=None))

    def test_allowed_export(self):
        self.assertEqual(allowed_phase_export_w(800.0, 200.0), 600.0)
        self.assertEqual(allowed_phase_export_w(100.0, 300.0), 0.0)

    def test_cap_above_output_while_phase_export_below_allowed(self):
        # Phase exports 200 W at 1500 W output: 400 W headroom.
        self.assertEqual(cap(-200.0, 1500.0), 1900.0)

    def test_cap_reduces_output_by_excess_export(self):
        # Phase exports 900 W at 2000 W output: 300 W too much.
        self.assertEqual(cap(-900.0, 2000.0), 1700.0)

    def test_phase_import_adds_headroom(self):
        self.assertEqual(cap(300.0, 1000.0), 1900.0)

    def test_cap_never_negative(self):
        self.assertEqual(cap(-2000.0, 500.0), 0.0)

    def test_invalid_phase_reading_uses_fixed_fallback_output(self):
        for reading in (None, float("nan"), "unavailable"):
            self.assertEqual(
                compute_phase_export_cap_w(
                    phase_power_w=reading,
                    last_output_w=2000.0,
                    limit_w=800.0,
                    buffer_w=200.0,
                ),
                800.0,
            )
        self.assertEqual(
            compute_phase_export_cap_w(
                phase_power_w=None,
                last_output_w=2000.0,
                limit_w=800.0,
                buffer_w=200.0,
                fallback_output_w=500.0,
            ),
            500.0,
        )

    def test_converges_to_allowed_export(self):
        # Simple plant: phase power = house load on phase - output.
        load_on_phase, output = 400.0, 2400.0
        for _ in range(5):
            phase = load_on_phase - output
            output = min(2400.0, cap(phase, output))
        self.assertAlmostEqual(load_on_phase - output, -600.0)


class FallbackWithPhasePvTest(unittest.TestCase):
    def _cap(self, pv, phase=None):
        return compute_phase_export_cap_w(
            phase_power_w=phase,
            last_output_w=2000.0,
            limit_w=800.0,
            buffer_w=200.0,
            fallback_output_w=800.0,
            phase_pv_power_w=pv,
        )

    def test_other_pv_reduces_fallback_output(self):
        self.assertEqual(self._cap(300.0), 500.0)
        self.assertEqual(self._cap(1200.0), 0.0)

    def test_missing_or_negative_pv_keeps_fallback(self):
        for pv in (None, float("nan"), -50.0):
            self.assertEqual(self._cap(pv), 800.0)

    def test_invalid_pv_sensor_stops_output_in_fallback(self):
        kwargs = dict(last_output_w=2000.0, limit_w=800.0, buffer_w=200.0,
                      phase_pv_power_w=0.0, phase_pv_valid=False)
        self.assertEqual(compute_phase_export_cap_w(phase_power_w=None, **kwargs), 0.0)
        # With a valid phase reading the PV sensors do not matter.
        self.assertEqual(
            compute_phase_export_cap_w(phase_power_w=-100.0, **kwargs), 2500.0
        )

    def test_pv_is_ignored_while_phase_sensor_is_valid(self):
        self.assertEqual(self._cap(300.0, phase=-100.0), 2500.0)


class PhasePvPowerTest(unittest.TestCase):
    def test_valid_sensors_are_summed(self):
        self.assertEqual(resolve_phase_pv_power([300.0, -20.0, "150"]), (450.0, True))
        self.assertEqual(resolve_phase_pv_power([]), (0.0, True))

    def test_invalid_sensor_is_unsafe_by_day(self):
        for bad in (None, "unavailable", float("nan")):
            self.assertEqual(resolve_phase_pv_power([200.0, bad]), (200.0, False))

    def test_invalid_sensor_counts_as_zero_at_night(self):
        self.assertEqual(
            resolve_phase_pv_power([200.0, None], sun_below_horizon=True),
            (200.0, True),
        )


class StaleReadingTest(unittest.TestCase):
    CONFIG = {"phase": "l2", "power_entity": "sensor.l2", "limit_w": 800,
              "buffer_w": 200, "fallback_output_w": 500}

    def test_age_threshold(self):
        self.assertFalse(phase_reading_is_stale(None))
        self.assertFalse(phase_reading_is_stale(5.0))
        self.assertFalse(phase_reading_is_stale(30.1))
        self.assertFalse(phase_reading_is_stale(45.0))
        self.assertTrue(phase_reading_is_stale(45.1))
        self.assertFalse(phase_reading_is_stale(float("nan")))

    def test_fresh_reading_is_used(self):
        cap_w, status = evaluate_phase_export_limit(
            self.CONFIG, phase_power_w=-100.0, last_output_w=1000.0,
            phase_power_age_s=5.0,
        )
        self.assertEqual(cap_w, 1500.0)
        self.assertFalse(status["phase_sensor_stale"])
        self.assertEqual(status["phase_power_age_s"], 5.0)

    def test_stale_reading_falls_back(self):
        cap_w, status = evaluate_phase_export_limit(
            self.CONFIG, phase_power_w=-100.0, last_output_w=1000.0,
            phase_power_age_s=600.0, requested_max_output_w=2400.0,
        )
        self.assertEqual(cap_w, 500.0)
        self.assertEqual(status["state"], "fallback")
        self.assertTrue(status["phase_sensor_stale"])
        self.assertIsNone(status["phase_power_w"])


class MeasuredOutputTest(unittest.TestCase):
    def _cap(self, measured):
        return compute_phase_export_cap_w(
            phase_power_w=-100.0,
            last_output_w=1500.0,
            limit_w=800.0,
            buffer_w=200.0,
            measured_output_w=measured,
        )

    def test_lower_measured_output_is_the_base(self):
        self.assertEqual(self._cap(500.0), 1000.0)

    def test_higher_or_invalid_measured_output_is_ignored(self):
        for measured in (1800.0, None, float("nan"), "unknown"):
            self.assertEqual(self._cap(measured), 2000.0)

    def test_tracker_needs_stable_command(self):
        tracker = PhaseExportCommandTracker(settle_cycles=2)
        self.assertFalse(tracker.observe(1000.0))
        self.assertFalse(tracker.observe(1000.0))
        self.assertTrue(tracker.observe(1005.0))
        self.assertFalse(tracker.observe(1500.0))
        self.assertFalse(tracker.observe(None))


class StatusTest(unittest.TestCase):
    def _status(self, phase, cap_w, requested=2400.0, entity="sensor.l2"):
        return build_phase_export_status(
            entity_id=entity,
            phase_power_w=phase,
            limit_w=800.0,
            buffer_w=200.0,
            fallback_output_w=800.0,
            cap_w=cap_w,
            requested_max_output_w=requested,
        )

    def test_states(self):
        self.assertEqual(self._status(None, None, entity=None)["state"], "disabled")
        self.assertEqual(self._status("unavailable", 800.0)["state"], "fallback")
        self.assertEqual(self._status(-900.0, 1200.0)["state"], "limiting")
        status = self._status(-300.0, 2700.0)
        self.assertEqual(status["state"], "ok")
        self.assertEqual(status["phase_export_w"], 300.0)


def _topology():
    return {
        "version": 1,
        "circuits": {
            "main": {"name": "Main", "phase": "unknown", "max_current_a": None,
                     "max_power_w": None, "parent_circuit_id": None},
            "c_a": {"name": "A", "phase": "l2", "max_current_a": None,
                    "max_power_w": None, "parent_circuit_id": "main"},
            "c_b": {"name": "B", "phase": "l2", "max_current_a": None,
                    "max_power_w": None, "parent_circuit_id": "main"},
            "c_c": {"name": "C", "phase": "l1", "max_current_a": None,
                    "max_power_w": None, "parent_circuit_id": "main"},
        },
        "load_domains": {},
        "connections": [
            {"id": "1", "device_id": "a", "output_id": "ac", "kind": "grid",
             "circuit_id": "c_a", "load_domain_id": None},
            {"id": "2", "device_id": "b", "output_id": "ac", "kind": "grid",
             "circuit_id": "c_b", "load_domain_id": None},
            {"id": "3", "device_id": "c", "output_id": "ac", "kind": "grid",
             "circuit_id": "c_c", "load_domain_id": None},
        ],
    }


def _device(device_id, circuit_id):
    return ShadowDevice(
        device_id=device_id, name=device_id, available=True, configured=True,
        supported=True, hems_blocked=False, protected=False, soc_pct=80.0,
        reserve_soc_pct=10.0, maximum_soc_pct=100.0, capacity_kwh=2.0,
        max_charge_w=2400.0, max_discharge_w=2400.0, circuit_ids=(circuit_id,),
    )


class ScopeConfigTest(unittest.TestCase):
    def test_normalizes_and_sorts_records(self):
        limits = normalize_phase_export_limits(
            [
                {"phase": "L2", "power_entity": " sensor.l2 ", "limit_w": 800,
                 "pv_entities": ["sensor.pv", "sensor.pv"]},
                {"phase": "l1", "power_entity": "sensor.l1", "buffer_w": 0},
            ]
        )
        self.assertEqual([item["phase"] for item in limits], ["l1", "l2"])
        self.assertEqual(limits[1]["power_entity"], "sensor.l2")
        self.assertEqual(limits[1]["buffer_w"], 100.0)
        self.assertEqual(limits[1]["fallback_output_w"], 800.0)
        self.assertEqual(limits[1]["pv_entities"], ["sensor.pv"])
        self.assertEqual(limits[0]["buffer_w"], 0.0)

    def test_rejects_invalid_records(self):
        for records in (
            [{"phase": "l4", "power_entity": "sensor.x"}],
            [{"phase": "l1", "power_entity": ""}],
            [{"phase": "l1", "power_entity": "sensor.x", "limit_w": -1}],
            [{"phase": "l1", "power_entity": "sensor.x"},
             {"phase": "l1", "power_entity": "sensor.y"}],
            [{"phase": "l1", "power_entity": "sensor.x",
              "pv_entities": ["sensor.x"]}],
        ):
            with self.assertRaises(ValueError):
                normalize_phase_export_limits(records)

    def test_scope_only_stores_configured_limits(self):
        scope = {"name": "Home", "group_ids": ["g"], "grid_mode": "signed",
                 "grid_power_entities": ["sensor.grid"]}
        plain = normalize_energy_scope_config({"scopes": {"s": scope}})
        self.assertNotIn("phase_export_limits", plain["scopes"]["s"])
        limited = normalize_energy_scope_config(
            {"scopes": {"s": {**scope, "phase_export_limits": [
                {"phase": "l2", "power_entity": "sensor.l2"}]}}}
        )
        self.assertEqual(
            limited["scopes"]["s"]["phase_export_limits"][0]["limit_w"], 800.0
        )
        # Normalizing twice is stable.
        self.assertEqual(normalize_energy_scope_config(limited), limited)


class PhaseSelectionTest(unittest.TestCase):
    def test_disabled_limits_do_not_require_phase_assignment(self):
        limits = [{"phase": "l1", "limit_w": 0}, {"phase": "l2", "limit_w": 800}]
        self.assertEqual(active_phase_export_limits(limits), [limits[1]])
        self.assertEqual(active_phase_export_limits(limits[:1]), [])

    def test_unknown_grid_connection_is_blocked_even_with_another_known_phase(self):
        topology = _topology()
        self.assertFalse(phase_assignment_unknown(topology, "a"))
        self.assertTrue(phase_assignment_unknown(topology, "missing"))
        self.assertTrue(phase_assignment_unknown(None, "a"))
        topology["connections"].append(
            {"device_id": "a", "kind": "grid", "circuit_id": "missing"}
        )
        self.assertTrue(phase_assignment_unknown(topology, "a"))
        status = phase_assignment_status("a")
        self.assertEqual(status["state"], "fallback")
        self.assertEqual(status["cap_w"], 0.0)
        self.assertEqual(status["reason"], "phase_assignment_unknown")

    def test_device_phase_from_topology(self):
        self.assertEqual(device_phases(_topology(), "a"), {"l2"})
        self.assertEqual(device_phases(_topology(), "x"), set())
        self.assertEqual(device_phases(None, "a"), set())

    def test_limit_selection(self):
        l1, l2 = {"phase": "l1"}, {"phase": "l2"}
        self.assertEqual(select_phase_limits_for_device([l1, l2], {"l2"}), [l2])
        self.assertEqual(select_phase_limits_for_device([l1], {"l2"}), [])
        # Unknown phase: only an unambiguous single limit is applied.
        self.assertEqual(select_phase_limits_for_device([l2], set()), [l2])
        self.assertEqual(select_phase_limits_for_device([l1, l2], set()), [])

    def test_evaluate_reports_phase_and_state(self):
        cap_w, status = evaluate_phase_export_limit(
            {"phase": "l2", "power_entity": "sensor.l2", "limit_w": 800,
             "buffer_w": 200, "fallback_output_w": 800},
            phase_power_w=-900.0, last_output_w=1500.0,
            requested_max_output_w=2400.0,
        )
        self.assertEqual(cap_w, 1200.0)
        self.assertEqual(status["phase"], "l2")
        self.assertEqual(status["state"], "limiting")


class SharedHeadroomTest(unittest.TestCase):
    def _allocate(self, target_w, caps):
        topology = topology_with_phase_export_caps(_topology(), caps)
        result = allocate_staged_efficiency(
            target_w,
            (_device("a", "c_a"), _device("b", "c_b"), _device("c", "c_c")),
            topology,
        )
        return {
            item["device_id"]: item["proposed_power_w"] for item in result.devices
        }

    def test_two_batteries_on_one_phase_share_the_cap(self):
        outputs = self._allocate(-6000.0, {"l2": 1000.0})
        self.assertLessEqual(outputs["a"] + outputs["b"], 1000.0 + 1e-6)
        self.assertAlmostEqual(outputs["a"] + outputs["b"], 1000.0, places=1)
        # The battery on the unlimited phase is not restricted.
        self.assertEqual(outputs["c"], 2400.0)

    def test_exhausted_headroom_stops_only_the_limited_phase(self):
        outputs = self._allocate(-3000.0, {"l2": 0.0})
        self.assertAlmostEqual(outputs.get("a", 0.0) + outputs.get("b", 0.0), 0.0, places=1)
        self.assertEqual(outputs["c"], 2400.0)

    def test_uncapped_topology_is_unchanged(self):
        topology = _topology()
        self.assertEqual(
            topology_with_phase_export_caps(topology, {})["circuits"],
            topology["circuits"],
        )
        self.assertNotIn("__phase_export_limit_l2__", topology["circuits"])

    def test_branches_with_different_parents_split_the_cap(self):
        topology = _topology()
        topology["circuits"]["c_b"]["parent_circuit_id"] = None
        capped = topology_with_phase_export_caps(topology, {"l2": 1000.0})
        limits = [
            circuit["max_power_w"]
            for circuit_id, circuit in capped["circuits"].items()
            if circuit_id.startswith("__phase_export_limit_l2")
        ]
        self.assertEqual(limits, [500.0, 500.0])


class PhaseExportSettleTests(unittest.TestCase):
    """The phase reading lags the command; the cap must not act twice."""

    def _cap(self, phase, last, output_range):
        return compute_phase_export_cap_w(
            phase_power_w=phase,
            last_output_w=last,
            limit_w=800.0,
            buffer_w=200.0,
            recent_output_range_w=output_range,
        )

    def test_settled_range_behaves_like_before(self):
        self.assertEqual(self._cap(-900.0, 1500.0, (1500.0, 1500.0)), 1200.0)
        self.assertEqual(self._cap(-900.0, 1500.0, None), 1200.0)

    def test_hold_while_reading_may_show_older_command(self):
        # Command was already reduced 1500 -> 1200; the meter still shows the
        # export of 1500 W. Reducing again would undershoot.
        self.assertEqual(self._cap(-900.0, 1200.0, (1200.0, 1500.0)), 1200.0)

    def test_certain_excess_is_still_reduced_while_settling(self):
        # Even if the reading already showed the highest command, the export
        # would be too high: reduce by the certain part.
        self.assertEqual(self._cap(-1400.0, 1200.0, (1200.0, 1500.0)), 700.0)

    def test_rise_only_up_to_the_safe_cap_while_settling(self):
        # Ramp-up 550 -> 1100: actual output is at least 550 W.
        self.assertEqual(self._cap(-250.0, 1100.0, (550.0, 1100.0)), 1100.0)
        self.assertEqual(self._cap(300.0, 1100.0, (550.0, 1100.0)), 1450.0)

    def test_measured_output_is_ignored_while_settling(self):
        value = compute_phase_export_cap_w(
            phase_power_w=-900.0,
            last_output_w=1200.0,
            limit_w=800.0,
            buffer_w=200.0,
            measured_output_w=100.0,
            recent_output_range_w=(1200.0, 1500.0),
        )
        self.assertEqual(value, 1200.0)

    def test_history_window(self):
        history = PhaseExportCommandHistory(settle_s=12.0)
        self.assertEqual(history.observe(0.0, 1500.0), (1500.0, 1500.0))
        self.assertEqual(history.observe(3.0, 1200.0), (1200.0, 1500.0))
        self.assertEqual(history.observe(9.0, 1200.0), (1200.0, 1500.0))
        # 12 s after the change the old command has left the window.
        self.assertEqual(history.observe(15.0, 1200.0), (1200.0, 1200.0))

    def test_history_extends_window_by_reading_age(self):
        history = PhaseExportCommandHistory(settle_s=12.0)
        history.observe(0.0, 1500.0)
        history.observe(3.0, 1200.0)
        self.assertEqual(history.observe(15.0, 1200.0, 5.0), (1200.0, 1500.0))
        self.assertEqual(history.observe(20.0, 1200.0, 5.0), (1200.0, 1200.0))

    def test_history_ends_early_only_with_fresh_matching_feedback_and_phase(self):
        from datetime import UTC, datetime, timedelta

        start = datetime(2026, 12, 21, 17, 56, 3, tzinfo=UTC)
        history = PhaseExportCommandHistory(settle_s=12)
        history.observe(100, 2400)
        self.assertEqual(history.observe(101, 1613), (1613, 2400))
        feedback = start + timedelta(seconds=2)
        now = start + timedelta(seconds=4)
        for measured, observed, phase in (
            (2400, feedback, now),
            (1613, start - timedelta(seconds=1), now),
            (1613, feedback, start),
            (1613, None, now),
        ):
            self.assertEqual(history.observe(
                105, 1613, measured_output_w=measured, measured_at=observed,
                phase_reading_at=phase, now_utc=now,
            ), (1613, 2400))
        self.assertEqual(history.observe(
            105, 1613, measured_output_w=1613, measured_at=feedback,
            phase_reading_at=now, now_utc=now,
        ), (1613, 1613))
        self.assertAlmostEqual(compute_phase_export_cap_w(
            phase_power_w=-997, last_output_w=1613, limit_w=800, buffer_w=200,
            recent_output_range_w=(1613, 1613),
        ), 1216)

    def test_history_resets_on_invalid_input_or_clock_jump(self):
        history = PhaseExportCommandHistory(settle_s=12.0)
        history.observe(100.0, 1500.0)
        self.assertIsNone(history.observe(None, 1200.0))
        self.assertEqual(history.observe(5.0, 900.0), (900.0, 900.0))

    def test_lagging_meter_does_not_oscillate(self):
        # Meter shows the command of two cycles ago (3 s cycle, ~6 s lag).
        history = PhaseExportCommandHistory(settle_s=12.0)
        commands = [0.0, 0.0, 0.0]
        exports = []
        for cycle in range(60):
            now = cycle * 3.0
            actual = commands[-3]
            phase = 300.0 - actual
            last = commands[-1]
            value = compute_phase_export_cap_w(
                phase_power_w=phase,
                last_output_w=last,
                limit_w=800.0,
                buffer_w=200.0,
                recent_output_range_w=history.observe(now, last),
            )
            requested = last + min(550.0, 3300.0 - actual)
            commands.append(max(0.0, min(2400.0, requested, value)))
            exports.append(-phase)
        self.assertLessEqual(max(exports), 600.0)
        self.assertEqual(commands[-1], 900.0)
        self.assertEqual(set(commands[-10:]), {900.0})

    def test_status_reports_settling(self):
        _, status = evaluate_phase_export_limit(
            {"power_entity": "sensor.l2", "limit_w": 800, "buffer_w": 200},
            phase_power_w=-900.0,
            last_output_w=1200.0,
            recent_output_range_w=(1200.0, 1500.0),
        )
        self.assertTrue(status["settling"])


class PhaseExportUrgentTriggerTests(unittest.TestCase):
    def test_only_export_above_the_limit_counts(self):
        self.assertTrue(phase_export_exceeds_limit("-1700.5", 800.0))
        self.assertFalse(phase_export_exceeds_limit(-800.0, 800.0))
        # Regular operation settles at limit - buffer.
        self.assertFalse(phase_export_exceeds_limit(-600.0, 800.0))
        self.assertFalse(phase_export_exceeds_limit(1700.0, 800.0))

    def test_invalid_reading_or_disabled_limit_never_counts(self):
        for raw in ("unavailable", "unknown", None, "nan", "inf"):
            self.assertFalse(phase_export_exceeds_limit(raw, 800.0))
        self.assertFalse(phase_export_exceeds_limit(-1700.0, 0.0))
        self.assertFalse(phase_export_exceeds_limit(-1700.0, None))

    def test_violation_while_discharging_triggers_immediately(self):
        trigger = PhaseExportUrgentTrigger()
        self.assertTrue(
            trigger.should_refresh(
                now_s=100.0, phase_power_w=-1700.0, limit_w=800.0, last_output_w=2400.0
            )
        )

    def test_no_trigger_without_output_command(self):
        trigger = PhaseExportUrgentTrigger()
        for last_output_w in (0.0, None):
            self.assertFalse(
                trigger.should_refresh(
                    now_s=100.0,
                    phase_power_w=-1700.0,
                    limit_w=800.0,
                    last_output_w=last_output_w,
                )
            )

    def test_one_violation_is_answered_once_per_interval(self):
        trigger = PhaseExportUrgentTrigger(min_interval_s=5.0)
        kwargs = {"phase_power_w": -1700.0, "limit_w": 800.0, "last_output_w": 2400.0}
        self.assertTrue(trigger.should_refresh(now_s=100.0, **kwargs))
        # Meter updates every second while the device still ramps down.
        for now_s in (101.0, 102.0, 104.9):
            self.assertFalse(trigger.should_refresh(now_s=now_s, **kwargs))
        self.assertTrue(trigger.should_refresh(now_s=105.0, **kwargs))

    def test_rejected_reading_does_not_start_the_interval(self):
        trigger = PhaseExportUrgentTrigger(min_interval_s=5.0)
        self.assertFalse(
            trigger.should_refresh(
                now_s=100.0, phase_power_w=-600.0, limit_w=800.0, last_output_w=2400.0
            )
        )
        self.assertTrue(
            trigger.should_refresh(
                now_s=100.5, phase_power_w=-1700.0, limit_w=800.0, last_output_w=2400.0
            )
        )

    def test_clock_reset_does_not_block(self):
        trigger = PhaseExportUrgentTrigger(min_interval_s=5.0)
        kwargs = {"phase_power_w": -1700.0, "limit_w": 800.0, "last_output_w": 2400.0}
        self.assertTrue(trigger.should_refresh(now_s=100.0, **kwargs))
        self.assertTrue(trigger.should_refresh(now_s=3.0, **kwargs))

    def test_second_load_step_inside_the_interval_triggers(self):
        # Field test 2026-12-24 (dev22): second step 1.4 s after the first.
        trigger = PhaseExportUrgentTrigger(min_interval_s=5.0)
        kwargs = {"limit_w": 800.0}
        self.assertTrue(trigger.should_refresh(
            now_s=51.68, phase_power_w=-1214.0, last_output_w=2400.0, **kwargs
        ))
        # Export grew by 787 W although the output was lowered: new violation.
        self.assertTrue(trigger.should_refresh(
            now_s=52.68, phase_power_w=-2001.5, last_output_w=1786.0, **kwargs
        ))
        # The device follows: export falls, nothing new to answer.
        self.assertFalse(trigger.should_refresh(
            now_s=53.73, phase_power_w=-1407.7, last_output_w=999.0, **kwargs
        ))

    def test_small_growth_inside_the_interval_is_the_same_violation(self):
        trigger = PhaseExportUrgentTrigger(min_interval_s=5.0, regrowth_w=200.0)
        kwargs = {"limit_w": 800.0, "last_output_w": 2400.0}
        self.assertTrue(trigger.should_refresh(now_s=100.0, phase_power_w=-1700.0, **kwargs))
        self.assertFalse(trigger.should_refresh(now_s=101.0, phase_power_w=-1900.0, **kwargs))
        self.assertTrue(trigger.should_refresh(now_s=102.0, phase_power_w=-1900.1, **kwargs))

    def test_rejected_reading_reports_when_to_look_again(self):
        trigger = PhaseExportUrgentTrigger(min_interval_s=5.0)
        kwargs = {"phase_power_w": -1700.0, "limit_w": 800.0, "last_output_w": 2400.0}
        self.assertTrue(trigger.should_refresh(now_s=100.0, **kwargs))
        self.assertIsNone(trigger.retry_after_s)
        self.assertFalse(trigger.should_refresh(now_s=102.0, **kwargs))
        self.assertAlmostEqual(trigger.retry_after_s, 3.0)
        # A steady value above the limit is answered when the interval ends.
        self.assertTrue(trigger.should_refresh(now_s=105.0, **kwargs))
        self.assertIsNone(trigger.retry_after_s)
        # Readings that do not qualify never ask for a retry.
        self.assertFalse(trigger.should_refresh(
            now_s=106.0, phase_power_w=-600.0, limit_w=800.0, last_output_w=2400.0
        ))
        self.assertIsNone(trigger.retry_after_s)

    def test_second_step_cap_matches_the_remaining_load(self):
        # Same field test: the cycle the second reading now starts.
        history = PhaseExportCommandHistory(settle_s=12.0)
        history.observe(30.0, 2400.0)
        history.observe(51.68, 2400.0)
        output_range = history.observe(52.68, 1786.0, 0.0)
        self.assertEqual(output_range, (1786.0, 2400.0))
        self.assertAlmostEqual(compute_phase_export_cap_w(
            phase_power_w=-2001.5, last_output_w=1786.0, limit_w=800, buffer_w=200,
            recent_output_range_w=output_range,
        ), 998.5)

    def test_urgent_interval_state_is_independent_per_phase_sensor(self):
        triggers = {
            "sensor.l2": PhaseExportUrgentTrigger(min_interval_s=5.0),
            "sensor.l3": PhaseExportUrgentTrigger(min_interval_s=5.0),
        }
        kwargs = {"limit_w": 800.0, "last_output_w": 2400.0}
        self.assertTrue(triggers["sensor.l2"].should_refresh(
            now_s=100.0, phase_power_w=-1700.0, **kwargs
        ))
        self.assertTrue(triggers["sensor.l3"].should_refresh(
            now_s=101.0, phase_power_w=-1700.0, **kwargs
        ))
        self.assertFalse(triggers["sensor.l2"].should_refresh(
            now_s=102.0, phase_power_w=-1800.0, **kwargs
        ))
        self.assertTrue(triggers["sensor.l2"].should_refresh(
            now_s=102.0, phase_power_w=-1900.1, **kwargs
        ))


class PhaseExportSameReadingTests(unittest.TestCase):
    """Without a new phase reading the cap must not rise."""

    CONFIG = {"power_entity": "sensor.l2", "limit_w": 800, "buffer_w": 200}

    def test_cap_does_not_rise_on_the_same_reading(self):
        cap_w, status = evaluate_phase_export_limit(
            self.CONFIG, phase_power_w=-436.0, last_output_w=2400.0,
            same_reading_cap_w=2474.0,
        )
        self.assertEqual(cap_w, 2474.0)
        self.assertTrue(status["held_for_new_reading"])

    def test_cap_may_fall_on_the_same_reading(self):
        cap_w, status = evaluate_phase_export_limit(
            self.CONFIG, phase_power_w=-436.0, last_output_w=1000.0,
            same_reading_cap_w=2474.0,
        )
        self.assertEqual(cap_w, 1164.0)
        self.assertFalse(status["held_for_new_reading"])

    def test_fallback_is_not_held(self):
        cap_w, status = evaluate_phase_export_limit(
            {**self.CONFIG, "fallback_output_w": 800},
            phase_power_w=None, last_output_w=2400.0, same_reading_cap_w=300.0,
        )
        self.assertEqual(cap_w, 800.0)
        self.assertFalse(status["held_for_new_reading"])

    def test_frozen_reading_does_not_wind_up(self):
        # Field test 19 Dec: reading frozen at -436 W, cap followed the
        # command upwards (2474 -> 2564 W).
        guard = PhaseExportReadingGuard()
        last = 2310.0
        caps = []
        for _ in range(6):
            cap_w, _status = evaluate_phase_export_limit(
                self.CONFIG, phase_power_w=-436.0, last_output_w=last,
                same_reading_cap_w=guard.previous_cap("t0"),
            )
            guard.record("t0", cap_w)
            caps.append(cap_w)
            last = min(cap_w, last + 50.0)
        self.assertEqual(set(caps), {2474.0})

    def test_guard_forgets_on_new_or_invalid_reading(self):
        guard = PhaseExportReadingGuard()
        guard.record("t0", 900.0)
        self.assertEqual(guard.previous_cap("t0"), 900.0)
        self.assertIsNone(guard.previous_cap("t1"))
        self.assertIsNone(guard.previous_cap(None))
        guard.record("t0", 800.0, valid=False)
        self.assertIsNone(guard.previous_cap("t0"))


class PhaseSensorInputTests(unittest.TestCase):
    """Unit, sign and configuration checks of the phase sensor."""

    def test_power_to_watts(self):
        self.assertEqual(power_to_watts(-850.0, "W"), -850.0)
        self.assertEqual(power_to_watts("-850", None), -850.0)
        self.assertEqual(power_to_watts(-1.2, "kW"), -1200.0)
        self.assertIsNone(power_to_watts(3.5, "A"))
        self.assertIsNone(power_to_watts("unavailable", "W"))

    def _error(self, **kwargs):
        values = {
            "power_entity": "sensor.l2",
            "limit_w": 800,
            "buffer_w": 100,
            "grid_entities": ("sensor.grid",),
            "unit": "W",
        }
        values.update(kwargs)
        return phase_export_limit_input_error(**values)

    def test_valid_configuration(self):
        self.assertIsNone(self._error())
        self.assertIsNone(self._error(unit="kW"))
        self.assertIsNone(self._error(unit=None))

    def test_disabled_limit_is_not_checked(self):
        self.assertIsNone(self._error(limit_w=0, buffer_w=100, unit="A"))
        self.assertIsNone(self._error(power_entity=""))

    def test_configuration_errors(self):
        self.assertEqual(self._error(unit="A"), "phase_export_limit_unit")
        self.assertEqual(self._error(buffer_w=800), "phase_export_limit_buffer")
        self.assertEqual(
            self._error(power_entity="sensor.grid"),
            "phase_export_limit_is_grid_sensor",
        )

    def test_inverted_sensor_is_reported_after_a_while(self):
        # Battery idle, phase really imports 400 W, sensor shows -400 W.
        check = PhaseExportPlausibility()
        self.assertFalse(check.observe(0.0, -400.0, 0.0))
        self.assertFalse(check.observe(59.0, -400.0, 0.0))
        self.assertTrue(check.observe(60.0, -400.0, 0.0))

    def test_plausible_export_is_not_reported(self):
        check = PhaseExportPlausibility()
        for now in range(0, 300, 10):
            # 900 W out, 300 W load on the phase.
            self.assertFalse(check.observe(float(now), -600.0, 900.0))
            # Configured PV explains the export while the battery idles.
            self.assertFalse(check.observe(float(now) + 5, -500.0, 0.0, 450.0))

    def test_short_excess_after_a_command_drop_is_not_reported(self):
        check = PhaseExportPlausibility()
        self.assertFalse(check.observe(0.0, -1700.0, 800.0))
        self.assertFalse(check.observe(10.0, -1700.0, 800.0))
        self.assertFalse(check.observe(20.0, -600.0, 800.0))
        self.assertFalse(check.observe(79.0, -1700.0, 800.0))

    def test_invalid_reading_resets_the_check(self):
        check = PhaseExportPlausibility()
        check.observe(0.0, -400.0, 0.0)
        self.assertFalse(check.observe(50.0, None, 0.0))
        self.assertFalse(check.observe(70.0, -400.0, 0.0))


if __name__ == "__main__":
    unittest.main()


class RepeatedPhaseExportCorrectionTests(unittest.TestCase):
    def hold(self, **overrides):
        values = {
            "same_phase_reading": True, "same_control_reading": True,
            "phase_cap_w": 1021.5, "previous_output_w": 1022,
            "proposed_output_w": 222, "maximum_output_w": 1021.5,
            "requested_output_w": 1035.8,
            "reason": "output_decrease_to_avoid_export_discharge_keepalive",
        }
        values.update(overrides)
        return repeated_phase_export_hold_w(**values)

    def test_field_report_repeated_correction_is_held(self):
        self.assertEqual(self.hold(), 1021.5)

    def test_new_phase_or_grid_reading_allows_further_reduction(self):
        self.assertIsNone(self.hold(same_phase_reading=False))
        self.assertIsNone(self.hold(same_control_reading=False))

    def test_other_limits_and_modes_remain_authoritative(self):
        self.assertIsNone(self.hold(reason="blocked_by_arbiter_cell_voltage"))
        self.assertIsNone(self.hold(reason="output_increase_to_reduce_import"))
        self.assertIsNone(self.hold(phase_cap_w=800))
        self.assertIsNone(self.hold(maximum_output_w=0))
        self.assertIsNone(self.hold(requested_output_w=100))
        self.assertIsNone(self.hold(previous_output_w=2400))
        self.assertIsNone(self.hold(phase_cap_w=None))
        self.assertIsNone(self.hold(proposed_output_w=float("nan")))

    def test_lower_current_ceiling_is_respected(self):
        self.assertEqual(self.hold(maximum_output_w=700), 700)
        self.assertEqual(self.hold(requested_output_w=700), 780)


class PhaseExportFeedbackHoldTests(unittest.TestCase):
    def setUp(self):
        from datetime import UTC, datetime
        self.sent_at = datetime(2026, 12, 21, 16, 36, 18, tzinfo=UTC)
        self.guard = PhaseExportFeedbackHold()
        self.guard.record(phase_key="l2", now_s=100, sent_at=self.sent_at,
                          previous_w=2400, sent_w=1242, cap_w=1241.7)
        self.values = dict(
            phase_key="l2", now_s=101.4, measured_w=2398,
            observed_at=self.sent_at, cap_w=1242, previous_w=1242,
            proposed_w=558, maximum_w=1242, requested_w=2400,
            reason="output_decrease_to_avoid_export",
        )

    def test_new_meter_reading_does_not_repeat_reduction(self):
        self.assertEqual(self.guard.hold(**self.values), 1242)

    def test_grid_corrected_request_does_not_repeat_the_same_reduction(self):
        for requested, proposed in ((303, 383), (31, 225)):
            self.assertEqual(self.guard.hold(**{
                **self.values, "requested_w": requested, "proposed_w": proposed,
            }), 1242)

    def test_new_stricter_phase_cap_and_safety_ceiling_still_apply(self):
        self.assertEqual(self.guard.hold(**{**self.values, "cap_w": 900}), 900)
        self.assertEqual(self.guard.hold(**{**self.values, "maximum_w": 700}), 700)
        self.assertEqual(self.guard.hold(**{**self.values, "requested_w": 0}), 1242)

    def test_feedback_must_be_fresh_and_close_to_target(self):
        from datetime import timedelta
        self.assertEqual(self.guard.hold(**{**self.values, "measured_w": 1242,
                         "observed_at": self.sent_at - timedelta(seconds=1)}), 1242)
        self.assertIsNone(self.guard.hold(**{**self.values, "measured_w": 1242,
                          "observed_at": self.sent_at + timedelta(seconds=2)}))
        self.assertIsNone(self.guard.hold(**self.values))

    def test_timeout_and_mode_change_release_the_hold(self):
        self.assertIsNone(self.guard.hold(**{**self.values, "now_s": 113}))
        self.assertIsNone(self.guard.hold(**self.values))
        self.guard.record(phase_key="l2", now_s=100, sent_at=self.sent_at,
                          previous_w=2400, sent_w=1242, cap_w=1242)
        self.assertIsNone(self.guard.hold(**{**self.values, "phase_key": None}))

    def test_other_control_reasons_and_unrelated_writes_are_not_held(self):
        self.assertIsNone(self.guard.hold(**{**self.values, "reason": "cell_voltage_protection"}))
        guard = PhaseExportFeedbackHold()
        guard.record(phase_key="l2", now_s=100, sent_at=self.sent_at,
                     previous_w=2400, sent_w=1300, cap_w=1242)
        self.assertIsNone(guard.hold(**self.values))

    def test_reduction_below_cap_is_held_even_with_zero_request(self):
        guard = PhaseExportFeedbackHold()
        guard.record(phase_key="l2", now_s=100, sent_at=self.sent_at,
                     previous_w=1485, sent_w=712, cap_w=1486)
        values = {**self.values, "previous_w": 712, "cap_w": 1486,
                  "requested_w": 0, "proposed_w": 149}
        self.assertEqual(guard.hold(**values), 712)
        self.assertEqual(guard.hold(**{**values, "cap_w": 500}), 500)
        self.assertEqual(guard.hold(**{**values, "maximum_w": 400}), 400)
