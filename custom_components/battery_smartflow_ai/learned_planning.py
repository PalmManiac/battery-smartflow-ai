from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Literal

from homeassistant.util import dt as dt_util

from .const import DEFAULT_PEAK_FACTOR
from .forecast import ForecastSummary
from .market_price import MarketPrice, MarketPricePoint, planning_price_points
from .price_math import peak_threshold


LEARNED_STATUS_NOT_STARTED = "not_started"
LEARNED_STATUS_COLLECTING = "collecting"
LEARNED_STATUS_INSUFFICIENT_DATA = "insufficient_data"
LEARNED_STATUS_READY = "ready"
LEARNED_STATUS_ACTIVE = "active"

LEARNED_BLOCK_NOT_ENOUGH_DAYS = "not_enough_days"
LEARNED_BLOCK_NOT_ENOUGH_USABLE_DAYS = "not_enough_usable_days"
LEARNED_BLOCK_NIGHT_WINDOW_COVERAGE_TOO_LOW = "night_window_coverage_too_low"
LEARNED_BLOCK_MORNING_WINDOW_COVERAGE_TOO_LOW = "morning_window_coverage_too_low"
LEARNED_BLOCK_EVENING_WINDOW_COVERAGE_TOO_LOW = "evening_window_coverage_too_low"
LEARNED_BLOCK_DATA_QUALITY_TOO_LOW = "data_quality_too_low"

DEADLINE_REASON_BEFORE_PEAK_WINDOW = "before_peak_window"
DEADLINE_REASON_BEFORE_POOR_FORECAST_PERIOD = "before_poor_forecast_period"
DEADLINE_REASON_BEFORE_TYPICAL_MORNING_LOAD = "before_typical_morning_load"
DEADLINE_REASON_DEFAULT_OVERNIGHT_TARGET = "default_overnight_target"

LEARNED_MODE_DISABLED = "disabled"
LEARNED_MODE_COLLECTING = "collecting"
LEARNED_MODE_CLASSIC_FALLBACK = "classic_fallback"
LEARNED_MODE_READY = "ready"
LEARNED_MODE_WAIT = "wait"
LEARNED_MODE_CHARGE = "charge"

LEARNED_REASON_NOT_READY = "learned_charge_window_not_ready"
LEARNED_REASON_WAIT = "learned_charge_window_wait"
LEARNED_REASON_ACTIVE = "learned_charge_window_active"
LEARNED_REASON_LATEST_START_REACHED = "learned_charge_window_latest_start_reached"
LEARNED_REASON_NO_CHARGE_NEEDED = "learned_charge_window_no_charge_needed"
LEARNED_REASON_DEADLINE_TOO_CLOSE_START_NOW = "learned_charge_window_deadline_too_close_start_now"

SLOTS_PER_DAY = 96
SLOT_MINUTES = 15
ROLLING_DAYS = 14

MIN_HISTORY_DAYS = 7
MIN_USABLE_DAYS = 5
MIN_CORE_WINDOW_DAYS = 4
MIN_DATA_COVERAGE = 0.80

DEFAULT_FALLBACK_CHARGE_POWER_W = 1200.0
DEFAULT_PLANNING_CHARGE_EFFICIENCY = 0.90
MIN_EFFECTIVE_CHARGE_POWER_W = 100.0
MIN_ACTIONABLE_CHARGE_ENERGY_KWH = 0.05
MIN_ACTIONABLE_CHARGE_SOC_PERCENT = 2.0

MIN_LEARNED_CHARGE_POWER_SAMPLE_W = 300.0
MIN_LEARNED_CHARGE_POWER_SAMPLES = 4

LearningStatus = Literal[
    "not_started",
    "collecting",
    "insufficient_data",
    "ready",
    "active",
]

DeadlineReason = Literal[
    "before_peak_window",
    "before_poor_forecast_period",
    "before_typical_morning_load",
    "default_overnight_target",
]


@dataclass
class LearningSample:
    """One measured energy sample used by the learned planning model.

    energy_kwh should represent consumption/discharge energy assigned to the time range.
    The interval may span partial slots; the builder will distribute energy proportionally.
    """

    start: datetime
    end: datetime
    energy_kwh: float


@dataclass
class LearningChargePowerSample:
    """One measured charging power sample used to estimate realistic charge speed."""

    ts: datetime
    power_w: float
    commanded_power_w: float | None = None
    charge_cap_w: float | None = None
    

@dataclass
class LearnedSlotModel:
    """Median consumption model for one day with 96 15-minute slots."""

    slot_kwh: list[float] = field(default_factory=lambda: [0.0] * SLOTS_PER_DAY)
    slot_sample_count: list[int] = field(default_factory=lambda: [0] * SLOTS_PER_DAY)
    data_coverage: float = 0.0
    history_days: int = 0
    usable_days: int = 0
    night_window_days: int = 0
    morning_window_days: int = 0
    evening_window_days: int = 0


@dataclass
class LearningReadiness:
    status: LearningStatus = LEARNED_STATUS_NOT_STARTED
    blocking_reason: str | None = None
    history_days: int = 0
    usable_days: int = 0
    night_window_days: int = 0
    morning_window_days: int = 0
    evening_window_days: int = 0
    data_coverage: float = 0.0

    @property
    def ready(self) -> bool:
        return self.status in (LEARNED_STATUS_READY, LEARNED_STATUS_ACTIVE)


