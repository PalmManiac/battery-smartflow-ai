"""Sparse Hyper pack direction is a display estimate only."""

import unittest
from datetime import UTC, datetime, timedelta

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.core.models.states import (
    MeasuredValue,
    ValueValidity,
)
from custom_components.battery_smartflow_ai.native_pack_display import (
    evaluate_pack_display_direction,
    infer_pack_display_direction,
    pack_display_diagnostics,
)


class PackDisplayDirectionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 16, tzinfo=UTC)

    def value(self, number, seconds=0):
        return MeasuredValue.available(
            number, observed_at=self.now - timedelta(seconds=seconds)
        )

    def infer(self, *, charge=84, discharge=0, pack=None, model="Hyper 2000", online=True):
        return infer_pack_display_direction(
            model=model,
            online=online,
            system={"charge_power_w": self.value(charge),
                    "discharge_power_w": self.value(discharge)},
            pack=pack if pack is not None else {"reported_power_w": self.value(39)},
            now=self.now,
        )

    def test_sparse_charge_and_discharge(self):
        for charge, discharge, expected in ((84, 0, (39, 0)), (0, 84, (0, 39))):
            estimate = self.infer(charge=charge, discharge=discharge)
            self.assertEqual((estimate.charge_w, estimate.discharge_w), expected)
            self.assertEqual(estimate.source, "system_direction")
            self.assertEqual(estimate.confidence, "inferred")
            self.assertEqual(estimate.observed_at, self.now)

    def test_no_inference_for_other_models_offline_or_ambiguous_flow(self):
        self.assertIsNone(self.infer(model="SolarFlow2400AC"))
        self.assertIsNone(self.infer(online=False))
        self.assertIsNone(self.infer(charge=0, discharge=0))
        self.assertIsNone(self.infer(charge=84, discharge=10))
        self.assertIsNone(self.infer(charge=10))

    def test_stale_invalid_and_future_magnitude(self):
        for value in (self.value(39, 31), self.value(39, -1), self.value(float("nan")),
                      MeasuredValue.absent(ValueValidity.INVALID)):
            self.assertIsNone(self.infer(pack={"reported_power_w": value}))

    def test_pack_evidence_takes_precedence(self):
        for key, value in (("state_code", 2), ("state_code", 0), ("current_a", -1),
                           ("charge_power_w", 39), ("discharge_power_w", 0)):
            self.assertIsNone(self.infer(pack={
                "reported_power_w": self.value(39), key: self.value(value),
            }))

    def test_stale_system_direction_is_not_used(self):
        estimate = infer_pack_display_direction(
            model="Hyper2000", online=True,
            system={"charge_power_w": self.value(84, 31),
                    "discharge_power_w": self.value(0)},
            pack={"reported_power_w": self.value(39)}, now=self.now,
        )
        self.assertIsNone(estimate)


    def test_only_older_conflicting_evidence_can_be_superseded(self):
        for key, value in (("state_code", 2), ("current_a", -1), ("discharge_power_w", 20)):
            with self.subTest(key=key):
                pack = {"reported_power_w": self.value(39), key: self.value(value, 3)}
                self.assertEqual(self.infer(pack=pack).charge_w, 39)
                for age in (-1, 0, 1):
                    pack[key] = self.value(value, age)
                    self.assertIsNone(self.infer(pack=pack))

    def test_system_evidence_must_be_near_and_newer(self):
        pack = {"reported_power_w": self.value(39), "state_code": self.value(2, 4)}
        for age in (5, 11):
            estimate, reason = evaluate_pack_display_direction(
                model="Hyper2000", online=True, pack=pack, now=self.now,
                system={"charge_power_w": self.value(84, age),
                        "discharge_power_w": self.value(0)},
            )
            self.assertIsNone(estimate)
            self.assertEqual(reason, "conflicting_pack_state")

    def test_diagnostics_do_not_mutate_pack_measurements(self):
        from types import SimpleNamespace
        absent = MeasuredValue.absent(ValueValidity.MISSING)
        pack = SimpleNamespace(
            pack_id="pack", reported_power_w=self.value(39), state_code=self.value(2, 3),
            current_a=absent, charge_power_w=absent, discharge_power_w=absent,
        )
        state = SimpleNamespace(packs=(pack,), charge_power_w=self.value(84),
                                discharge_power_w=self.value(0))
        result = pack_display_diagnostics(state, self.now, model="Hyper2000", online=True)
        self.assertEqual(result["pack"]["reason"], "inferred")
        self.assertEqual(result["pack"]["charge_w"], 39)
        self.assertIs(pack.charge_power_w, absent)
        self.assertEqual(pack.state_code.value, 2)
        result = pack_display_diagnostics(state, self.now, model="Hyper2000", online=False)
        self.assertEqual(result["pack"]["reason"], "system_offline")
