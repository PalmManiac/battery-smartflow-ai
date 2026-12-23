"""Tests for protection incident notification policy and idle monitoring."""

from custom_components.battery_smartflow_ai.cell_notice_policy import (
    REST_CONFIRM_S,
    VOLTAGE_RECOVERY_S,
    filter_notices,
    idle_voltage_events,
    needs_ha_notification,
    operating_state,
)


def voltage(policy, kind, now, cell_v=3.18, interval=60):
    events = [{"kind": kind}] if kind else []
    return filter_notices(policy, events, now=now, cell_v=cell_v,
                          recovery_v=3.22, interval_min=interval)


def recover(policy, start):
    for now in range(start, start + VOLTAGE_RECOVERY_S + 1, 30):
        voltage(policy, None, now, 3.3)


def test_cloud_fluctuations_do_not_reopen_notice_and_escalation_is_immediate():
    policy = {}
    assert voltage(policy, "cell_taper", 100)
    assert not voltage(policy, None, 160, 3.25)
    assert not voltage(policy, "cell_taper", 180)
    assert voltage(policy, "cell_warning", 190, 3.09)
    assert voltage(policy, "cell_cutoff", 200, 2.99)
    assert not voltage(policy, "cell_warning", 210, 3.09)
    assert not voltage(policy, "cell_cutoff", 220, 2.99)


def test_recovery_and_configurable_interval_are_both_respected():
    policy = {}
    assert voltage(policy, "cell_taper", 100, interval=60)
    recover(policy, 120)
    assert not voltage(policy, "cell_taper", 500, interval=60)
    recover(policy, 501)
    assert voltage(policy, "cell_taper", 3800, interval=60)


def test_missing_data_does_not_confirm_recovery():
    policy = {}
    voltage(policy, "cell_taper", 100)
    voltage(policy, None, 110, 3.3)
    voltage(policy, None, 200, None)
    voltage(policy, None, 500, 3.3)
    assert not voltage(policy, "cell_taper", 501, interval=0)


def test_idle_requires_fresh_continuous_low_power_and_is_observation_only():
    policy = {}
    assert operating_state(policy, now=0, charge_w=0, discharge_w=0) == "idle_pending"
    for now in (30, 60, 90):
        assert operating_state(policy, now=now, charge_w=0, discharge_w=0) == "idle_pending"
    assert operating_state(policy, now=REST_CONFIRM_S, charge_w=0, discharge_w=0) == "idle"
    assert operating_state(policy, now=121, charge_w=None, discharge_w=0) == "unknown"
    assert operating_state(policy, now=122, charge_w=0, discharge_w=500) == "discharging"
    assert operating_state(policy, now=123, charge_w=500, discharge_w=0) == "charging"
    assert operating_state(policy, now=124, charge_w=0, discharge_w=0) == "idle_pending"
    values = {"now": 200, "cell_v": 3.12, "warning_v": 3.15, "critical_v": 3.10}
    assert not idle_voltage_events(policy, state="discharging", **values)
    assert idle_voltage_events(policy, state="idle", **values)[0]["kind"] == "idle_cell_warning"
    values["cell_v"] = 3.09
    assert idle_voltage_events(policy, state="idle", **values)[0]["kind"] == "idle_cell_critical"
    assert not idle_voltage_events(policy, state="idle", **values)


def test_observation_gaps_do_not_confirm_idle_or_recovery():
    policy = {}
    operating_state(policy, now=0, charge_w=0, discharge_w=0)
    assert operating_state(policy, now=300, charge_w=0, discharge_w=0) == "idle_pending"
    voltage(policy, "cell_taper", 301)
    voltage(policy, None, 302, 3.3)
    voltage(policy, None, 700, 3.3)
    assert not voltage(policy, "cell_taper", 701, interval=0)


def test_only_serious_events_send_ha_notifications():
    assert not needs_ha_notification({"kind": "cell_taper"})
    assert not needs_ha_notification({"kind": "idle_cell_warning"})
    assert not needs_ha_notification({"kind": "soc_drop", "corroborated": False})
    for event in ({"kind": "cell_cutoff"}, {"kind": "bms_protection"},
                  {"kind": "idle_cell_critical"}, {"kind": "soc_drop", "corroborated": True}):
        assert needs_ha_notification(event)