@dataclass
class LearnedChargePlan:
    """Computed learned charge plan.

    This object is still decision-neutral. The DecisionEngine can later decide
    whether it wants to wait, charge or fall back to classic planning.
    """

    status: LearningStatus = LEARNED_STATUS_NOT_STARTED
    mode: str = LEARNED_MODE_DISABLED
    blocking_reason: str | None = None

    expected_consumption_kwh: float = 0.0
    available_battery_energy_kwh: float = 0.0
    reserve_margin_kwh: float = 0.0
    forecast_adjustment_kwh: float = 0.0
    forecast_pv_credit_kwh: float = 0.0
    raw_required_charge_energy_kwh: float = 0.0
    required_charge_energy_kwh: float = 0.0
    minimum_actionable_charge_energy_kwh: float = 0.0
    max_chargeable_energy_kwh: float = 0.0
    planning_soc_pct: float | None = None

    effective_charge_power_w: float = 0.0
    requested_charge_power_w: float = 0.0
    effective_window_slots: int = 0
    effective_window_minutes: int = 0

    planning_deadline: datetime | None = None
    charge_coverage_end: datetime | None = None
    deadline_reason: str | None = None

    optimal_charge_start: datetime | None = None
    optimal_charge_end: datetime | None = None

    # Latest time at which charging may begin while the calculated amount of
    # energy can still be charged before the planning deadline.
    latest_charge_start: datetime | None = None

    # Maximum price contained in the selected learned charge window.
    # Dev5.6 uses this as the economic continuation boundary before latest start.
    acceptable_charge_price_per_kwh: float | None = None

    window_score: float | None = None

    decision_reason: str | None = None

    bell_weights: list[float] = field(default_factory=list)
    selected_prices: list[float] = field(default_factory=list)


@dataclass
class LearnedProfileDiagnostics:
    """Transparency values derived from the learned 96-slot load profile."""

    typical_daily_consumption_kwh: float = 0.0
    average_house_load_w: float = 0.0
    current_slot_consumption_kwh: float = 0.0
    current_slot_average_w: float = 0.0
    current_slot_index: int = 0
    

def _as_local(dt: datetime) -> datetime:
    return dt_util.as_local(dt)


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(float(minimum), min(float(value), float(maximum)))


def _slot_index(dt: datetime) -> int:
    local = _as_local(dt)
    return max(
        0,
        min(
            SLOTS_PER_DAY - 1,
            (local.hour * 60 + local.minute) // SLOT_MINUTES,
        ),
    )


def _slot_start_for_date(day: date, slot: int) -> datetime:
    slot = max(0, min(SLOTS_PER_DAY - 1, int(slot)))
    minutes = slot * SLOT_MINUTES
    base = datetime.combine(day, time(0, 0))
    local_tz = dt_util.get_default_time_zone()
    base = base.replace(tzinfo=local_tz)
    return base + timedelta(minutes=minutes)


def _date_range(start_day: date, end_day: date) -> list[date]:
    if end_day < start_day:
        return []

    out: list[date] = []
    cur = start_day
    while cur <= end_day:
        out.append(cur)
        cur += timedelta(days=1)
    return out


def _core_window_slots(start_hour: int, end_hour: int) -> range:
    start_slot = int((start_hour * 60) / SLOT_MINUTES)
    end_slot = int((end_hour * 60) / SLOT_MINUTES)
    return range(max(0, start_slot), min(SLOTS_PER_DAY, end_slot))


def _triangle_weights(slot_count: int) -> list[float]:
    """Return normalized symmetric triangle weights.

    Examples before normalization:
    3 -> [1, 2, 1]
    4 -> [1, 2, 2, 1]
    5 -> [1, 2, 3, 2, 1]
    """

    n = max(1, int(slot_count))

    if n == 1:
        return [1.0]

    raw: list[int] = []
    for idx in range(n):
        raw.append(min(idx + 1, n - idx))

    total = float(sum(raw))
    if total <= 0:
        return [1.0 / n] * n

    return [float(v) / total for v in raw]


def build_profile_diagnostics(
    model: LearnedSlotModel,
    now: datetime,
) -> LearnedProfileDiagnostics:
    """Build simple transparency values from the learned daily load profile."""

    if model is None or not model.slot_kwh:
        return LearnedProfileDiagnostics()

    typical_daily_kwh = max(0.0, float(sum(model.slot_kwh)))
    average_house_load_w = (typical_daily_kwh / 24.0) * 1000.0

    slot = _slot_index(now)
    current_slot_kwh = 0.0

    if 0 <= slot < len(model.slot_kwh):
        current_slot_kwh = max(0.0, float(model.slot_kwh[slot] or 0.0))

    current_slot_average_w = (
        current_slot_kwh / (SLOT_MINUTES / 60.0)
    ) * 1000.0

    return LearnedProfileDiagnostics(
        typical_daily_consumption_kwh=round(typical_daily_kwh, 3),
        average_house_load_w=round(average_house_load_w, 1),
        current_slot_consumption_kwh=round(current_slot_kwh, 3),
        current_slot_average_w=round(current_slot_average_w, 1),
        current_slot_index=int(slot),
    )
    

def _forecast_outlook(forecast: ForecastSummary | None) -> str:
    if forecast is None:
        return "unknown"
    return str(getattr(forecast, "pv_outlook", "unknown") or "unknown")


