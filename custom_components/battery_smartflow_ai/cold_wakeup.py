"""Narrow, evidence-based cold-protection wakeup for the SF2400Pro."""

from __future__ import annotations

from datetime import datetime
import math
from typing import Any


MAX_DATA_AGE_SECONDS = 30.0
# The SF2400 Pro can keep reporting cold protection until its packs reach about
# 11 C. Permit a renewed wakeup while the device itself still reports the fault.
MAX_COLD_WAKEUP_PACK_TEMPERATURE_C = 12.0
INITIAL_50W_WAKEUP_MAX_SECONDS = 1800.0
MAX_50W_WAKEUP_SECONDS = 3600.0


def cold_wakeup_evidence(state: Any, *, now: datetime) -> bool:
    """Require fresh cold-protection telemetry before changing AC direction."""

    def value(measured: Any) -> Any | None:
        observed = getattr(measured, "observed_at", None)
        if not getattr(measured, "valid", False) or observed is None:
            return None
        age = (now - observed).total_seconds()
        if age < 0 or age > MAX_DATA_AGE_SECONDS:
            return None
        return measured.value

    if value(getattr(state, "protection_active", None)) is not True:
        return False
    if value(getattr(state, "heating_active", None)) is not False:
        return False
    if value(getattr(state, "mode", None)) != "discharge":
        return False
    pv_w = value(getattr(state, "pv_power_w", None))
    if pv_w is None or not 0 <= float(pv_w) <= 5:
        return False
    is_error = value(getattr(state, "diagnostics", {}).get("is_error"))
    if is_error != 1:
        return False
    packs = tuple(getattr(state, "packs", ()) or ())
    temperatures = [value(getattr(pack, "temperature_c", None)) for pack in packs]
    return bool(
        temperatures
        and all(temperature is not None for temperature in temperatures)
        and max(float(temperature) for temperature in temperatures)
        <= MAX_COLD_WAKEUP_PACK_TEMPERATURE_C
    )


def cold_wakeup_command(command: Any) -> bool:
    """Allow only the bounded experimental 0 W or explicit 50 W wakeup."""

    return bool(
        command.reason == "cold_protection_wakeup"
        and command.ac_mode == "input"
        and command.input_limit_w in (0, 50)
        and command.output_limit_w == 0
        and command.should_write_mode
        and command.should_write_input == (command.input_limit_w == 50)
        and not command.should_write_output
        and not command.should_write_min_soc
        and not command.should_write_max_soc
        and not command.should_write_offgrid_mode
    )


def cold_wakeup_stop_command(command: Any) -> bool:
    """A zero-power return to output mode may always stop a wakeup attempt."""

    return bool(
        command.reason == "cold_protection_wakeup_stop"
        and command.ac_mode == "output"
        and command.input_limit_w == 0
        and command.output_limit_w == 0
        and command.should_write_mode
        and not command.should_write_min_soc
        and not command.should_write_max_soc
        and not command.should_write_offgrid_mode
    )


def cold_wakeup_50w_should_stop(
    *, ac_input: Any, pv_input: Any, now: datetime,
    active_seconds: float, enabled: bool,
    heating_active: Any = None, protection_active: Any = None,
) -> bool:
    """Stop a 50 W wakeup on grid draw, lost telemetry or completed heating."""

    def recent_watts(measured: Any) -> float | None:
        observed = getattr(measured, "observed_at", None)
        if not getattr(measured, "valid", False) or observed is None:
            return None
        age = (now - observed).total_seconds()
        if age < 0 or age > MAX_DATA_AGE_SECONDS:
            return None
        try:
            watts = float(measured.value)
        except (TypeError, ValueError):
            return None
        return watts if math.isfinite(watts) else None

    grid_w = recent_watts(ac_input)
    pv_w = recent_watts(pv_input)

    def recent_flag(measured: Any) -> bool | None:
        observed = getattr(measured, "observed_at", None)
        if not getattr(measured, "valid", False) or observed is None:
            return None
        age = (now - observed).total_seconds()
        if age < 0 or age > MAX_DATA_AGE_SECONDS:
            return None
        value = getattr(measured, "value", None)
        return value if isinstance(value, bool) else None

    heating = recent_flag(heating_active)
    protection = recent_flag(protection_active)
    return bool(
        not enabled
        or grid_w is None
        or grid_w > 5
        or active_seconds >= MAX_50W_WAKEUP_SECONDS
        or (
            active_seconds >= INITIAL_50W_WAKEUP_MAX_SECONDS
            and not (
                heating is True
                and protection is True
                and pv_w is not None
                and pv_w > 5
            )
        )
        or (active_seconds >= 60 and (pv_w is None or pv_w <= 5))
    )
