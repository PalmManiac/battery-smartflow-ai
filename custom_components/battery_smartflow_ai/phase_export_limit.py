"""Optional per-phase export limit enforced as a discharge cap.

Some installations connect the battery inverter to a single phase. A
net-metering meter only sees the sum of all phases, so with heavy loads on
the other phases the battery phase may export far more than allowed (e.g.
800 W for plug-in systems) while the total grid power is still around 0 W.

All measurements (grid import/export, PV surplus, house load) stay real. The
limit is enforced only on the device command: the output limit is capped to

    cap = base_output + (allowed_export - measured_phase_export)

with ``allowed_export = limit - buffer`` and ``base_output`` the last commanded
output (or the measured output, once the command has settled). Applied every cycle this converges
like an integral controller: as long as the battery phase exports less than
``allowed_export`` the cap stays above the requested output and nothing
changes; above that, the output is reduced by the excess. Because the cap is
applied as the last step before the command, it holds in every operating
mode (automatic, manual, planned, constant discharge).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

LIMITED_PHASES = ("l1", "l2", "l3")
DEFAULT_LIMIT_W = 800.0
DEFAULT_BUFFER_W = 100.0
DEFAULT_FALLBACK_OUTPUT_W = 800.0
PHASE_EXPORT_CIRCUIT_PREFIX = "__phase_export_limit_"
# A phase reading whose value has not changed for this long is treated like
# a missing one. The age must be counted from the last value change: some
# integrations write the last known value again while the device is offline
# (field test: Shelly Pro 3EM, about once a minute, 83 s until unavailable),
# so "last reported" never gets old. A live power reading changes every few
# seconds; a meter that is really constant for this long only loses the
# calculated headroom and gets the fixed fallback cap instead.
# The Shelly Pro 3EM repeats an unchanged value after about 30 s (23.5 h of
# recorder data: gaps pile up at 29.98 to 30.04 s, none above 30.5 s), so
# the limit needs a margin above that.
PHASE_SENSOR_MAX_AGE_S = 45.0
# After a command change the phase meter shows the new output only once the
# device has ramped and the meter has reported. During this time the actual
# output lies somewhere between the commands of that window.
PHASE_EXPORT_SETTLE_S = 12.0
PHASE_EXPORT_SETTLE_TOLERANCE_W = 10.0
# A just-polled device output can arrive slightly after the phase meter's
# value-change timestamp. Treat close timestamps as one observation window;
# wider gaps leave the existing conservative command range in place.
PHASE_EXPORT_FEEDBACK_AFTER_PHASE_MAX_S = 0.4


def phase_reading_is_stale(age_s: Any, max_age_s: Any = PHASE_SENSOR_MAX_AGE_S) -> bool:
    """Return True if a phase reading is too old to be trusted.

    An unknown age (``None``) is not stale: the reading is then judged by its
    value alone.
    """

    age = _finite(age_s)
    limit = _finite(max_age_s)
    return age is not None and limit is not None and limit > 0 and age > limit


# The phase can never export more than the battery and the configured PV
# sources deliver together. A reading beyond that (plus this margin) for
# longer than the hold time points to an inverted sensor or to a PV source
# on the phase that is not configured.
PHASE_EXPORT_IMPLAUSIBLE_MARGIN_W = 150.0
PHASE_EXPORT_IMPLAUSIBLE_AFTER_S = 60.0

PHASE_EXPORT_ERROR_UNIT = "phase_export_limit_unit"
PHASE_EXPORT_ERROR_BUFFER = "phase_export_limit_buffer"
PHASE_EXPORT_ERROR_GRID_SENSOR = "phase_export_limit_is_grid_sensor"


def power_to_watts(value: Any, unit: Any = None) -> float | None:
    """Return a power reading in W, or ``None`` if it cannot be used.

    Sensors without a unit are taken as W. ``kW`` is converted. Any other
    unit makes the reading invalid, so the limit falls back instead of
    silently comparing e.g. 1.2 (kW) against 800 W.
    """

    number = _finite(value)
    if number is None:
        return None
    text = str(unit or "").strip()
    if text in ("", "W"):
        return number
    if text == "kW":
        return number * 1000.0
    return None


def phase_export_limit_input_error(
    *,
    power_entity: Any,
    limit_w: Any,
    buffer_w: Any,
    grid_entities: Sequence[Any] = (),
    unit: Any = None,
) -> str | None:
    """Return an error code for an unusable limit configuration.

    ``unit`` is the unit of the phase sensor if it is known. A limit of 0
    disables the feature and is not checked further.
    """

    entity_id = str(power_entity or "").strip()
    limit = _finite(limit_w)
    if not entity_id or limit is None or limit <= 0.0:
        return None
    if entity_id in {str(item).strip() for item in grid_entities if item}:
        return PHASE_EXPORT_ERROR_GRID_SENSOR
    if str(unit or "").strip() not in ("", "W", "kW"):
        return PHASE_EXPORT_ERROR_UNIT
    buffer = _finite(buffer_w)
    if buffer is not None and buffer >= limit:
        return PHASE_EXPORT_ERROR_BUFFER
    return None


class PhaseExportPlausibility:
    """Detect a phase reading that cannot be right.

    ``observe`` returns True once the phase has exported more than the
    battery output plus the configured PV power (plus a margin) without
    interruption for ``after_s`` seconds. With the sign convention of this
    integration (positive = import) that is physically impossible, so the
    sensor is most likely inverted or another PV source feeds the phase.
    """

    def __init__(
        self,
        margin_w: float = PHASE_EXPORT_IMPLAUSIBLE_MARGIN_W,
        after_s: float = PHASE_EXPORT_IMPLAUSIBLE_AFTER_S,
    ) -> None:
        self._margin_w = max(0.0, float(margin_w))
        self._after_s = max(0.0, float(after_s))
        self._since_s: float | None = None

    def observe(
        self, now_s: Any, phase_power_w: Any, output_w: Any, pv_power_w: Any = None
    ) -> bool:
        now = _finite(now_s)
        phase = _finite(phase_power_w)
        if now is None or phase is None:
            self._since_s = None
            return False
        possible = (
            max(0.0, _finite(output_w) or 0.0)
            + max(0.0, _finite(pv_power_w) or 0.0)
            + self._margin_w
        )
        if -phase <= possible:
            self._since_s = None
            return False
        if self._since_s is None or now < self._since_s:
            self._since_s = now
        return now - self._since_s >= self._after_s


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def allowed_phase_export_w(limit_w: Any, buffer_w: Any = 0.0) -> float | None:
    """Return ``limit - buffer`` (>= 0) or ``None`` when the limit is disabled."""

    limit = _finite(limit_w)
    if limit is None or limit <= 0.0:
        return None
    buffer = max(0.0, _finite(buffer_w) or 0.0)
    return max(0.0, limit - buffer)


def compute_phase_export_cap_w(
    *,
    phase_power_w: Any,
    last_output_w: Any,
    limit_w: Any,
    buffer_w: Any = 0.0,
    fallback_output_w: Any = 800.0,
    measured_output_w: Any = None,
    phase_pv_power_w: Any = None,
    phase_pv_valid: bool = True,
    recent_output_range_w: Sequence[Any] | None = None,
) -> float | None:
    """Return the maximum output limit for this cycle, or ``None`` if disabled.

    ``phase_power_w`` is the signed power of the battery phase
    (positive = import, negative = export). If the phase reading is invalid,
    no calculation is done and the output is capped to the user-defined
    ``fallback_output_w`` (default 800 W) minus ``phase_pv_power_w``, the
    summed power of other PV sources on the same phase (if configured). A
    fixed output alone cannot keep the export limit while other PV exports
    on that phase. If one of those PV sensors has no valid value either
    (``phase_pv_valid`` is False), the export cannot be bounded and the
    output is capped to 0 W.

    ``measured_output_w`` is the optional measured output of the device or
    group. If given, the lower of commanded and measured output is the base,
    so headroom is not overstated while the device delivers less than
    commanded (SoC or PV limits). Device telemetry is usually slower than the
    phase meter, so callers must pass it only once the command has settled
    (see ``PhaseExportCommandTracker``); otherwise the cap would collapse
    during ramp-up.

    ``recent_output_range_w`` is the optional ``(lowest, highest)`` commanded
    output of the settle window (see ``PhaseExportCommandHistory``). While
    the two differ, the phase reading may still show an older command, so
    the real output is only known to lie in that range. The cap then follows
    the certain part only: the output may rise up to the cap of the lowest
    command (never above the limit), is reduced to the cap of the highest
    command (certainly required) and is otherwise held until the reading has
    caught up. Without this, a meter that lags by two or more cycles makes
    the cap oscillate around the limit.
    """

    allowed = allowed_phase_export_w(limit_w, buffer_w)
    if allowed is None:
        return None
    phase = _finite(phase_power_w)
    if phase is None:
        if not phase_pv_valid:
            return 0.0
        fallback = _finite(fallback_output_w)
        other_pv = max(0.0, _finite(phase_pv_power_w) or 0.0)
        return max(0.0, (fallback if fallback is not None else 800.0) - other_pv)
    base_output = max(0.0, _finite(last_output_w) or 0.0)
    # phase < 0 is export; headroom = allowed - export = allowed + phase.
    headroom = allowed + phase
    output_range = _output_range(recent_output_range_w, base_output)
    if output_range is not None:
        low_cap = max(0.0, output_range[0] + headroom)
        high_cap = max(0.0, output_range[1] + headroom)
        if base_output <= low_cap:
            return low_cap
        if base_output > high_cap:
            return high_cap
        return base_output
    measured = _finite(measured_output_w)
    if measured is not None:
        base_output = min(base_output, max(0.0, measured))
    return max(0.0, base_output + headroom)


def _output_range(value: Any, last_output_w: float) -> tuple[float, float] | None:
    """Return ``(low, high)`` if the recent commands are not settled yet."""

    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return None
    if len(value) != 2:
        return None
    low = _finite(value[0])
    high = _finite(value[1])
    if low is None or high is None:
        return None
    low = max(0.0, min(low, high, last_output_w))
    high = max(0.0, high, last_output_w)
    if high - low <= PHASE_EXPORT_SETTLE_TOLERANCE_W:
        return None
    return low, high


class PhaseExportCommandHistory:
    """Remember the commanded outputs of the settle window.

    ``observe`` is called once per cycle with the last commanded output. It
    returns the lowest and highest command that was in effect during the
    last ``settle_s`` seconds (plus the age of the phase reading), including
    the command that was active when the window started.
    """

    def __init__(self, settle_s: float = PHASE_EXPORT_SETTLE_S) -> None:
        self._settle_s = max(0.0, float(settle_s))
        self._entries: list[tuple[float, float]] = []

    def observe(
        self, now_s: Any, commanded_output_w: Any, reading_age_s: Any = None,
        *, measured_output_w: Any = None, measured_at: Any = None,
        phase_reading_at: Any = None, phase_command_at: Any = None,
        now_utc: Any = None,
        max_feedback_after_phase_s: Any = 0.0,
    ) -> tuple[float, float] | None:
        now = _finite(now_s)
        commanded = _finite(commanded_output_w)
        if now is None or commanded is None:
            self._entries = []
            return None
        commanded = max(0.0, commanded)
        if self._entries and now < self._entries[-1][0]:
            # Clock went backwards (restart): start over.
            self._entries = []
        if not self._entries:
            # Unknown past: treat the first command as long established.
            self._entries.append((now - self._settle_s - PHASE_SENSOR_MAX_AGE_S, commanded))
        elif commanded != self._entries[-1][1]:
            self._entries.append((now, commanded))
        # A fresh phase reading taken after fresh device feedback can no
        # longer contain the output preceding this command. Do not retain
        # that older output merely because the fixed window has not elapsed.
        measured = _finite(measured_output_w)
        try:
            feedback_age = (now_utc - measured_at).total_seconds()
            feedback_phase_skew = (
                measured_at - phase_reading_at
            ).total_seconds()
            allowed_feedback_skew = max(
                0.0,
                _finite(max_feedback_after_phase_s) or 0.0,
            )
            # A delayed poll can confirm the command when the phase meter's
            # own changed reading was recorded after that command was sent.
            phase_reading_after_command = bool(
                phase_command_at is not None
                and phase_reading_at >= phase_command_at
                and measured_at >= phase_command_at
            )
            confirmed = (
                measured is not None
                and abs(measured - commanded) <= 80.0
                and 0 <= feedback_age <= PHASE_SENSOR_MAX_AGE_S
                and (
                    feedback_phase_skew <= allowed_feedback_skew
                    or phase_reading_after_command
                )
                and phase_reading_at <= now_utc
                and measured_at <= now_utc
                and now - feedback_age >= self._entries[-1][0]
            )
        except (TypeError, AttributeError):
            confirmed = False
        if confirmed:
            self._entries = [self._entries[-1]]
            return commanded, commanded
        age = min(PHASE_SENSOR_MAX_AGE_S, max(0.0, _finite(reading_age_s) or 0.0))
        window_start = now - self._settle_s - age
        # Keep the command that was active at the window start and all later.
        first = 0
        for index, (changed_at, _) in enumerate(self._entries):
            if changed_at <= window_start:
                first = index
        del self._entries[:first]
        values = [value for _, value in self._entries]
        return min(values), max(values)


# A phase meter update that shows the limit being exceeded may start a control
# cycle right away instead of waiting for the next regular one. This is the
# shortest time between two such cycles; it must cover the time the device
# needs to follow a command, so one violation is not answered twice.
PHASE_EXPORT_URGENT_MIN_INTERVAL_S = 5.0
# Inside that interval a reading still starts a cycle when the export has
# grown by more than this since the reading that started the last one. A
# device that follows its command lowers the export, so growth means a
# further load step (or a first reading that caught the drop only in part).
PHASE_EXPORT_URGENT_REGROWTH_W = 200.0


def phase_export_exceeds_limit(phase_power_w: Any, limit_w: Any) -> bool:
    """Return whether a phase reading exports more than the configured limit.

    Compares against the limit itself, not ``limit - buffer``: regular
    operation settles at ``limit - buffer`` and must not count as urgent.
    """

    limit = _finite(limit_w)
    if limit is None or limit <= 0.0:
        return False
    try:
        phase = _finite(float(phase_power_w))
    except (TypeError, ValueError):
        return False
    return phase is not None and -phase > limit


class PhaseExportUrgentTrigger:
    """Decide whether a phase meter update should start a cycle right away.

    The regular cycle and the coalesced grid refresh can take several seconds
    to act on a load drop; until then the device keeps feeding the phase.
    Only readings above the limit while the device is commanded to deliver
    power qualify, and at most one cycle per ``min_interval_s`` is started
    for the same violation. A reading whose export has grown by more than
    ``regrowth_w`` since the last started cycle is a new violation and is
    not delayed. ``retry_after_s`` tells the caller when a reading that was
    only rejected by the interval may be looked at again.
    """

    def __init__(
        self,
        min_interval_s: float = PHASE_EXPORT_URGENT_MIN_INTERVAL_S,
        regrowth_w: float = PHASE_EXPORT_URGENT_REGROWTH_W,
    ) -> None:
        self._min_interval_s = max(0.0, float(min_interval_s))
        self._regrowth_w = max(0.0, float(regrowth_w))
        self._last_s: float | None = None
        self._last_export_w: float | None = None
        self.retry_after_s: float | None = None

    def should_refresh(
        self,
        *,
        now_s: Any,
        phase_power_w: Any,
        limit_w: Any,
        last_output_w: Any,
    ) -> bool:
        self.retry_after_s = None
        now = _finite(now_s)
        if now is None:
            return False
        if (_finite(last_output_w) or 0.0) <= 0.0:
            # Nothing to reduce: the export is not caused by this device.
            return False
        if not phase_export_exceeds_limit(phase_power_w, limit_w):
            return False
        export_w = -float(phase_power_w)
        if (
            self._last_s is not None
            and 0.0 <= now - self._last_s < self._min_interval_s
            and (
                self._last_export_w is None
                or export_w - self._last_export_w <= self._regrowth_w
            )
        ):
            # Same violation: wait, but let the caller come back once the
            # interval is over. A meter that only reports changes sends
            # nothing further while the export stays where it is.
            self.retry_after_s = self._min_interval_s - (now - self._last_s)
            return False
        self._last_s = now
        self._last_export_w = export_w
        return True


class PhaseExportReadingGuard:
    """Remember the cap that was calculated from the current phase reading.

    ``previous_cap`` returns that cap while the reading is still the same one
    (same change timestamp), otherwise ``None``. ``record`` stores the result
    of this cycle; a cycle without a valid reading clears the memory.
    """

    def __init__(self) -> None:
        self._reading_id: Any = None
        self._cap_w: float | None = None

    def previous_cap(self, reading_id: Any) -> float | None:
        if reading_id is None or reading_id != self._reading_id:
            return None
        return self._cap_w

    def record(self, reading_id: Any, cap_w: Any, valid: bool = True) -> None:
        cap = _finite(cap_w)
        if not valid or reading_id is None or cap is None:
            self._reading_id = None
            self._cap_w = None
            return
        self._reading_id = reading_id
        self._cap_w = cap


def repeated_phase_export_hold_w(
    *,
    same_phase_reading: bool,
    same_control_reading: bool,
    phase_cap_w: Any,
    previous_output_w: Any,
    proposed_output_w: Any,
    maximum_output_w: Any,
    requested_output_w: Any,
    reason: str,
) -> float | None:
    """Hold a phase-limited output against a duplicate export correction.

    Only the technical export correction is eligible. A new measurement,
    lower safety ceiling or lower strategic request must still be respected.
    """
    cap = _finite(phase_cap_w)
    previous = _finite(previous_output_w)
    proposed = _finite(proposed_output_w)
    maximum = _finite(maximum_output_w)
    requested = _finite(requested_output_w)
    if (
        not same_phase_reading or not same_control_reading
        or cap is None or previous is None or proposed is None or maximum is None
        or not reason.startswith(("output_decrease_to_avoid_export",
                                  "output_fast_decrease_to_avoid_export"))
        or previous <= 0 or abs(previous - cap) > 1.0 or proposed >= previous
    ):
        return None
    hold = min(previous, max(0.0, cap), max(0.0, maximum))
    if requested is not None and requested > 0:
        hold = min(hold, requested + 80.0)
    return hold if hold > proposed else None


class PhaseExportCommandTracker:
    """Tell whether the commanded output has been stable long enough.

    Measured device output may only be trusted as the base of the cap after
    the command stayed unchanged for ``settle_cycles`` consecutive cycles.
    """

    def __init__(self, settle_cycles: int = 2, tolerance_w: float = 10.0) -> None:
        self._settle_cycles = max(1, int(settle_cycles))
        self._tolerance_w = max(0.0, float(tolerance_w))
        self._previous_w: float | None = None
        self._stable_cycles = 0

    def observe(self, commanded_output_w: Any) -> bool:
        """Record this cycle's last command; return True when settled."""

        commanded = _finite(commanded_output_w)
        if commanded is None:
            self._previous_w = None
            self._stable_cycles = 0
            return False
        if (
            self._previous_w is not None
            and abs(commanded - self._previous_w) <= self._tolerance_w
        ):
            self._stable_cycles += 1
        else:
            self._stable_cycles = 0
        self._previous_w = commanded
        return self._stable_cycles >= self._settle_cycles