def build_slot_model(
    samples: list[LearningSample],
    now: datetime,
    rolling_days: int = ROLLING_DAYS,
) -> LearnedSlotModel:
    """Build a robust median 96-slot consumption model from raw samples."""

    now_local = _as_local(now)
    end_day = now_local.date()
    start_day = end_day - timedelta(days=max(1, int(rolling_days)) - 1)

    samples_by_slot: list[list[float]] = [[] for _ in range(SLOTS_PER_DAY)]
    day_slot_energy: dict[date, list[float]] = {
        day: [0.0] * SLOTS_PER_DAY for day in _date_range(start_day, end_day)
    }

    for sample in samples:
        if sample.energy_kwh <= 0:
            continue

        start = _as_local(sample.start)
        end = _as_local(sample.end)

        if end <= start:
            continue

        if end.date() < start_day or start.date() > end_day:
            continue

        total_seconds = max(1.0, (end - start).total_seconds())
        cur = start

        while cur < end:
            cur_day = cur.date()
            if cur_day < start_day or cur_day > end_day:
                next_cur = min(end, cur + timedelta(minutes=SLOT_MINUTES))
                cur = next_cur
                continue

            slot = _slot_index(cur)
            slot_start = _slot_start_for_date(cur_day, slot)
            slot_end = slot_start + timedelta(minutes=SLOT_MINUTES)
            overlap_end = min(end, slot_end)
            overlap_seconds = max(0.0, (overlap_end - cur).total_seconds())

            if overlap_seconds > 0:
                part_kwh = float(sample.energy_kwh) * (overlap_seconds / total_seconds)
                day_slot_energy[cur_day][slot] += part_kwh

            cur = overlap_end if overlap_end > cur else cur + timedelta(minutes=1)

    # Count only real history days with meaningful sample coverage.
    # This avoids a single learned slot at the beginning/end of the
    # rolling window making the history jump to 14 days.
    covered_slots_by_day = {
        day: sum(1 for v in slots if v > 0)
        for day, slots in day_slot_energy.items()
    }

    min_history_slots = max(1, int(math.ceil(SLOTS_PER_DAY * 0.10)))

    history_dates = {
        day
        for day, covered_slots in covered_slots_by_day.items()
        if covered_slots >= min_history_slots
    }

    history_days = len(history_dates)
    usable_days = 0

    night_window_days = 0
    morning_window_days = 0
    evening_window_days = 0

    night_slots = list(_core_window_slots(0, 6))
    morning_slots = list(_core_window_slots(6, 10))
    evening_slots = list(_core_window_slots(17, 22))

    covered_slots_total = 0
    possible_slots_total = max(1, history_days * SLOTS_PER_DAY)

    for day, slots in day_slot_energy.items():
        if day not in history_dates:
            continue

        covered_slots = covered_slots_by_day.get(day, 0)
        day_coverage = covered_slots / SLOTS_PER_DAY

        if day_coverage >= 0.50:
            usable_days += 1

        if any(slots[s] > 0 for s in night_slots):
            night_window_days += 1

        if any(slots[s] > 0 for s in morning_slots):
            morning_window_days += 1

        if any(slots[s] > 0 for s in evening_slots):
            evening_window_days += 1

        covered_slots_total += covered_slots

        for slot, value in enumerate(slots):
            if value > 0:
                samples_by_slot[slot].append(value)

    model_slots: list[float] = []
    slot_sample_count: list[int] = []

    for slot in range(SLOTS_PER_DAY):
        vals = samples_by_slot[slot]
        slot_sample_count.append(len(vals))

        if vals:
            model_slots.append(float(statistics.median(vals)))
            continue

        # Fallback: neighboring slots.
        neighbor_vals: list[float] = []
        for distance in (1, 2, 3, 4):
            left = slot - distance
            right = slot + distance

            if left >= 0:
                neighbor_vals.extend(samples_by_slot[left])
            if right < SLOTS_PER_DAY:
                neighbor_vals.extend(samples_by_slot[right])

            if neighbor_vals:
                break

        if neighbor_vals:
            model_slots.append(float(statistics.median(neighbor_vals)))
        else:
            model_slots.append(0.0)

    data_coverage = covered_slots_total / possible_slots_total

    return LearnedSlotModel(
        slot_kwh=model_slots,
        slot_sample_count=slot_sample_count,
        data_coverage=float(data_coverage),
        history_days=history_days,
        usable_days=usable_days,
        night_window_days=night_window_days,
        morning_window_days=morning_window_days,
        evening_window_days=evening_window_days,
    )


def evaluate_readiness(model: LearnedSlotModel) -> LearningReadiness:
    """Evaluate whether the learned model is allowed to be used."""

    if model.history_days <= 0:
        return LearningReadiness(
            status=LEARNED_STATUS_NOT_STARTED,
            blocking_reason=LEARNED_BLOCK_NOT_ENOUGH_DAYS,
            history_days=model.history_days,
            usable_days=model.usable_days,
            night_window_days=model.night_window_days,
            morning_window_days=model.morning_window_days,
            evening_window_days=model.evening_window_days,
            data_coverage=model.data_coverage,
        )

    if model.history_days < MIN_HISTORY_DAYS:
        return LearningReadiness(
            status=LEARNED_STATUS_COLLECTING,
            blocking_reason=LEARNED_BLOCK_NOT_ENOUGH_DAYS,
            history_days=model.history_days,
            usable_days=model.usable_days,
            night_window_days=model.night_window_days,
            morning_window_days=model.morning_window_days,
            evening_window_days=model.evening_window_days,
            data_coverage=model.data_coverage,
        )

    if model.usable_days < MIN_USABLE_DAYS:
        return LearningReadiness(
            status=LEARNED_STATUS_INSUFFICIENT_DATA,
            blocking_reason=LEARNED_BLOCK_NOT_ENOUGH_USABLE_DAYS,
            history_days=model.history_days,
            usable_days=model.usable_days,
            night_window_days=model.night_window_days,
            morning_window_days=model.morning_window_days,
            evening_window_days=model.evening_window_days,
            data_coverage=model.data_coverage,
        )

    if model.night_window_days < MIN_CORE_WINDOW_DAYS:
        blocking = LEARNED_BLOCK_NIGHT_WINDOW_COVERAGE_TOO_LOW
    elif model.morning_window_days < MIN_CORE_WINDOW_DAYS:
        blocking = LEARNED_BLOCK_MORNING_WINDOW_COVERAGE_TOO_LOW
    elif model.evening_window_days < MIN_CORE_WINDOW_DAYS:
        blocking = LEARNED_BLOCK_EVENING_WINDOW_COVERAGE_TOO_LOW
    elif model.data_coverage < MIN_DATA_COVERAGE:
        blocking = LEARNED_BLOCK_DATA_QUALITY_TOO_LOW
    else:
        blocking = None

    if blocking is not None:
        return LearningReadiness(
            status=LEARNED_STATUS_INSUFFICIENT_DATA,
            blocking_reason=blocking,
            history_days=model.history_days,
            usable_days=model.usable_days,
            night_window_days=model.night_window_days,
            morning_window_days=model.morning_window_days,
            evening_window_days=model.evening_window_days,
            data_coverage=model.data_coverage,
        )

    return LearningReadiness(
        status=LEARNED_STATUS_READY,
        blocking_reason=None,
        history_days=model.history_days,
        usable_days=model.usable_days,
        night_window_days=model.night_window_days,
        morning_window_days=model.morning_window_days,
        evening_window_days=model.evening_window_days,
        data_coverage=model.data_coverage,
    )


