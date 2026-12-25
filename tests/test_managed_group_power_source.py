"""A managed group's own power must not be treated as an external battery."""

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.native_registry_identity import (  # noqa: E402
    is_managed_group_power_sensor,
    native_hardware_unique_id,
)


def test_only_exact_managed_group_or_member_power_sensors_match():
    def matches(unique_id):
        return is_managed_group_power_sensor(unique_id, "entry", "garden", ("a", "b"))

    assert matches("battery_smartflow_ai_entry_group_garden_ac_output_power_w")
    assert matches(native_hardware_unique_id("entry", "main", "a", "charge_power_w"))
    assert not matches(native_hardware_unique_id("entry", "main", "other", "charge_power_w"))
    assert not matches("battery_smartflow_ai_entry_group_other_charge_power_w")
    assert not matches(native_hardware_unique_id("other_entry", "main", "a", "charge_power_w"))
    assert not matches("battery_smartflow_ai_entry_group_garden_soc_pct")