PHASE_EXPORT_STATE_DISABLED = "disabled"
PHASE_EXPORT_STATE_OK = "ok"
PHASE_EXPORT_STATE_LIMITING = "limiting"
PHASE_EXPORT_STATE_FALLBACK = "fallback"


def build_phase_export_status(
    *,
    entity_id: str | None,
    phase_power_w: Any,
    limit_w: Any,
    buffer_w: Any,
    fallback_output_w: Any,
    cap_w: float | None,
    requested_max_output_w: Any,
    measured_output_used: bool = False,
    phase_pv_power_w: Any = None,
    phase: str | None = None,
    phase_pv_valid: bool = True,
) -> dict[str, Any]:
    """Return a diagnostics record for sensors, the portal and debug exports."""

    power = _finite(phase_power_w)
    requested = _finite(requested_max_output_w)
    if not entity_id or cap_w is None:
        state = PHASE_EXPORT_STATE_DISABLED
    elif power is None:
        state = PHASE_EXPORT_STATE_FALLBACK
    elif requested is not None and cap_w < requested:
        state = PHASE_EXPORT_STATE_LIMITING
    else:
        state = PHASE_EXPORT_STATE_OK
    return {
        "state": state,
        "phase": phase,
        "entity_id": entity_id or None,
        "limit_w": _finite(limit_w),
        "buffer_w": _finite(buffer_w),
        "fallback_output_w": _finite(fallback_output_w),
        "phase_pv_power_w": _finite(phase_pv_power_w),
        "phase_pv_valid": bool(phase_pv_valid),
        "phase_power_w": power,
        "phase_export_w": None if power is None else max(0.0, -power),
        "cap_w": None if cap_w is None else round(float(cap_w), 1),
        "measured_output_used": bool(measured_output_used),
    }


