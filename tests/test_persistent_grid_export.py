from custom_components.battery_smartflow_ai.grid_history import GridHistory
from custom_components.battery_smartflow_ai.regulation_models import (
    ModeArbiterResult,
    StrategyIntent,
)
from custom_components.battery_smartflow_ai.regulation_power_controller import (
    RegulationPowerConfig,
    RegulationPowerController,
)


def output(grid, intent="cover_deficit", metadata=None, target=0):
    strategy = StrategyIntent(intent=intent, requested_mode="output", requested_power_w=800,
                              reason="test", metadata=metadata or {})
    arbiter = ModeArbiterResult(requested_mode="output", resolved_mode="output",
                                allowed=True, reason="test")
    controller = RegulationPowerController(RegulationPowerConfig(discharge_target_import_w=target))
    return controller.calculate(intent=strategy, arbiter=arbiter, grid=grid,
                                previous_output_w=500)


def test_persistent_export_trim_and_invalid_reset():
    history = GridHistory()
    for _ in range(2):
        state = history.update(grid_import_w=0, grid_export_w=20)
        assert output(state).metadata["persistent_export_trim_w"] == 0
    state = history.update(grid_import_w=0, grid_export_w=20)
    result = output(state)
    assert result.reason == "output_persistent_export_trim"
    assert 0 < result.metadata["persistent_export_trim_w"] <= 20
    assert result.final_power_w < 500
    gap = history.update(grid_import_w=0, grid_export_w=0, valid=False)
    assert output(gap).metadata["persistent_export_trim_w"] == 0
    assert history.update(grid_import_w=0, grid_export_w=20).small_export_cycles == 1


def test_manual_and_import_are_not_export_trimmed():
    history = GridHistory()
    for _ in range(3):
        state = history.update(grid_import_w=0, grid_export_w=20)
    assert output(state, "manual_discharge").metadata["persistent_export_trim_w"] == 0
    state = history.update(grid_import_w=20, grid_export_w=0)
    assert output(state).metadata["persistent_export_trim_w"] == 0
