"""Summarize group command targets and the telemetry seen before writing."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from .hardware.zendure.privacy import public_device_id


def _measured(value: Any) -> float | None:
    if value is None or not value.valid:
        return None
    try:
        number = float(value.value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def build_group_control_diagnostics(
    commands: Mapping[str, Any],
    states: Mapping[str, Any],
    *,
    status: str,
    results: Sequence[tuple[str, Any]] = (),
    phase: str = "target",
    delivery_caps: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Keep requested, reported and measured power distinct for each member."""

    result_by_id = dict(results)
    members = {}
    for device_id, command in commands.items():
        state = states.get(device_id)
        result = result_by_id.get(device_id)
        members[public_device_id(device_id)] = {
            "delivery_limit_w": (delivery_caps or {}).get(device_id),
            "delivery_status": (
                "quarantined" if (delivery_caps or {}).get(device_id) == 0
                else "probe" if (delivery_caps or {}).get(device_id) == 100
                else "limited" if device_id in (delivery_caps or {}) else "normal"
            ),
            "target_input_w": command.input_limit_w,
            "target_output_w": command.output_limit_w,
            "requested_input_w": (
                0.0 if phase == "handover_stop" else command.input_limit_w
            )
            if result is not None
            else None,
            "requested_output_w": (
                0.0 if phase == "handover_stop" else command.output_limit_w
            )
            if result is not None
            else None,
            "reported_input_limit_w": _measured(state.setpoints.input_limit_w)
            if state
            else None,
            "reported_output_limit_w": _measured(state.setpoints.output_limit_w)
            if state
            else None,
            "measured_ac_input_w": _measured(state.ac_input_power_w) if state else None,
            "measured_charge_w": _measured(state.charge_power_w) if state else None,
            "measured_discharge_w": _measured(state.discharge_power_w)
            if state
            else None,
            "command_result": str(result.status) if result is not None else "not_sent",
            "command_reason": str(result.reason).split(":", 1)[0]
            if result is not None
            else None,
        }
    return {
        "status": status.split(":", 1)[0],
        "phase": phase,
        "telemetry_observed": "before_command",
        "group_target_w": next(
            (command.metadata.get("group_target_w") for command in commands.values()
             if "group_target_w" in command.metadata),
            None,
        ),
        "allocated_signed_w": sum(
            float(command.input_limit_w or 0) - float(command.output_limit_w or 0)
            for command in commands.values()
        ) if commands else None,
        "members": members,
    }