def normalize_phase_export_limits(value: Any) -> list[dict[str, Any]]:
    """Validate the per-phase export limits stored on an EnergyScope.

    Each record binds one physical phase to its measurement point (a signed
    phase power sensor) and its limit. Only one record per phase is allowed.
    """

    if value in (None, ""):
        return []
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise TypeError("phase_export_limits must be a list")
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, Mapping):
            raise TypeError("Each phase export limit must be a mapping")
        phase = str(raw.get("phase") or "").strip().lower()
        if phase not in LIMITED_PHASES:
            raise ValueError("invalid_phase_export_limit_phase")
        if phase in seen:
            raise ValueError("duplicate_phase_export_limit")
        entity_id = str(raw.get("power_entity") or "").strip()
        if not entity_id:
            raise ValueError("phase_export_limit_sensor_required")

        def _number(key: str, default: float, record: Mapping[str, Any] = raw) -> float:
            raw_value = record.get(key)
            if raw_value in (None, ""):
                return default
            number = _finite(raw_value)
            if number is None or isinstance(raw_value, bool) or number < 0:
                raise ValueError("invalid_phase_export_limit_value")
            return number

        raw_pv = raw.get("pv_entities") or ()
        if isinstance(raw_pv, str):
            raw_pv = (raw_pv,)
        if not isinstance(raw_pv, Sequence):
            raise TypeError("pv_entities must be a list")
        pv_entities = list(
            dict.fromkeys(
                str(item).strip()
                for item in raw_pv
                if isinstance(item, str) and item.strip()
            )
        )
        if entity_id in pv_entities:
            raise ValueError("phase_export_limit_sensor_conflict")
        seen.add(phase)
        result.append(
            {
                "phase": phase,
                "power_entity": entity_id,
                "limit_w": _number("limit_w", DEFAULT_LIMIT_W),
                "buffer_w": _number("buffer_w", DEFAULT_BUFFER_W),
                "fallback_output_w": _number(
                    "fallback_output_w", DEFAULT_FALLBACK_OUTPUT_W
                ),
                "pv_entities": pv_entities,
            }
        )
    result.sort(key=lambda item: item["phase"])
    return result