def expected_consumption_until(
    model: LearnedSlotModel,
    now: datetime,
    deadline: datetime,
) -> float:
    """Estimate consumption between now and deadline using the learned slot model."""

    now_local = _as_local(now)
    deadline_local = _as_local(deadline)

    if deadline_local <= now_local:
        return 0.0

    total = 0.0
    cur = now_local

    while cur < deadline_local:
        slot = _slot_index(cur)
        slot_start = _slot_start_for_date(cur.date(), slot)
        slot_end = slot_start + timedelta(minutes=SLOT_MINUTES)
        overlap_end = min(deadline_local, slot_end)
        overlap_seconds = max(0.0, (overlap_end - cur).total_seconds())

        if overlap_seconds > 0:
            factor = overlap_seconds / float(SLOT_MINUTES * 60)
            total += float(model.slot_kwh[slot]) * factor

        cur = overlap_end if overlap_end > cur else cur + timedelta(minutes=1)

    return max(0.0, float(total))


def available_battery_energy_kwh(
    total_battery_capacity_kwh: float,
    current_soc: float,
    soc_min: float,
) -> float:
    return float(total_battery_capacity_kwh) * max(
        0.0,
        (float(current_soc) - float(soc_min)) / 100.0,
    )


def max_chargeable_energy_kwh(
    total_battery_capacity_kwh: float,
    current_soc: float,
    soc_max: float,
) -> float:
    return float(total_battery_capacity_kwh) * max(
        0.0,
        (float(soc_max) - float(current_soc)) / 100.0,
    )


def reserve_margin_kwh(expected_consumption_kwh: float) -> float:
    return max(0.3, float(expected_consumption_kwh) * 0.15)


def forecast_adjustment_kwh(
    expected_consumption_kwh: float,
    forecast: ForecastSummary | None,
) -> float:
    outlook = _forecast_outlook(forecast)

    if outlook == "good":
        return 0.0

    if outlook == "mixed":
        return min(0.75, float(expected_consumption_kwh) * 0.05)

    if outlook == "poor":
        return min(0.75, float(expected_consumption_kwh) * 0.15)

    return 0.0


def forecast_pv_credit_until(
    forecast: ForecastSummary | None,
    now: datetime,
    deadline: datetime,
) -> float:
    """Estimate usable PV surplus before the learned-plan deadline.

    ForecastSummary exposes fixed 3 h / 6 h windows and the remaining-day
    total, rather than arbitrary windows. For partial windows, scale the
    corresponding aggregate by the fraction of its horizon. This deliberately
    keeps the estimate conservative and never credits unavailable forecasts.
    """

    if forecast is None or str(getattr(forecast, "status", "")) != "available":
        return 0.0

    confidence = {
        "good": 0.9,
        "mixed": 0.5,
        "poor": 0.0,
        "unknown": 0.0,
    }.get(_forecast_outlook(forecast), 0.0)
    if confidence <= 0.0:
        return 0.0

    now_local = _as_local(now)
    deadline_local = _as_local(deadline)
    horizon_h = max(0.0, (deadline_local - now_local).total_seconds() / 3600.0)
    if horizon_h <= 0.0:
        return 0.0

    if horizon_h <= 3.0:
        forecast_kwh = max(0.0, float(forecast.next_3h_kwh or 0.0)) * horizon_h / 3.0
    elif horizon_h <= 6.0:
        forecast_kwh = max(0.0, float(forecast.next_6h_kwh or 0.0)) * horizon_h / 6.0
    elif deadline_local.date() == now_local.date():
        remaining_h = max(
            0.0,
            (deadline_local.replace(hour=0, minute=0, second=0, microsecond=0)
             + timedelta(days=1) - now_local).total_seconds() / 3600.0,
        )
        forecast_kwh = max(0.0, float(forecast.remaining_today_kwh or 0.0))
        if remaining_h > 0.0:
            forecast_kwh *= min(1.0, horizon_h / remaining_h)
    else:
        midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        tomorrow_h = max(0.0, (deadline_local - midnight).total_seconds() / 3600.0)
        forecast_kwh = max(0.0, float(forecast.remaining_today_kwh or 0.0))
        forecast_kwh += max(0.0, float(forecast.tomorrow_kwh or 0.0)) * min(
            1.0,
            tomorrow_h / 24.0,
        )

    return max(0.0, forecast_kwh * confidence)


def compute_required_charge_energy_kwh(
    expected_consumption_kwh: float,
    reserve_kwh: float,
    forecast_adjustment: float,
    available_energy_kwh: float,
    max_chargeable_kwh: float,
    forecast_pv_credit_kwh: float = 0.0,
) -> tuple[float, float]:
    raw = (
        float(expected_consumption_kwh)
        + float(reserve_kwh)
        + float(forecast_adjustment)
        - max(0.0, float(forecast_pv_credit_kwh or 0.0))
        - float(available_energy_kwh)
    )

    required = _clamp(raw, 0.0, float(max_chargeable_kwh))
    return float(raw), float(required)


def minimum_actionable_charge_energy_kwh(
    total_battery_capacity_kwh: float,
) -> float:
    """Return the smallest learned charge need worth a new binding.

    A learned plan cannot control less than one 100 W / 30 minute effective
    window reliably. With whole-percent SoC readings and delayed device
    response, a target below two SoC steps can cause a larger charge pulse
    than the calculated energy need.
    """

    minimum_soc_energy_kwh = max(
        0.0,
        float(total_battery_capacity_kwh or 0.0),
    ) * (MIN_ACTIONABLE_CHARGE_SOC_PERCENT / 100.0)
    return max(MIN_ACTIONABLE_CHARGE_ENERGY_KWH, minimum_soc_energy_kwh)


def actionable_required_charge_energy_kwh(
    required_charge_energy_kwh: float,
    total_battery_capacity_kwh: float,
) -> float:
    """Suppress a new learned binding below the actionable energy floor."""

    required_kwh = max(0.0, float(required_charge_energy_kwh or 0.0))
    if required_kwh < minimum_actionable_charge_energy_kwh(
        total_battery_capacity_kwh,
    ):
        return 0.0
    return required_kwh


