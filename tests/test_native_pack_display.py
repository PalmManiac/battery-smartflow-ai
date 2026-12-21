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
    infer_pack_display_direction,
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