def device_phases(
    topology: Mapping[str, Any] | None, device_id: str
) -> set[str]:
    """Return the phases of the grid circuits a device feeds into."""

    if not isinstance(topology, Mapping):
        return set()
    circuits = topology.get("circuits", {})
    phases: set[str] = set()
    for connection in topology.get("connections", ()) or ():
        if (
            not isinstance(connection, Mapping)
            or connection.get("device_id") != device_id
            or connection.get("kind") != "grid"
        ):
            continue
        circuit = (
            circuits.get(connection.get("circuit_id"))
            if isinstance(circuits, Mapping)
            else None
        )
        phase = (
            str(circuit.get("phase") or "").lower()
            if isinstance(circuit, Mapping)
            else ""
        )
        if phase in LIMITED_PHASES:
            phases.add(phase)
    return phases


def phase_assignment_unknown(
    topology: Mapping[str, Any] | None, device_id: str
) -> bool:
    """Return true if any grid connection cannot be assigned to a phase."""
    if not isinstance(topology, Mapping):
        return True
    circuits = topology.get("circuits") or {}
    if not isinstance(circuits, Mapping):
        return True
    connections = [
        connection
        for connection in topology.get("connections", ()) or ()
        if isinstance(connection, Mapping)
        and connection.get("device_id") == device_id
        and connection.get("kind") == "grid"
    ]
    for connection in connections:
        circuit = circuits.get(connection.get("circuit_id"))
        if (
            not isinstance(circuit, Mapping)
            or str(circuit.get("phase") or "").lower() not in LIMITED_PHASES
        ):
            return True
    return not connections