def learned_typical_charge_power_w(
    samples: list[LearningChargePowerSample],
    now: datetime,
    rolling_days: int = ROLLING_DAYS,
) -> float | None:
    """Estimate a realistic learned AC charge power from recent charge samples.

    Uses the sustained upper range to estimate the reachable power without
    letting one isolated measurement spike become authoritative.

    Only technically unthrottled phases are eligible. Older versions learned
    every measured charge value, including a value that BSFAI had limited
    itself. That made the learned value a self-reinforcing power cap.
    """

    if not samples:
        return None

    now_local = _as_local(now)
    window_start = now_local - timedelta(days=max(1, int(rolling_days)))

    values: list[float] = []

    for sample in samples:
        ts = _as_local(sample.ts)

        if ts < window_start or ts > now_local:
            continue

        power = float(sample.power_w or 0.0)
        commanded_power = float(sample.commanded_power_w or 0.0)
        charge_cap = float(sample.charge_cap_w or 0.0)

        # Ignore tiny keepalive / soft-start / noise values.
        if power < MIN_LEARNED_CHARGE_POWER_SAMPLE_W:
            continue

        # A measured value only describes the technically reachable charge
        # power when BSFAI requested practically the full current limit.
        # Legacy samples do not carry this proof and are intentionally ignored.
        if charge_cap <= 0.0 or commanded_power < charge_cap * 0.90:
            continue

        values.append(power)

    if len(values) < MIN_LEARNED_CHARGE_POWER_SAMPLES:
        return None

    values.sort()
    upper_sample_count = max(2, int(math.ceil(len(values) * 0.25)))
    upper_values = values[-upper_sample_count:]
    return round(float(statistics.median(upper_values)), 1)
    

def effective_charge_power_w(
    profile_charge_limit_w: float,
    learned_typical_charge_power_w: float | None,
    current_effective_charge_cap_w: float,
) -> float:
    """Return the conservative charge-power estimate used for scheduling.

    This value may use learned measurements, but it must never become the
    device command. The actual request is calculated separately from the
    remaining energy and the selected price window.
    """
    candidates = [
        max(0.0, float(profile_charge_limit_w or 0.0)),
        max(0.0, float(current_effective_charge_cap_w or 0.0)),
    ]

    if learned_typical_charge_power_w is not None and learned_typical_charge_power_w > 0:
        candidates.append(float(learned_typical_charge_power_w))
    else:
        candidates.append(DEFAULT_FALLBACK_CHARGE_POWER_W)

    power = min(v for v in candidates if v > 0) if any(v > 0 for v in candidates) else 0.0

    # Device input power is not fully stored as usable battery energy. Keep the
    # physical command ceiling unchanged, but schedule against a conservative
    # net value so inverter and cell losses cannot make the plan finish late.
    return max(
        0.0,
        float(power) * DEFAULT_PLANNING_CHARGE_EFFICIENCY,
    )


def available_charge_power_w(
    profile_charge_limit_w: float,
    current_effective_charge_cap_w: float,
) -> float:
    """Return the physical/configured ceiling for an AC charge request."""

    candidates = [
        max(0.0, float(profile_charge_limit_w or 0.0)),
        max(0.0, float(current_effective_charge_cap_w or 0.0)),
    ]
    positive = [value for value in candidates if value > 0.0]
    return min(positive) if positive else 0.0


def required_window_slots(
    required_charge_energy_kwh: float,
    available_charge_power_w_value: float,
) -> int:
    """Return the core slot count needed at the available charge ceiling."""

    if required_charge_energy_kwh <= 0.0:
        return 0

    available_kw = float(available_charge_power_w_value or 0.0) / 1000.0
    if available_kw <= 0.0:
        return 0

    minutes = (float(required_charge_energy_kwh) / available_kw) * 60.0
    return max(1, int(math.ceil(minutes / SLOT_MINUTES)))


def requested_charge_power_w(
    required_charge_energy_kwh: float,
    now: datetime,
    window_start: datetime | None,
    window_end: datetime | None,
    available_charge_power_w_value: float,
) -> float:
    """Calculate the request needed to finish inside the remaining core window."""

    available_power = max(
        0.0,
        float(available_charge_power_w_value or 0.0),
    )
    required_kwh = max(0.0, float(required_charge_energy_kwh or 0.0))

    if available_power <= 0.0 or required_kwh <= 0.0:
        return 0.0

    if window_end is None:
        return available_power

    now_local = _as_local(now)
    end_local = _as_local(window_end)

    if window_start is not None and now_local < _as_local(window_start):
        effective_start = _as_local(window_start)
    else:
        effective_start = now_local

    remaining_hours = max(
        0.0,
        (end_local - effective_start).total_seconds() / 3600.0,
    )

    if remaining_hours <= 0.0:
        return available_power

    required_net_power = (required_kwh / remaining_hours) * 1000.0
    required_power = (
        required_net_power / DEFAULT_PLANNING_CHARGE_EFFICIENCY
    )
    return min(
        available_power,
        max(MIN_EFFECTIVE_CHARGE_POWER_W, required_power),
    )


def compute_window_slots(
    required_charge_energy_kwh: float,
    effective_charge_power_w_value: float,
) -> tuple[int, int]:
    if required_charge_energy_kwh <= 0:
        return 0, 0

    effective_kw = float(effective_charge_power_w_value or 0.0) / 1000.0
    if effective_kw <= 0:
        return 0, 0

    base_window_minutes = (float(required_charge_energy_kwh) / effective_kw) * 60.0
    base_window_slots = int(math.ceil(base_window_minutes / SLOT_MINUTES))

    safety_slots = 1 if base_window_minutes <= 60.0 else 2
    effective_slots = max(2, base_window_slots + safety_slots)

    # Safety cap: prevent unrealistic all-night windows from conservative fallback power.
    effective_slots = min(effective_slots, 20)

    return effective_slots, effective_slots * SLOT_MINUTES


