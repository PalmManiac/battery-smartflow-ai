"""Runtime selections must survive an immediate options reload."""

import asyncio

import pytest

from test_dev1_5_cell_voltage_and_house_load import ZendureSmartFlowCoordinator


def test_runtime_selections_are_saved_before_returning():
    coordinator = ZendureSmartFlowCoordinator.__new__(ZendureSmartFlowCoordinator)
    coordinator.runtime_mode = {"ai_mode": "automatic", "manual_action": "standby"}
    saved = []

    async def save():
        saved.append(dict(coordinator.runtime_mode))

    coordinator._save = save
    asyncio.run(coordinator.async_set_runtime_option("ai_mode", "manual"))
    asyncio.run(coordinator.async_set_runtime_option("manual_action", "discharge"))
    assert saved[-1] == {"ai_mode": "manual", "manual_action": "discharge"}
    with pytest.raises(ValueError):
        asyncio.run(coordinator.async_set_runtime_option("manual_action", "invalid"))
    assert len(saved) == 2
