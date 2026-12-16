"""Tests for the optional per-phase export limit (discharge cap)."""

from __future__ import annotations

import unittest

from support import bootstrap


bootstrap()

from custom_components.battery_smartflow_ai.phase_export_limit import (  # noqa: E402
    PhaseExportCommandTracker,
    allowed_phase_export_w,
    build_phase_export_status,
    compute_phase_export_cap_w,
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

    def test_pv_is_ignored_while_phase_sensor_is_valid(self):
        self.assertEqual(self._cap(300.0, phase=-100.0), 2500.0)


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


if __name__ == "__main__":
    unittest.main()
