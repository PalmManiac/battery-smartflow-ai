"""Persisted regulation state derived from confirmed device commands."""

from __future__ import annotations

from collections.abc import Mapping

from .core.models import (
    CommandExecutionResult,
    CommandExecutionStatus,
    DeviceCommand,
)

NATIVE_SETPOINTS_UNCHANGED = "native_setpoints_unchanged"


def confirmed_mode_change_timestamp(
    *,
    previous_mode: str | None,
    confirmed_mode: str | None,
    result: CommandExecutionResult,
    timestamp: str,
) -> str | None:
    """Start mode cooldown only after a device accepted the direction change."""

    if (
        previous_mode in ("input", "output")
        and confirmed_mode in ("input", "output")
        and previous_mode != confirmed_mode
        and result.status in (
            CommandExecutionStatus.APPLIED,
            CommandExecutionStatus.SKIPPED,
        )
        and (
            result.status is CommandExecutionStatus.APPLIED
            or result.reason == NATIVE_SETPOINTS_UNCHANGED
            or result.reason == "group_control_active"
        )
    ):
        return timestamp
    return None


def group_idle_output_confirmed(
    discharge_w_by_device: Mapping[str, float | None],
) -> bool:
    """Require a fresh zero-flow measurement for every group member."""

    return bool(discharge_w_by_device) and all(
        value is not None and value <= 25.0
        for value in discharge_w_by_device.values()
    )


def confirmed_group_target_state_updates(
    signed_targets: Mapping[str, float],
) -> dict[str, object]:
    """Adopt all successfully executed group targets as the regulator baseline.

    Positive targets charge and negative targets discharge. Call this only
    after every member command was applied or confirmed unchanged.
    """

    charge_w = sum(max(0.0, value) for value in signed_targets.values())
    discharge_w = sum(max(0.0, -value) for value in signed_targets.values())
    return {
        "last_set_mode": "input" if charge_w > 0 else "output",
        "last_set_input_w": round(charge_w),
        "last_set_output_w": round(discharge_w),
    }


def confirmed_command_state_updates(
    command: DeviceCommand,
    result: CommandExecutionResult,
    *,
    current_last_set_input_w: object | None = None,
    current_last_set_output_w: object | None = None,
) -> dict[str, object]:
    """Return cache updates for a written or freshly confirmed active side.

    Home Assistant entity writers update this cache themselves. Native
    backends bypass those writers, so their successful feedback must advance
    the same regulator state explicitly.  After a restart, the requested
    setpoint can already match fresh native device state; that no-write result
    can seed a missing regulation baseline. Once a baseline exists, however,
    a skipped command must not replace the last value actually sent to the
    device with a new request that was only within the write tolerance.
    """

    applied = result.status is CommandExecutionStatus.APPLIED
    confirmed_unchanged = bool(
        result.status is CommandExecutionStatus.SKIPPED
        and result.reason == NATIVE_SETPOINTS_UNCHANGED
    )
    if not applied and not confirmed_unchanged:
        return {}

    if command.ac_mode == "input" and (
        result.input_written
        or (confirmed_unchanged and current_last_set_input_w is None)
    ):
        value = int(round(max(0.0, float(command.input_limit_w or 0.0))))
        updates: dict[str, object] = {
            "last_set_mode": "input",
            "last_set_input_w": value,
            "last_set_output_w": 0,
        }
        if applied:
            updates["input_write_last_success_w"] = value
        return updates

    if command.ac_mode == "output" and (
        result.output_written
        or (confirmed_unchanged and current_last_set_output_w is None)
    ):
        value = int(round(max(0.0, float(command.output_limit_w or 0.0))))
        updates = {
            "last_set_mode": "output",
            "last_set_input_w": 0,
            "last_set_output_w": value,
        }
        if applied:
            updates["output_write_last_success_w"] = value
        return updates

    if result.mode_written:
        return {"last_set_mode": str(command.ac_mode)}

    return {}
