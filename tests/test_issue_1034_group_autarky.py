"""Regression for the group load-drop sequence in issue #1034."""

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.power_controller import (
    PowerContext,
    PowerController,
)


def test_autarky_load_drop_uses_allocated_group_output_as_baseline() -> None:
    # The group still had 1387 W allocated when export reached 909 W.
    # Using the preceding strategy decision (~35 W) would idle the group.
    context = PowerContext(
        soc=60,
        soc_min=10,
        soc_max=100,
        max_charge_w=2000,
        max_discharge_w=1800,
        grid_import_w=0,
        grid_export_w=909,
        prev_discharge_w=1387,
        prev_charge_w=0,
        target_grid_w=10,
        deadband_w=25,
        export_guard_w=50,
        kp_up=1,
        kp_down=1,
        max_step_up_w=150,
        max_step_down_w=150,
        keepalive_min_deficit_w=0,
        keepalive_min_output_w=0,
    )

    assert 0 < PowerController.delta_discharge(context) < 1387