def choose_deadline(
    now: datetime,
    price_points: list[MarketPricePoint],
    forecast: ForecastSummary | None,
    peak_factor: float = DEFAULT_PEAK_FACTOR,
) -> tuple[datetime, str]:
    """Choose one active planning deadline.

    V4.1.0 priority:
    1. next relevant peak window
    2. forecast-critical period
    3. typical morning load
    4. default overnight target
    """

    now_local = _as_local(now)

    remaining_prices = [
        p for p in price_points
        if _as_local(p.end) > now_local
    ]

    if remaining_prices:
        prices = [float(p.price) for p in remaining_prices]
        # The learned planner and the decision engine must agree on what is a
        # relevant peak.  A hard-coded factor here could miss a user-configured
        # evening peak, defer the deadline until the next morning and therefore
        # select a cheap window *after* that peak instead of charging beforehand.
        learned_peak_threshold = peak_threshold(prices, peak_factor)

        peak_candidates = [
            p for p in remaining_prices
            if float(p.price) >= learned_peak_threshold
        ]

        # RC7: Do not invent a "before peak" deadline inside a peak that is
        # already active. The former future-only scan discarded the current
        # slot and repeatedly treated the next equally expensive 15-minute
        # slot as a new upcoming peak. Near SoC reserve this made learned
        # planning alternate between expensive grid charging and the correctly
        # selected economic discharge every few minutes.
        active_peak = next(
            (
                point
                for point in peak_candidates
                if _as_local(point.start) <= now_local < _as_local(point.end)
            ),
            None,
        )

        if active_peak is not None:
            active_peak_end = _as_local(active_peak.end)
            for point in sorted(
                peak_candidates,
                key=lambda item: _as_local(item.start),
            ):
                point_start = _as_local(point.start)
                point_end = _as_local(point.end)
                if point_start <= active_peak_end and point_end > active_peak_end:
                    active_peak_end = point_end

            peak_candidates = [
                point
                for point in peak_candidates
                if _as_local(point.start) >= active_peak_end
            ]

        if peak_candidates:
            first_peak = min(peak_candidates, key=lambda p: _as_local(p.start))
            return _as_local(first_peak.start), DEADLINE_REASON_BEFORE_PEAK_WINDOW

    outlook = _forecast_outlook(forecast)
    if outlook == "poor":
        # Conservative V4.1 start of forecast-critical period.
        forecast_deadline = now_local + timedelta(hours=3)
        return forecast_deadline, DEADLINE_REASON_BEFORE_POOR_FORECAST_PERIOD

    tomorrow = now_local.date()
    morning_deadline = datetime.combine(tomorrow, time(6, 0))
    morning_deadline = morning_deadline.replace(
        tzinfo=dt_util.get_default_time_zone(),
    )

    if morning_deadline <= now_local:
        morning_deadline += timedelta(days=1)

    if now_local.hour < 10:
        return morning_deadline, DEADLINE_REASON_BEFORE_TYPICAL_MORNING_LOAD

    fallback = datetime.combine(now_local.date() + timedelta(days=1), time(6, 0))
    fallback = fallback.replace(
        tzinfo=dt_util.get_default_time_zone(),
    )

    return fallback, DEADLINE_REASON_DEFAULT_OVERNIGHT_TARGET


def peak_charge_coverage_end(
    now: datetime,
    deadline: datetime,
    price_points: list[MarketPricePoint],
    peak_factor: float = DEFAULT_PEAK_FACTOR,
) -> datetime:
    """Return the end of the contiguous peak that starts at the charge deadline.

    The plan must be ready *before* a peak, but its energy target has to cover
    the household load through that peak, not merely until the first expensive
    interval begins. If no peak interval covers the selected deadline, preserve
    the original deadline as the coverage horizon.
    """

    now_local = _as_local(now)
    deadline_local = _as_local(deadline)
    remaining = [point for point in price_points if _as_local(point.end) > now_local]
    if not remaining:
        return deadline_local

    threshold = peak_threshold([float(point.price) for point in remaining], peak_factor)
    peaks = sorted(
        (
            point
            for point in remaining
            if float(point.price) >= threshold
        ),
        key=lambda point: _as_local(point.start),
    )
    covering = [
        point
        for point in peaks
        if _as_local(point.start) <= deadline_local < _as_local(point.end)
    ]
    if not covering:
        return deadline_local

    coverage_end = max(_as_local(point.end) for point in covering)
    changed = True
    while changed:
        changed = False
        for point in peaks:
            point_start = _as_local(point.start)
            point_end = _as_local(point.end)
            if point_start <= coverage_end < point_end:
                coverage_end = point_end
                changed = True

    return coverage_end


def optimize_charge_window(
    now: datetime,
    deadline: datetime,
    price_points: list[MarketPricePoint],
    window_slots: int,
) -> tuple[datetime | None, datetime | None, float | None, list[float], list[float], str | None]:
    """Find the best charge window using normalized triangle weights."""

    if window_slots <= 0:
        return None, None, None, [], [], LEARNED_REASON_NO_CHARGE_NEEDED

    now_local = _as_local(now)
    deadline_local = _as_local(deadline)

    if deadline_local <= now_local:
        return now_local, now_local, None, [], [], LEARNED_REASON_DEADLINE_TOO_CLOSE_START_NOW

    future = [
        p for p in price_points
        if _as_local(p.end) > now_local and _as_local(p.start) < deadline_local
    ]
    future.sort(key=lambda p: _as_local(p.start))

    if len(future) < window_slots:
        return (
            now_local,
            now_local + timedelta(minutes=window_slots * SLOT_MINUTES),
            None,
            [],
            [],
            LEARNED_REASON_DEADLINE_TOO_CLOSE_START_NOW,
        )

    weights = _triangle_weights(window_slots)

    candidates: list[tuple[float, datetime, datetime, list[float]]] = []

    for idx in range(0, len(future) - window_slots + 1):
        window = future[idx: idx + window_slots]
        start = _as_local(window[0].start)
        end = _as_local(window[-1].end)

        # A charge window that has already started but is still active must remain
        # eligible. The plan is rebuilt regularly, so rejecting every window whose
        # start lies a few seconds in the past would continuously move the planned
        # start into the future and prevent charging from ever becoming active.
        if end <= now_local:
            continue

        if end > deadline_local:
            continue

        prices = [float(p.price) for p in window]
        score = sum(price * weight for price, weight in zip(prices, weights))

        candidates.append((score, start, end, prices))

    if not candidates:
        return (
            now_local,
            now_local + timedelta(minutes=window_slots * SLOT_MINUTES),
            None,
            weights,
            [],
            LEARNED_REASON_DEADLINE_TOO_CLOSE_START_NOW,
        )

    best_score = min(candidate[0] for candidate in candidates)
    cheapest = [
        candidate
        for candidate in candidates
        if math.isclose(
            candidate[0],
            best_score,
            rel_tol=0.0,
            abs_tol=0.000001,
        )
    ]

    # Keep equal-cost windows stable while time advances. Basing the preferred
    # start on the midpoint of the *remaining* tie range moved the plan by one
    # slot whenever an old price slot expired (01:15 -> 01:30 -> 01:45 in the
    # RC5 field trace). Anchor it to a fixed one-hour reserve before the latest
    # equal-cost start instead. Real price differences still take precedence.
    earliest_start = min(candidate[1] for candidate in cheapest)
    latest_start = max(candidate[1] for candidate in cheapest)
    preferred_start = max(
        earliest_start,
        latest_start - timedelta(hours=1),
    )
    _, best_start, best_end, best_prices = min(
        cheapest,
        key=lambda candidate: (
            abs((candidate[1] - preferred_start).total_seconds()),
            candidate[1],
        ),
    )

    return best_start, best_end, best_score, weights, best_prices, None