def active_phase_export_limits(limits: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Return only limits that are enabled by a positive watt value."""
    return [limit for limit in limits if (_finite(limit.get("limit_w")) or 0.0) > 0.0]


def phase_assignment_status(device_id: str) -> dict[str, Any]:
    """Describe a conservative discharge stop for an unassigned device."""
    return {
        **build_phase_export_status(
            entity_id=None, phase_power_w=None, limit_w=None, buffer_w=None,
            fallback_output_w=None, cap_w=0.0, requested_max_output_w=None,
        ),
        "state": PHASE_EXPORT_STATE_FALLBACK,
        "reason": "phase_assignment_unknown",
        "device_ids": [device_id],
    }


def topology_with_phase_export_caps(
    topology: Mapping[str, Any], caps_by_phase: Mapping[str, float]
) -> dict[str, Any]:
    """Return a topology copy in which each capped phase is one shared circuit.

    The topmost circuits of a capped phase (those whose parent is not on the
    same phase) get a synthetic parent circuit whose power limit is the phase
    cap. The group allocator already enforces upstream circuit limits on the
    combined allocation, so several batteries on one phase share the export
    headroom instead of each using it fully. Use this for discharge only.
    """

    circuits = {
        circuit_id: dict(circuit)
        for circuit_id, circuit in (topology.get("circuits") or {}).items()
        if isinstance(circuit, Mapping)
    }

    def _phase(circuit_id: Any) -> str:
        circuit = circuits.get(circuit_id)
        return str(circuit.get("phase") or "").lower() if circuit else ""

    for phase, cap_w in caps_by_phase.items():
        cap = _finite(cap_w)
        if phase not in LIMITED_PHASES or cap is None:
            continue
        tops = [
            circuit_id
            for circuit_id, circuit in list(circuits.items())
            if _phase(circuit_id) == phase
            and _phase(circuit.get("parent_circuit_id")) != phase
        ]
        if not tops:
            continue
        parents = {circuits[circuit_id].get("parent_circuit_id") for circuit_id in tops}
        # One shared circuit if all branches join the same upstream circuit.
        # Otherwise split the cap evenly so headroom is never counted twice.
        shared = len(parents) == 1
        for index, circuit_id in enumerate(tops):
            synthetic_id = (
                f"{PHASE_EXPORT_CIRCUIT_PREFIX}{phase}__"
                if shared
                else f"{PHASE_EXPORT_CIRCUIT_PREFIX}{phase}_{index}__"
            )
            circuits[synthetic_id] = {
                "name": f"Phase export limit {phase.upper()}",
                "phase": phase,
                "max_current_a": None,
                # The allocator ignores non-positive limits, so a fully used
                # headroom is expressed as a negligible positive cap.
                "max_power_w": max(
                    0.001, cap if shared else cap / len(tops)
                ),
                "parent_circuit_id": circuits[circuit_id].get("parent_circuit_id"),
            }
            circuits[circuit_id]["parent_circuit_id"] = synthetic_id
    return {**topology, "circuits": circuits}


def evaluate_phase_export_limit(
    config: Mapping[str, Any],
    *,
    phase_power_w: Any,
    last_output_w: Any,
    measured_output_w: Any = None,
    phase_pv_power_w: Any = None,
    phase_pv_valid: bool = True,
    requested_max_output_w: Any = None,
    phase_power_age_s: Any = None,
    recent_output_range_w: Sequence[Any] | None = None,
    same_reading_cap_w: Any = None,
) -> tuple[float | None, dict[str, Any]]:
    """Return ``(cap_w, status)`` for one configured phase limit record.

    A stale phase reading (``phase_power_age_s`` above
    ``PHASE_SENSOR_MAX_AGE_S``) is handled like a missing one: the frozen
    value must not be used to calculate headroom.

    ``same_reading_cap_w`` is the cap of the previous cycle if that cycle
    already used this very reading (see ``PhaseExportReadingGuard``). The
    reading then says nothing about the output commanded since, so the cap
    must not rise: otherwise a frozen reading lets the cap follow the command
    upwards cycle by cycle.
    """

    stale = phase_reading_is_stale(phase_power_age_s)
    if stale:
        phase_power_w = None

    settling = (
        _finite(phase_power_w) is not None
        and _output_range(
            recent_output_range_w, max(0.0, _finite(last_output_w) or 0.0)
        )
        is not None
    )
    cap_w = compute_phase_export_cap_w(
        phase_power_w=phase_power_w,
        last_output_w=last_output_w,
        limit_w=config.get("limit_w"),
        buffer_w=config.get("buffer_w"),
        fallback_output_w=config.get("fallback_output_w"),
        measured_output_w=measured_output_w,
        phase_pv_power_w=phase_pv_power_w,
        phase_pv_valid=phase_pv_valid,
        recent_output_range_w=recent_output_range_w,
    )
    held_cap = _finite(same_reading_cap_w)
    held = bool(
        cap_w is not None
        and held_cap is not None
        and _finite(phase_power_w) is not None
        and cap_w > max(0.0, held_cap)
    )
    if held:
        cap_w = max(0.0, held_cap)
    status = build_phase_export_status(
        entity_id=config.get("power_entity"),
        phase_power_w=phase_power_w,
        limit_w=config.get("limit_w"),
        buffer_w=config.get("buffer_w"),
        fallback_output_w=config.get("fallback_output_w"),
        cap_w=cap_w,
        requested_max_output_w=requested_max_output_w,
        measured_output_used=_finite(measured_output_w) is not None
        and not settling,
        phase_pv_power_w=phase_pv_power_w,
        phase=config.get("phase"),
        phase_pv_valid=phase_pv_valid,
    )
    status["settling"] = settling
    status["held_for_new_reading"] = held
    status["phase_sensor_stale"] = stale
    age = _finite(phase_power_age_s)
    status["phase_power_age_s"] = None if age is None else round(age, 1)
    return cap_w, status


def select_phase_limits_for_device(
    limits: Sequence[Mapping[str, Any]], phases: set[str]
) -> list[Mapping[str, Any]]:
    """Return the limit records that apply to a device on ``phases``.

    Without a known phase (no electrical topology) a single configured limit
    is applied; with several limits the phase must be known.
    """

    if phases:
        return [limit for limit in limits if limit.get("phase") in phases]
    return list(limits) if len(limits) == 1 else []


def resolve_phase_pv_power(
    values: Sequence[Any], *, sun_below_horizon: bool = False
) -> tuple[float, bool]:
    """Return ``(summed PV power, valid)`` for the other PV sensors of a phase.

    A PV sensor without a valid value is ambiguous: the inverter may sleep
    (0 W) or only its connection may be lost while it still exports. At
    night no PV can export, so such a sensor counts as 0 W. During the day
    the sum is reported as not valid, which stops the fallback output.
    """

    total = 0.0
    valid = True
    for value in values:
        number = _finite(value)
        if number is None:
            if not sun_below_horizon:
                valid = False
            continue
        total += max(0.0, number)
    return total, valid


# These strategies integrate discharge power from their previous request.
PHASE_EXPORT_INTEGRATED_INTENTS = frozenset(
    {"cover_deficit", "peak_discharge", "arbitrage_discharge", "manual_discharge"}
)


def phase_export_request_baseline_w(
    *, limiting: bool, intent: Any, request_w: Any, sent_w: Any
) -> float | None:
    """Align an integrated discharge request with a phase-limited command.

    While the phase cap is active, the strategy's request can keep integrating
    the same export correction even though the cap already reduced the output.
    Lift a lower request to the output actually sent so the next cycle starts
    from that command. Higher requests and other intents remain untouched.
    """

    request, sent = _finite(request_w), _finite(sent_w)
    if (
        not limiting
        or str(intent or "") not in PHASE_EXPORT_INTEGRATED_INTENTS
        or request is None
        or sent is None
        or sent <= request
    ):
        return None
    return sent


class PhaseExportFeedbackHold:
    """Avoid duplicate ordinary export reductions while a phase cap takes effect."""

    def __init__(self, settle_s: float = PHASE_EXPORT_SETTLE_S) -> None:
        self._settle_s = max(0.0, float(settle_s))
        self._pending: tuple[str, float, float, Any] | None = None

    def record(
        self, *, phase_key: str, now_s: float, sent_at: Any,
        previous_w: Any, sent_w: Any, cap_w: Any,
    ) -> None:
        previous, sent, cap = _finite(previous_w), _finite(sent_w), _finite(cap_w)
        if (
            not phase_key or previous is None or sent is None or cap is None
            or sent < 0 or previous <= sent + PHASE_EXPORT_SETTLE_TOLERANCE_W
            or sent > cap + PHASE_EXPORT_SETTLE_TOLERANCE_W
        ):
            return
        self._pending = (phase_key, float(now_s), sent, sent_at)

    def diagnostics(self, now_s: float) -> dict[str, Any]:
        if self._pending is None:
            return {}
        key, started, target, sent_at = self._pending
        return {
            "phase_key": key,
            "target_w": target,
            "age_seconds": round(max(0.0, now_s - started), 3),
            "sent_at": sent_at.isoformat() if hasattr(sent_at, "isoformat") else None,
        }

    def sent_at_for(self, phase_key: str) -> Any:
        """Return the active cap command timestamp for one phase, if any."""

        if self._pending is None or self._pending[0] != phase_key:
            return None
        return self._pending[3]

    def hold(
        self, *, phase_key: str | None, now_s: float, measured_w: Any,
        observed_at: Any, cap_w: Any, previous_w: Any, proposed_w: Any,
        maximum_w: Any, requested_w: Any, reason: str,
    ) -> float | None:
        if self._pending is None:
            return None
        key, started, target, sent_at = self._pending
        age = now_s - started
        measured = _finite(measured_w)
        try:
            reached = (
                measured is not None and observed_at is not None and sent_at is not None
                and observed_at >= sent_at
                and abs(measured - target) <= 80.0
            )
        except TypeError:
            reached = False
        previous, proposed = _finite(previous_w), _finite(proposed_w)
        cap, maximum = _finite(cap_w), _finite(maximum_w)
        if (
            phase_key != key or age < 0 or age > self._settle_s or reached
            or previous is None or abs(previous - target) > PHASE_EXPORT_SETTLE_TOLERANCE_W
        ):
            self._pending = None
            return None
        if (
            proposed is None or cap is None or maximum is None
            or not reason.startswith(("output_decrease_to_avoid_export",
                                      "output_fast_decrease_to_avoid_export"))
        ):
            return None
        # The requested value can already include the same grid correction.
        # The phase and hardware ceilings remain authoritative during the hold.
        held = min(target, max(0.0, cap), max(0.0, maximum))
        return held if held > proposed else None
