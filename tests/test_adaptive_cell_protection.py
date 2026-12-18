"""Tests for adaptive battery protection and incident handling."""
from custom_components.battery_smartflow_ai.adaptive_cell_protection import (
    FLOOR_LIFETIME_S,
    discharge_limit,
    update_protection,
)

NOW = 1_800_000_000.0


def update(state=None, **changes):
    values = {"now": NOW, "soc": 24, "soc_at": NOW, "cell_v": 3.25, "cell_at": NOW,
                  "discharge_w": 800, "warning_v": 3.1, "cutoff_v": 3.0,
                  "base_min": 10, "max_soc": 100}
    values.update(changes)
    return update_protection(state, **values)


def limit(state=None, **changes):
    values = {"now": NOW, "soc": 50, "soc_at": NOW, "cell_v": 3.3, "cell_at": NOW,
                  "warning_v": 3.1, "base_min": 10, "max_soc": 100, "maximum_w": 800}
    values.update(changes)
    return discharge_limit(state or {}, **values)


def test_corroborated_drop_raises_temporary_floor_per_system():
    state, _ = update()
    state, events = update(state, now=NOW+10, soc=0, soc_at=NOW+10,
                           cell_v=3.05, cell_at=NOW+10, discharge_w=0)
    assert events[0]["kind"] == "soc_drop"
    assert events[0]["floor"] == 27
    assert state["floor_until"] == NOW + 10 + FLOOR_LIFETIME_S
    assert limit(state, soc=26) == 0
    assert limit({}, soc=26) == 800
    assert limit(state, soc=29.5) == 400


def test_soc_drop_without_low_voltage_does_not_raise_floor():
    state, _ = update()
    state, events = update(state, now=NOW+10, soc=0, soc_at=NOW+10,
                           cell_v=3.25, cell_at=NOW+10)
    assert events[0]["kind"] == "soc_drop"
    assert not events[0]["corroborated"]
    assert "floor" not in state


def test_repeated_or_stale_samples_do_not_learn():
    state, _ = update()
    state, events = update(state, now=NOW+1000, soc=0, soc_at=NOW+1000,
                           cell_v=3.0, cell_at=NOW)
    assert not any(e["kind"] == "soc_drop" for e in events)
    assert "floor" not in state
    _, repeated = update(state, now=NOW+1001, soc=0, soc_at=NOW+1000,
                         cell_v=3.0, cell_at=NOW)
    assert not repeated


def test_voltage_taper_and_missing_measurements_fail_closed():
    assert limit(cell_v=3.15) == 400 or abs(limit(cell_v=3.15)-400) < 1e-8
    assert limit(cell_v=3.1) == 0
    assert limit(cell_at=NOW-31) == 0
    assert limit(soc_at=NOW-31) == 0
    assert limit(cell_v=float("nan")) == 0
    assert limit(soc=None) == 0


def test_floor_does_not_expire_during_outage_or_at_low_soc():
    state = {"floor": 27, "floor_until": NOW-1}
    state, _ = update(state, soc=None, soc_at=None, cell_v=None, cell_at=None)
    assert state["floor"] == 27
    state, _ = update(state, soc=28)
    assert state["floor"] == 27
    state, _ = update(state, soc=40)
    assert "floor" not in state


def test_protection_and_telemetry_notices_only_on_transition():
    state, events = update(bms_protected=True)
    assert [e["kind"] for e in events] == ["bms_protection"]
    state, events = update(state, bms_protected=True)
    assert not events
    state, events = update(state, now=NOW+40, soc_at=NOW, cell_at=NOW)
    assert [e["kind"] for e in events] == ["telemetry_missing"]
    _, events = update(state, now=NOW+41, soc_at=NOW, cell_at=NOW)
    assert not events


def test_floor_is_bounded_and_voltage_events_do_not_repeat():
    state, _ = update(soc=50)
    state, events = update(state, now=NOW+10, soc=0, soc_at=NOW+10,
                           cell_v=2.99, cell_at=NOW+10)
    assert state["floor"] == 35
    assert {e["kind"] for e in events} == {"soc_drop", "cell_cutoff"}
    _, events = update(state, now=NOW+11, soc=0, soc_at=NOW+10,
                       cell_v=2.99, cell_at=NOW+10)
    assert not events


def test_no_floor_without_discharge_evidence():
    state, _ = update(discharge_w=0)
    state, events = update(state, now=NOW+10, soc=0, soc_at=NOW+10,
                           cell_v=3.05, cell_at=NOW+10, discharge_w=0)
    assert events[0]["floor"] is None
    assert "floor" not in state


def test_taper_notice_and_delayed_missing_telemetry():
    state, events = update(cell_v=3.15)
    assert [e["kind"] for e in events] == ["cell_taper"]
    state, events = update(state, now=NOW+1, soc=None, soc_at=None,
                           cell_v=None, cell_at=None)
    assert [e["kind"] for e in events] == ["telemetry_missing"]
    state, events = update(now=NOW, soc=None, soc_at=None, cell_v=None, cell_at=None)
    assert not events
    state, events = update(state, now=NOW+61, soc=None, soc_at=None,
                           cell_v=None, cell_at=None)
    assert [e["kind"] for e in events] == ["telemetry_missing"]
    _, events = update(state, now=NOW+62, soc=None, soc_at=None, cell_v=None, cell_at=None)
    assert not events


def test_floor_release_is_reported():
    state, events = update({"floor": 27, "floor_until": NOW-1}, soc=40)
    assert "floor" not in state
    assert any(e["kind"] == "floor_released" and e["previous_floor"] == 27 for e in events)