def build_learned_charge_plan(
    model: LearnedSlotModel,
    readiness: LearningReadiness,
    now: datetime,
    market_price: MarketPrice,
    forecast: ForecastSummary | None,
    total_battery_capacity_kwh: float,
    current_soc: float,
    soc_min: float,
    soc_max: float,
    profile_charge_limit_w: float,
    current_effective_charge_cap_w: float,
    learned_typical_charge_power_w: float | None = None,
    force_active: bool = False,
    peak_factor: float = DEFAULT_PEAK_FACTOR,
    available_energy_kwh_override: float | None = None,
    chargeable_energy_kwh_override: float | None = None,
) -> LearnedChargePlan:
    """Build a complete learned charge plan summary.

    Important:
    - If readiness is not ready, the function still calculates diagnostic values.
    - In that case, mode stays classic_fallback and the plan must not actively control charging.
    """

    price_points = planning_price_points(market_price)
    diagnostics_only = not readiness.ready

    if diagnostics_only and model.history_days <= 0:
        return LearnedChargePlan(
            status=readiness.status,
            mode=LEARNED_MODE_CLASSIC_FALLBACK,
            blocking_reason=readiness.blocking_reason,
            decision_reason=LEARNED_REASON_NOT_READY,
        )

    deadline, deadline_reason = choose_deadline(
        now=now,
        price_points=price_points,
        forecast=forecast,
        peak_factor=peak_factor,
    )

    coverage_end = deadline
    if deadline_reason == DEADLINE_REASON_BEFORE_PEAK_WINDOW:
        coverage_end = peak_charge_coverage_end(
            now=now,
            deadline=deadline,
            price_points=price_points,
            peak_factor=peak_factor,
        )

    expected_kwh = expected_consumption_until(
        model=model,
        now=now,
        deadline=coverage_end,
    )

    available_kwh = available_battery_energy_kwh(
        total_battery_capacity_kwh=total_battery_capacity_kwh,
        current_soc=current_soc,
        soc_min=soc_min,
    )

    chargeable_kwh = max_chargeable_energy_kwh(
        total_battery_capacity_kwh=total_battery_capacity_kwh,
        current_soc=current_soc,
        soc_max=soc_max,
    )
    if available_energy_kwh_override is not None:
        available_kwh = max(0.0, float(available_energy_kwh_override))
    if chargeable_energy_kwh_override is not None:
        chargeable_kwh = max(0.0, float(chargeable_energy_kwh_override))

    reserve_kwh = reserve_margin_kwh(expected_kwh)
    forecast_credit_kwh = forecast_pv_credit_until(
        forecast=forecast,
        now=now,
        deadline=deadline,
    )
    # Forecast uncertainty can only discount PV energy actually credited
    # before this deadline. If no future PV was counted, a poor forecast must
    # not add a second reserve on top of the consumption reserve.
    forecast_kwh = min(
        forecast_adjustment_kwh(expected_kwh, forecast),
        forecast_credit_kwh,
    )

    raw_required_kwh, required_kwh = compute_required_charge_energy_kwh(
        expected_consumption_kwh=expected_kwh,
        reserve_kwh=reserve_kwh,
        forecast_adjustment=forecast_kwh,
        available_energy_kwh=available_kwh,
        max_chargeable_kwh=chargeable_kwh,
        forecast_pv_credit_kwh=forecast_credit_kwh,
    )
    minimum_actionable_kwh = minimum_actionable_charge_energy_kwh(
        total_battery_capacity_kwh,
    )
    required_kwh = actionable_required_charge_energy_kwh(
        required_kwh,
        total_battery_capacity_kwh,
    )

    eff_power_w = effective_charge_power_w(
        profile_charge_limit_w=profile_charge_limit_w,
        learned_typical_charge_power_w=learned_typical_charge_power_w,
        current_effective_charge_cap_w=current_effective_charge_cap_w,
    )
    available_power_w = available_charge_power_w(
        profile_charge_limit_w=profile_charge_limit_w,
        current_effective_charge_cap_w=current_effective_charge_cap_w,
    )

    if required_kwh <= 0.0:
        return LearnedChargePlan(
            status=readiness.status if diagnostics_only else (
                LEARNED_STATUS_ACTIVE if force_active else readiness.status
            ),
            mode=LEARNED_MODE_CLASSIC_FALLBACK if diagnostics_only else LEARNED_MODE_READY,
            blocking_reason=readiness.blocking_reason if diagnostics_only else None,
            expected_consumption_kwh=round(expected_kwh, 3),
            available_battery_energy_kwh=round(available_kwh, 3),
            reserve_margin_kwh=round(reserve_kwh, 3),
            forecast_adjustment_kwh=round(forecast_kwh, 3),
            forecast_pv_credit_kwh=round(forecast_credit_kwh, 3),
            raw_required_charge_energy_kwh=round(raw_required_kwh, 3),
            required_charge_energy_kwh=0.0,
            minimum_actionable_charge_energy_kwh=round(
                minimum_actionable_kwh,
                3,
            ),
            max_chargeable_energy_kwh=round(chargeable_kwh, 3),
            effective_charge_power_w=round(eff_power_w, 1),
            requested_charge_power_w=0.0,
            planning_deadline=deadline,
            charge_coverage_end=coverage_end,
            deadline_reason=deadline_reason,
            decision_reason=LEARNED_REASON_NOT_READY if diagnostics_only else LEARNED_REASON_NO_CHARGE_NEEDED,
        )

    window_slots, window_minutes = compute_window_slots(
        required_charge_energy_kwh=required_kwh,
        effective_charge_power_w_value=eff_power_w,
    )

    if (
        window_slots <= 0
        or eff_power_w < MIN_EFFECTIVE_CHARGE_POWER_W
        or available_power_w < MIN_EFFECTIVE_CHARGE_POWER_W
    ):
        return LearnedChargePlan(
            status=readiness.status,
            mode=LEARNED_MODE_CLASSIC_FALLBACK,
            blocking_reason="effective_charge_power_too_low",
            expected_consumption_kwh=round(expected_kwh, 3),
            available_battery_energy_kwh=round(available_kwh, 3),
            reserve_margin_kwh=round(reserve_kwh, 3),
            forecast_adjustment_kwh=round(forecast_kwh, 3),
            forecast_pv_credit_kwh=round(forecast_credit_kwh, 3),
            raw_required_charge_energy_kwh=round(raw_required_kwh, 3),
            required_charge_energy_kwh=round(required_kwh, 3),
            minimum_actionable_charge_energy_kwh=round(
                minimum_actionable_kwh,
                3,
            ),
            max_chargeable_energy_kwh=round(chargeable_kwh, 3),
            effective_charge_power_w=round(eff_power_w, 1),
            requested_charge_power_w=0.0,
            effective_window_slots=int(window_slots),
            effective_window_minutes=int(window_minutes),
            planning_deadline=deadline,
            charge_coverage_end=coverage_end,
            deadline_reason=deadline_reason,
            decision_reason=LEARNED_REASON_NOT_READY,
        )

    # Size the economic window with net storable power. The separate available
    # power remains the physical command ceiling, so planning losses can make
    # the window start earlier without reducing the device's permitted INPUT.
    core_window_slots = required_window_slots(
        required_charge_energy_kwh=required_kwh,
        available_charge_power_w_value=eff_power_w,
    )

    start, end, score, weights, selected_prices, optimizer_reason = optimize_charge_window(
        now=now,
        deadline=deadline,
        price_points=price_points,
        window_slots=core_window_slots,
    )
    
    deadline_local = _as_local(deadline)

    latest_start = deadline_local - timedelta(
        minutes=int(window_minutes),
    )

    acceptable_charge_price = None

    if selected_prices:
        # The selected learned window already represents the economically preferred
        # slots. Its highest included price is therefore the natural continuation
        # limit before charging becomes time-critical.
        acceptable_charge_price = max(
            float(price)
            for price in selected_prices
        )

    now_local = _as_local(now)

    power_window_end = (
        min(_as_local(end), deadline_local)
        if end is not None
        else deadline_local
    )

    requested_power_w = requested_charge_power_w(
        required_charge_energy_kwh=required_kwh,
        now=now_local,
        window_start=start,
        window_end=power_window_end,
        available_charge_power_w_value=available_power_w,
    )

    if optimizer_reason == LEARNED_REASON_DEADLINE_TOO_CLOSE_START_NOW:
        mode = LEARNED_MODE_CHARGE
        decision_reason = LEARNED_REASON_DEADLINE_TOO_CLOSE_START_NOW

    elif now_local >= latest_start:
        # Waiting any longer would make it impossible to charge the calculated
        # required energy before the deadline.
        mode = LEARNED_MODE_CHARGE
        decision_reason = LEARNED_REASON_LATEST_START_REACHED

    elif start is not None and now_local >= start:
        mode = LEARNED_MODE_CHARGE
        decision_reason = LEARNED_REASON_ACTIVE

    else:
        mode = LEARNED_MODE_WAIT
        decision_reason = LEARNED_REASON_WAIT

    if diagnostics_only:
        mode = LEARNED_MODE_CLASSIC_FALLBACK
        decision_reason = LEARNED_REASON_NOT_READY
        blocking_reason = readiness.blocking_reason
        status = readiness.status
    else:
        blocking_reason = None
        status = LEARNED_STATUS_ACTIVE if force_active else readiness.status

    return LearnedChargePlan(
        status=status,
        mode=mode,
        blocking_reason=blocking_reason,
        expected_consumption_kwh=round(expected_kwh, 3),
        available_battery_energy_kwh=round(available_kwh, 3),
        reserve_margin_kwh=round(reserve_kwh, 3),
        forecast_adjustment_kwh=round(forecast_kwh, 3),
        forecast_pv_credit_kwh=round(forecast_credit_kwh, 3),
        raw_required_charge_energy_kwh=round(raw_required_kwh, 3),
        required_charge_energy_kwh=round(required_kwh, 3),
        minimum_actionable_charge_energy_kwh=round(
            minimum_actionable_kwh,
            3,
        ),
        max_chargeable_energy_kwh=round(chargeable_kwh, 3),
        effective_charge_power_w=round(eff_power_w, 1),
        requested_charge_power_w=round(requested_power_w, 1),
        effective_window_slots=int(window_slots),
        effective_window_minutes=int(window_minutes),
        planning_deadline=deadline,
        charge_coverage_end=coverage_end,
        deadline_reason=deadline_reason,
        optimal_charge_start=start,
        optimal_charge_end=end,
        latest_charge_start=latest_start,
        acceptable_charge_price_per_kwh=(
            round(float(acceptable_charge_price), 6)
            if acceptable_charge_price is not None
            else None
        ),
        window_score=round(float(score), 6) if score is not None else None,
        decision_reason=decision_reason,
        bell_weights=weights,
        selected_prices=selected_prices,
    )
