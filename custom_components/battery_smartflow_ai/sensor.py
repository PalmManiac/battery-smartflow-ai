from __future__ import annotations

import logging
import time
from dataclasses import dataclass, replace

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import (
    AI_STATUS_ENUMS,
    AUTOMATIC_WEIGHTING_ENUMS,
    BOOLEAN_STATE_ENUMS,
    CELL_VOLTAGE_SOC_PLAUSIBILITY_ENUMS,
    CELL_VOLTAGE_STATUS_ENUMS,
    CHARGE_COMMIT_ABORT_REASON_ENUMS,
    CHARGE_COMMIT_TYPE_ENUMS,
    CHARGE_STRATEGY_ENUMS,
    DECISION_REASON_ENUMS,
    DOMAIN,
    FORECAST_STATUS_ENUMS,
    GRID_MODE_SHELLY_PRO_3EM_OPTIONS,
    GRID_MODE_KSEM,
    INTEGRATION_MANUFACTURER,
    INTEGRATION_MODEL,
    INTEGRATION_VERSION,
    NEXT_ACTION_STATE_ENUMS,
    OPERATION_PLAN_STATUS_ENUMS,
    PLANNED_OPERATION_ENUMS,
    PV_OUTLOOK_ENUMS,
    RECO_ENUMS,
    SOURCE_AC_MODE_ENUMS,
    SOURCE_ACTION_ENUMS,
    STATUS_ENUMS,
    STRATEGIC_REASON_ENUMS,
    STRATEGY_REASON_ENUMS,
    STRATEGY_STATE_ENUMS,
    VISIBLE_STATE_ENUMS,
    virtual_device_model,
)
from .core.full_charge_maintenance import (
    MaintenanceBlockReason,
    MaintenanceState,
    MaintenanceWindow,
)
from .core.models import ValueValidity
from .core.models.states import MeasuredValue
from .device_profiles import DEVICE_PROFILES
from .diagnostic_values import (
    safe_diagnostic_sensor_value,
    smart_mode_state,
    zendure_documented_status_state,
)
from .hardware.zendure.normalizer import RAW_MAIN_DIAGNOSTICS
from .native_config_ui import native_device_name, native_serial_suffix
from .native_device_overview import (
    NATIVE_HARDWARE_DISPLAY_GRACE_SECONDS,
    NativeDisplayValueGrace,
    NativeDisplayValueState,
    legacy_display_retains_stale_value,
)
from .native_pack_display import infer_pack_display_direction
from .native_entity_availability import (
    OPTIONAL_NATIVE_MAIN_SENSOR_KEYS,
    optional_native_main_sensor_available,
    optional_native_sensor_registry_action,
)
from .native_registry_identity import (
    native_hardware_unique_id,
    native_main_device_identifier,
    native_pack_device_identifier,
)
from .group_system_metrics import GROUP_METRIC_KEYS
from .price_currency import price_input_profile
from .remaining_output_time import RemainingOutputTime

_LOGGER = logging.getLogger(__name__)

SEASON_MODE_ENUMS = ["winter", "summer", "manual"]

SOC_LIMIT_ENUMS = [
    "not_configured",
    "no_limit",
    "upper_limit_active",
    "lower_limit_active",
]

SHADOW_ALLOCATION_STATUS_ENUMS = [
    "idle",
    "complete",
    "partial",
    "unavailable",
    "incomplete_inventory",
    "selected_system_not_grouped",
    "no_selected_system",
    "single_device_group",
]

FAULT_LEVEL_ENUMS = ["normal", "warning", "error"]

DEVICE_PROFILE_ENUMS = list(DEVICE_PROFILES.keys())

PRICE_SENSOR_KEYS = frozenset(
    {
        "learned_planning_window_score",
        "price_daily_average",
        "current_peak_threshold",
        "current_valley_threshold",
        "economic_discharge_threshold",
        "effective_discharge_threshold",
        "price_now",
        "charge_price_applied",
        "avg_charge_price",
        "feed_in_tariff",
    }
)

ECONOMICS_MONETARY_SENSOR_KEYS = frozenset(
    f"economics_{period}_{value}"
    for period in ("daily", "year_to_date", "total")
    for value in (
        "grid_charge_cost",
        "pv_opportunity_cost",
        "export_revenue",
        "avoided_grid_import_cost",
        "battery_benefit",
        "native_pv_self_consumption_value",
    )
)

ECONOMICS_PRICE_SENSOR_KEYS = frozenset(
    {
        "economics_average_grid_charge_price",
        "economics_average_pv_opportunity_value",
        "economics_average_battery_charge_price",
        "economics_average_export_price",
        "economics_average_battery_discharge_value",
        "economics_average_native_pv_to_home_return",
    }
)

MONETARY_SENSOR_KEYS = frozenset({"profit_eur"}) | ECONOMICS_MONETARY_SENSOR_KEYS
PRICE_SENSOR_KEYS = PRICE_SENSOR_KEYS | ECONOMICS_PRICE_SENSOR_KEYS

LEARNED_PLANNING_STATUS_ENUMS = [
    "not_started",
    "collecting",
    "insufficient_data",
    "ready",
    "active",
]

LEARNED_PLANNING_MODE_ENUMS = [
    "disabled",
    "collecting",
    "classic_fallback",
    "ready",
    "wait",
    "charge",
    "classic",
    "learned_wait",
    "learned_active",
]

LEARNED_PLANNING_BLOCKING_REASON_ENUMS = [
    "none",
    "not_started",
    "not_ready",
    "not_enough_days",
    "not_enough_usable_days",
    "night_window_coverage_too_low",
    "morning_window_coverage_too_low",
    "evening_window_coverage_too_low",
    "data_quality_too_low",
    "no_price_data",
    "no_deadline",
    "no_charge_needed",
    "invalid_search_space",
    "effective_charge_power_too_low",
    "deadline_too_close_start_now",
    "latest_start_reached",
]

OFFGRID_MODE_ENUMS = [
    "not_configured",
    "unknown",
    "off",
    "normal",
    "eco",
]

OFFGRID_RULE_REASON_ENUMS = [
    "none",
    "offgrid_load_observed",
    "offgrid_load_active_blocks_ac_charge",
    "offgrid_load_support",
]

CHARGE_SOURCE_ALLOCATION_REASON_ENUMS = [
    "no_active_charge_binding",
    "no_charge_target",
    "pv_blend_disabled",
    "grid_only_no_pv_surplus",
    "native_pv_priority_grid_fills_remainder",
    "native_pv_covers_total_charge_target",
    "pv_covers_total_charge_target",
    "mixed_charge_grid_limit_reached",
    "mixed_pv_grid_charge",
]


@dataclass(frozen=True, kw_only=True)
class ZendureSensorEntityDescription(SensorEntityDescription):
    runtime_key: str
    economics_device: bool = False


@dataclass(frozen=True, kw_only=True)
class TrainingSensorEntityDescription(SensorEntityDescription):
    """New opt-in training diagnostics, separate from the frozen legacy set."""

    runtime_key: str


@dataclass(frozen=True, kw_only=True)
class NativeHardwareSensorDescription(SensorEntityDescription):
    measurement_key: str | None = None
    source: str = "measurement"


NATIVE_MAIN_SENSORS = (
    NativeHardwareSensorDescription(
        key="online", translation_key="native_hardware_online", source="online",
        device_class=SensorDeviceClass.ENUM, options=["online", "offline"],
    ),
    NativeHardwareSensorDescription(
        key="soc_pct", translation_key="native_hardware_soc_pct",
        measurement_key="soc_pct", native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="charge_power_w", translation_key="native_hardware_charge_power_w",
        measurement_key="charge_power_w", native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER, state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="discharge_power_w", translation_key="native_hardware_discharge_power_w",
        measurement_key="discharge_power_w", native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER, state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="ac_input_power_w", translation_key="native_hardware_ac_input_power_w",
        measurement_key="ac_input_power_w", native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER, state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="ac_output_power_w", translation_key="native_hardware_ac_output_power_w",
        measurement_key="ac_output_power_w", native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER, state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="pv_power_w", translation_key="native_hardware_pv_power_w",
        measurement_key="pv_power_w", native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER, state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="mode", translation_key="native_hardware_mode",
        measurement_key="mode", device_class=SensorDeviceClass.ENUM,
        options=["idle", "charge", "discharge", "unknown"],
    ),
    NativeHardwareSensorDescription(
        key="temperature_c", translation_key="native_hardware_temperature_c",
        measurement_key="temperature_c",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="battery_voltage_v",
        translation_key="native_hardware_battery_voltage_v",
        measurement_key="battery_voltage_v",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    NativeHardwareSensorDescription(
        key="firmware", translation_key="native_hardware_firmware",
        source="firmware", entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    NativeHardwareSensorDescription(
        key="product_id", translation_key="native_hardware_product_id",
        source="product_id", entity_category=EntityCategory.DIAGNOSTIC,
    ),
    NativeHardwareSensorDescription(
        key="profile", translation_key="native_hardware_profile",
        source="profile", entity_category=EntityCategory.DIAGNOSTIC,
    ),
    NativeHardwareSensorDescription(
        key="transport", translation_key="native_hardware_transport",
        source="transport", device_class=SensorDeviceClass.ENUM,
        options=["home_assistant", "cloud_mqtt", "local_mqtt", "zensdk"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    NativeHardwareSensorDescription(
        key="zensdk_success_source",
        translation_key="native_hardware_zensdk_success_source",
        source="zensdk_success_source", device_class=SensorDeviceClass.ENUM,
        options=["not_used", "fixed_ip", "device_list_ip", "mdns", "unknown"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    NativeHardwareSensorDescription(
        key="zensdk_ip_address",
        translation_key="native_hardware_zensdk_ip_address",
        source="zensdk_ip_address",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    NativeHardwareSensorDescription(
        key="control_state", translation_key="native_hardware_control_state",
        source="control_state", device_class=SensorDeviceClass.ENUM,
        options=["observation", "eligible", "enabled", "active", "hems_blocked",
                 "unsupported", "offline"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    NativeHardwareSensorDescription(
        key="hems", translation_key="native_hardware_hems", source="hems",
        device_class=SensorDeviceClass.ENUM,
        options=["active", "inactive", "unknown", "stale", "invalid", "unsupported"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    NativeHardwareSensorDescription(
        key="last_message", translation_key="native_hardware_last_message",
        source="last_message", device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)

NATIVE_MAIN_SENSORS += (
    NativeHardwareSensorDescription(
        key="wifi_status", name="Wi-Fi status",
        measurement_key="wifiState", device_class=SensorDeviceClass.ENUM,
        options=["connected", "disconnected", "unknown"],
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    NativeHardwareSensorDescription(
        key="remaining_output_time",
        translation_key="native_hardware_remaining_output_time",
        measurement_key="remainOutTime",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
    NativeHardwareSensorDescription(
        key="rssi", translation_key="native_hardware_rssi", measurement_key="rssi",
        native_unit_of_measurement="dBm", device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT, entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
    ),
    NativeHardwareSensorDescription(
        key="available_energy_kwh", translation_key="native_hardware_available_energy",
        measurement_key="available_energy_kwh", native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        suggested_display_precision=2,
    ),
    NativeHardwareSensorDescription(
        key="roundtrip_efficiency_pct", translation_key="native_hardware_roundtrip_efficiency",
        measurement_key="roundtrip_efficiency_pct", native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT, entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=1,
    ),
    NativeHardwareSensorDescription(
        key="charged_energy_kwh", translation_key="native_hardware_charged_energy",
        measurement_key="charged_energy_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
    ),
    NativeHardwareSensorDescription(
        key="discharged_energy_kwh", translation_key="native_hardware_discharged_energy",
        measurement_key="discharged_energy_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
    ),
    NativeHardwareSensorDescription(
        key="pv_energy_kwh", translation_key="native_hardware_pv_energy",
        measurement_key="pv_energy_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
    ),
    NativeHardwareSensorDescription(
        key="switching_count", translation_key="native_hardware_switching_count",
        measurement_key="switching_count", entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
    ),
    NativeHardwareSensorDescription(
        key="heating_active", translation_key="native_hardware_heating", measurement_key="heating_active",
        device_class=SensorDeviceClass.ENUM, options=["on", "off"],
    ),
    NativeHardwareSensorDescription(
        key="hardware_soc_min", translation_key="native_hardware_soc_min", measurement_key="hardware_soc_min",
        native_unit_of_measurement=PERCENTAGE, suggested_display_precision=0,
    ),
    NativeHardwareSensorDescription(
        key="hardware_soc_max", translation_key="native_hardware_soc_max", measurement_key="hardware_soc_max",
        native_unit_of_measurement=PERCENTAGE, suggested_display_precision=0,
    ),
    NativeHardwareSensorDescription(
        key="pack_count", translation_key="native_hardware_pack_count", measurement_key="pack_count",
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=0,
    ),
    NativeHardwareSensorDescription(
        key="capacity_kwh", translation_key="native_hardware_capacity_kwh", measurement_key="capacity_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        suggested_display_precision=2,
    ),
    NativeHardwareSensorDescription(
        key="power_w", translation_key="native_hardware_power_w", measurement_key="power_w",
        native_unit_of_measurement=UnitOfPower.WATT, device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="offgrid_power_w", translation_key="native_hardware_offgrid_power_w", measurement_key="offgrid_power_w",
        native_unit_of_measurement=UnitOfPower.WATT, device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="smartMode",
        translation_key="native_hardware_setpoint_storage",
        measurement_key="smartMode",
        device_class=SensorDeviceClass.ENUM,
        options=["persistent_storage", "temporary_control", "unknown"],
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)

_DOCUMENTED_ZENDURE_STATUS_SENSORS = (
    ("dataReady", "native_hardware_data_ready", ["not_ready", "ready", "unknown"]),
    (
        "gridState",
        "native_hardware_grid_connection",
        ["disconnected", "connected", "unknown"],
    ),
    ("pvStatus", "native_hardware_pv_status", ["inactive", "active", "unknown"]),
    (
        "socStatus",
        "native_hardware_soc_calibration",
        ["normal", "calibrating", "unknown"],
    ),
    ("pass", "native_hardware_passthrough", ["inactive", "active", "unknown"]),
    (
        "reverseState",
        "native_hardware_reverse_flow",
        ["inactive", "active", "unknown"],
    ),
    (
        "gridOffMode",
        "native_hardware_offgrid_mode",
        ["standard", "economic", "disabled", "unknown"],
    ),
    ("is_error", "native_hardware_error_status", ["no_error", "error", "unknown"]),
)
_DOCUMENTED_ZENDURE_STATUS_KEYS = frozenset(
    item[0] for item in _DOCUMENTED_ZENDURE_STATUS_SENSORS
)

NATIVE_MAIN_SENSORS += tuple(
    NativeHardwareSensorDescription(
        key=key,
        translation_key=translation_key,
        measurement_key=key,
        device_class=SensorDeviceClass.ENUM,
        options=options,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    )
    for key, translation_key, options in _DOCUMENTED_ZENDURE_STATUS_SENSORS
)

_MPPT_POWER_PROPERTIES = tuple(f"solarPower{index}" for index in range(1, 7))

NATIVE_MAIN_SENSORS += tuple(
    NativeHardwareSensorDescription(
        key=key,
        name=key,
        measurement_key=key,
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    )
    for key in _MPPT_POWER_PROPERTIES
)

# Other raw properties stay disabled diagnostics until the user needs them;
# do not guess units, device classes, or enum semantics.
NATIVE_MAIN_SENSORS += tuple(
    NativeHardwareSensorDescription(
        key=key, name=key, measurement_key=key,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ) for key in RAW_MAIN_DIAGNOSTICS
    if key not in {
        "smartMode",
        "wifiState",
        "remainOutTime",
        *_DOCUMENTED_ZENDURE_STATUS_KEYS,
        *_MPPT_POWER_PROPERTIES,
    }
)

NATIVE_PACK_SENSORS = (
    NativeHardwareSensorDescription(
        key="status", translation_key="native_hardware_pack_status", measurement_key="status",
        device_class=SensorDeviceClass.ENUM, options=["idle", "charge", "discharge"],
    ),
    NativeHardwareSensorDescription(
        key="cell_delta_v", translation_key="native_hardware_cell_delta_v", measurement_key="cell_delta_v",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE, state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    *tuple(description for description in NATIVE_MAIN_SENSORS if description.key in {"capacity_kwh", "power_w", "heating_active"}),
    NativeHardwareSensorDescription(
        key="soc_pct", translation_key="native_hardware_soc_pct",
        measurement_key="soc_pct", native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="charge_power_w", translation_key="native_hardware_charge_power_w",
        measurement_key="charge_power_w", native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER, state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="discharge_power_w", translation_key="native_hardware_discharge_power_w",
        measurement_key="discharge_power_w", native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER, state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="voltage_v", translation_key="native_hardware_voltage_v",
        measurement_key="voltage_v",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    NativeHardwareSensorDescription(
        key="current_a", translation_key="native_hardware_current_a",
        measurement_key="current_a",
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    NativeHardwareSensorDescription(
        key="cell_min_v", translation_key="native_hardware_cell_min_v",
        measurement_key="cell_min_v",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    NativeHardwareSensorDescription(
        key="cell_max_v", translation_key="native_hardware_cell_max_v",
        measurement_key="cell_max_v",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    NativeHardwareSensorDescription(
        key="temperature_c", translation_key="native_hardware_cell_temperature_c",
        measurement_key="temperature_c",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    NativeHardwareSensorDescription(
        key="state_code", translation_key="native_hardware_state_code",
        measurement_key="state_code", entity_category=EntityCategory.DIAGNOSTIC,
    ),
    NativeHardwareSensorDescription(
        key="pack_type", translation_key="native_hardware_pack_type",
        measurement_key="pack_type", entity_category=EntityCategory.DIAGNOSTIC,
    ),
    NativeHardwareSensorDescription(
        key="fault_code", translation_key="native_hardware_fault_code",
        measurement_key="fault_code", entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    NativeHardwareSensorDescription(
        key="protection_active",
        translation_key="native_hardware_protection_active",
        measurement_key="protection_active",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    NativeHardwareSensorDescription(
        key="firmware", translation_key="native_hardware_firmware",
        source="firmware", entity_category=EntityCategory.DIAGNOSTIC,
    ),
    NativeHardwareSensorDescription(
        key="last_message", translation_key="native_hardware_last_message",
        source="last_message", device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)


_SENSOR_DESCRIPTIONS: tuple[ZendureSensorEntityDescription, ...] = (
    # --------------------------------------------------
    # SYSTEM STATUS
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="status",
        translation_key="status",
        runtime_key="status",
        device_class=SensorDeviceClass.ENUM,
        options=STATUS_ENUMS,
        icon="mdi:power-plug",
    ),
    ZendureSensorEntityDescription(
        key="ai_status",
        translation_key="ai_status",
        runtime_key="ai_status",
        device_class=SensorDeviceClass.ENUM,
        options=AI_STATUS_ENUMS,
        icon="mdi:robot",
    ),
    ZendureSensorEntityDescription(
        key="recommendation",
        translation_key="recommendation",
        runtime_key="recommendation",
        device_class=SensorDeviceClass.ENUM,
        options=RECO_ENUMS,
        icon="mdi:lightbulb-outline",
    ),
    ZendureSensorEntityDescription(
        key="fault_level_status",
        translation_key="fault_level_status",
        runtime_key="fault_level_status",
        device_class=SensorDeviceClass.ENUM,
        options=FAULT_LEVEL_ENUMS,
        icon="mdi:alert-circle-outline",
    ),

    # --------------------------------------------------
    # ACTION STATE
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="next_action_state",
        translation_key="next_action_state",
        runtime_key="next_action_state",
        device_class=SensorDeviceClass.ENUM,
        options=NEXT_ACTION_STATE_ENUMS,
        icon="mdi:clock-outline",
    ),
    ZendureSensorEntityDescription(
        key="next_action_time",
        translation_key="next_action_time",
        runtime_key="next_action_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-start",
    ),
    ZendureSensorEntityDescription(
        key="operation_plan",
        translation_key="operation_plan",
        runtime_key="operation_plan_status",
        device_class=SensorDeviceClass.ENUM,
        options=OPERATION_PLAN_STATUS_ENUMS,
        icon="mdi:calendar-clock",
    ),
    ZendureSensorEntityDescription(
        key="planned_next_action",
        translation_key="planned_next_action",
        runtime_key="planned_next_action",
        device_class=SensorDeviceClass.ENUM,
        options=PLANNED_OPERATION_ENUMS,
        icon="mdi:calendar-arrow-right",
    ),
    ZendureSensorEntityDescription(
        key="planned_next_action_time",
        translation_key="planned_next_action_time",
        runtime_key="planned_next_action_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-start",
    ),
    ZendureSensorEntityDescription(
        key="planned_next_action_end",
        translation_key="planned_next_action_end",
        runtime_key="planned_next_action_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-end",
    ),
    ZendureSensorEntityDescription(
        key="planned_charge_start",
        translation_key="planned_charge_start",
        runtime_key="planned_charge_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-start",
    ),
    ZendureSensorEntityDescription(
        key="planned_charge_end",
        translation_key="planned_charge_end",
        runtime_key="planned_charge_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-end",
    ),
    ZendureSensorEntityDescription(
        key="planned_discharge_start",
        translation_key="planned_discharge_start",
        runtime_key="planned_discharge_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:battery-arrow-down",
    ),
    ZendureSensorEntityDescription(
        key="planned_discharge_end",
        translation_key="planned_discharge_end",
        runtime_key="planned_discharge_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:battery-arrow-down-outline",
    ),
    
    ZendureSensorEntityDescription(
        key="strategy_state",
        translation_key="strategy_state",
        runtime_key="strategy_state",
        device_class=SensorDeviceClass.ENUM,
        options=STRATEGY_STATE_ENUMS,
        icon="mdi:strategy",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="visible_state",
        translation_key="visible_state",
        runtime_key="visible_state",
        device_class=SensorDeviceClass.ENUM,
        options=VISIBLE_STATE_ENUMS,
        icon="mdi:eye-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="automatic_weighting",
        translation_key="automatic_weighting",
        runtime_key="automatic_weighting",
        device_class=SensorDeviceClass.ENUM,
        options=AUTOMATIC_WEIGHTING_ENUMS,
        icon="mdi:tune-variant",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="strategic_reason",
        translation_key="strategic_reason",
        runtime_key="strategic_reason",
        device_class=SensorDeviceClass.ENUM,
        options=STRATEGIC_REASON_ENUMS,
        icon="mdi:head-question-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="technical_reason",
        translation_key="technical_reason",
        runtime_key="technical_reason",
        icon="mdi:cog-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="strategy_priority",
        translation_key="strategy_priority",
        runtime_key="strategy_priority",
        icon="mdi:sort-numeric-descending",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="source_reason",
        translation_key="source_reason",
        runtime_key="source_reason",
        device_class=SensorDeviceClass.ENUM,
        options=STRATEGY_REASON_ENUMS,
        icon="mdi:source-branch",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="source_action",
        translation_key="source_action",
        runtime_key="source_action",
        device_class=SensorDeviceClass.ENUM,
        options=SOURCE_ACTION_ENUMS,
        icon="mdi:play-box-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="source_ac_mode",
        translation_key="source_ac_mode",
        runtime_key="source_ac_mode",
        device_class=SensorDeviceClass.ENUM,
        options=SOURCE_AC_MODE_ENUMS,
        icon="mdi:swap-horizontal",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="charge_commit_active",
        translation_key="charge_commit_active",
        runtime_key="charge_commit_active",
        device_class=SensorDeviceClass.ENUM,
        options=BOOLEAN_STATE_ENUMS,
        icon="mdi:lock-check-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="charge_commit_type",
        translation_key="charge_commit_type",
        runtime_key="charge_commit_type",
        device_class=SensorDeviceClass.ENUM,
        options=CHARGE_COMMIT_TYPE_ENUMS,
        icon="mdi:battery-clock-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="charge_commit_reason",
        translation_key="charge_commit_reason",
        runtime_key="charge_commit_reason",
        device_class=SensorDeviceClass.ENUM,
        options=STRATEGY_REASON_ENUMS,
        icon="mdi:message-text-clock-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="charge_commit_source_reason",
        translation_key="charge_commit_source_reason",
        runtime_key="charge_commit_source_reason",
        device_class=SensorDeviceClass.ENUM,
        options=STRATEGY_REASON_ENUMS,
        icon="mdi:source-branch",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="charge_commit_target_soc",
        translation_key="charge_commit_target_soc",
        runtime_key="charge_commit_target_soc",
        native_unit_of_measurement="%",
        icon="mdi:battery-charging-80",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="charge_commit_started_at",
        translation_key="charge_commit_started_at",
        runtime_key="charge_commit_started_at",
        icon="mdi:clock-start",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="charge_commit_valid_until",
        translation_key="charge_commit_valid_until",
        runtime_key="charge_commit_valid_until",
        icon="mdi:clock-end",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="charge_commit_abort_reason",
        translation_key="charge_commit_abort_reason",
        runtime_key="charge_commit_abort_reason",
        device_class=SensorDeviceClass.ENUM,
        options=CHARGE_COMMIT_ABORT_REASON_ENUMS,
        icon="mdi:cancel",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="charge_commit_requested_power_w",
        translation_key="charge_commit_requested_power_w",
        runtime_key="charge_commit_requested_power_w",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        icon="mdi:flash",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="charge_commit_allow_pv_blend",
        translation_key="charge_commit_allow_pv_blend",
        runtime_key="charge_commit_allow_pv_blend",
        device_class=SensorDeviceClass.ENUM,
        options=BOOLEAN_STATE_ENUMS,
        icon="mdi:solar-power-variant",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="charge_source_allocation",
        translation_key="charge_source_allocation",
        runtime_key="charge_source_allocation_reason",
        device_class=SensorDeviceClass.ENUM,
        options=CHARGE_SOURCE_ALLOCATION_REASON_ENUMS,
        icon="mdi:transmission-tower-import",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),

    # --------------------------------------------------
    # ENGINE TRANSPARENCY
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="decision_reason",
        translation_key="decision_reason",
        runtime_key="decision_reason",
        device_class=SensorDeviceClass.ENUM,
        options=DECISION_REASON_ENUMS,
        icon="mdi:head-question-outline",
    ),
    ZendureSensorEntityDescription(
        key="shadow_allocation_status",
        translation_key="shadow_allocation_status",
        runtime_key="shadow_allocation_status",
        device_class=SensorDeviceClass.ENUM,
        options=SHADOW_ALLOCATION_STATUS_ENUMS,
        icon="mdi:transit-connection-variant",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="phase_export_limit_status",
        translation_key="phase_export_limit_status",
        runtime_key="phase_export_limit_status",
        device_class=SensorDeviceClass.ENUM,
        options=["disabled", "ok", "limiting", "fallback"],
        icon="mdi:transmission-tower-export",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="surplus_load_preview_status",
        translation_key="surplus_load_preview_status",
        runtime_key="surplus_load_preview_status",
        icon="mdi:power-plug-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="external_cooling_status",
        translation_key="external_cooling_status",
        runtime_key="external_cooling_status",
        device_class=SensorDeviceClass.ENUM,
        options=["not_configured", "idle", "cooling", "warning"],
        icon="mdi:fan",
    ),
    ZendureSensorEntityDescription(
        key="charge_strategy",
        translation_key="charge_strategy",
        runtime_key="charge_strategy",
        device_class=SensorDeviceClass.ENUM,
        options=CHARGE_STRATEGY_ENUMS,
        icon="mdi:strategy",
    ),
    ZendureSensorEntityDescription(
        key="adaptive_peak_active",
        translation_key="adaptive_peak_active",
        runtime_key="adaptive_peak_active",
        device_class=SensorDeviceClass.ENUM,
        options=BOOLEAN_STATE_ENUMS,
        icon="mdi:chart-line",
    ),
    ZendureSensorEntityDescription(
        key="engine_health",
        translation_key="engine_health",
        runtime_key="engine_health",
        icon="mdi:heart-pulse",
    ),

    # --------------------------------------------------
    # FORECAST TRANSPARENCY (V4.0.0, optional)
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="forecast_status",
        translation_key="forecast_status",
        runtime_key="forecast_status",
        device_class=SensorDeviceClass.ENUM,
        options=FORECAST_STATUS_ENUMS,
        icon="mdi:cloud-search-outline",
    ),
    ZendureSensorEntityDescription(
        key="pv_outlook",
        translation_key="pv_outlook",
        runtime_key="pv_outlook",
        device_class=SensorDeviceClass.ENUM,
        options=PV_OUTLOOK_ENUMS,
        icon="mdi:weather-partly-cloudy",
    ),
    ZendureSensorEntityDescription(
        key="forecast_remaining_today_kwh",
        translation_key="forecast_remaining_today_kwh",
        runtime_key="forecast_remaining_today_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:solar-power-variant",
    ),
    ZendureSensorEntityDescription(
        key="forecast_tomorrow_kwh",
        translation_key="forecast_tomorrow_kwh",
        runtime_key="forecast_tomorrow_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:weather-sunset-up",
    ),
    ZendureSensorEntityDescription(
        key="forecast_next_3h_kwh",
        translation_key="forecast_next_3h_kwh",
        runtime_key="forecast_next_3h_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:clock-fast",
    ),
    ZendureSensorEntityDescription(
        key="forecast_next_6h_kwh",
        translation_key="forecast_next_6h_kwh",
        runtime_key="forecast_next_6h_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:clock-outline",
    ),
    ZendureSensorEntityDescription(
        key="forecast_gross_remaining_today_kwh",
        translation_key="forecast_gross_remaining_today_kwh",
        runtime_key="forecast_gross_remaining_today_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:solar-power",
    ),
    ZendureSensorEntityDescription(
        key="forecast_gross_tomorrow_kwh",
        translation_key="forecast_gross_tomorrow_kwh",
        runtime_key="forecast_gross_tomorrow_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:weather-sunny",
    ),
    ZendureSensorEntityDescription(
        key="forecast_gross_next_3h_kwh",
        translation_key="forecast_gross_next_3h_kwh",
        runtime_key="forecast_gross_next_3h_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:clock-fast",
    ),
    ZendureSensorEntityDescription(
        key="forecast_gross_next_6h_kwh",
        translation_key="forecast_gross_next_6h_kwh",
        runtime_key="forecast_gross_next_6h_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:clock-outline",
    ),

    # --------------------------------------------------
    # LEARNED CHARGE-WINDOW PLANNING (V4.1.0)
    # visible main sensors
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="learned_planning_status",
        translation_key="learned_planning_status",
        runtime_key="learned_planning_status",
        device_class=SensorDeviceClass.ENUM,
        options=LEARNED_PLANNING_STATUS_ENUMS,
        icon="mdi:brain",
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_mode",
        translation_key="learned_planning_mode",
        runtime_key="learned_planning_mode",
        device_class=SensorDeviceClass.ENUM,
        options=LEARNED_PLANNING_MODE_ENUMS,
        icon="mdi:calendar-clock",
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_optimal_charge_start",
        translation_key="learned_planning_optimal_charge_start",
        runtime_key="learned_planning_optimal_charge_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-start",
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_deadline",
        translation_key="learned_planning_deadline",
        runtime_key="learned_planning_deadline",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-alert-outline",
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_required_charge_energy_kwh",
        translation_key="learned_planning_required_charge_energy_kwh",
        runtime_key="learned_planning_required_charge_energy_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:battery-plus-variant",
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_effective_window_minutes",
        translation_key="learned_planning_effective_window_minutes",
        runtime_key="learned_planning_effective_window_minutes",
        native_unit_of_measurement="min",
        icon="mdi:timer-outline",
    ),

    # --------------------------------------------------
    # LEARNED CHARGE-WINDOW PLANNING (V4.1.0)
    # diagnostic sensors
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="learned_planning_blocking_reason",
        translation_key="learned_planning_blocking_reason",
        runtime_key="learned_planning_blocking_reason",
        device_class=SensorDeviceClass.ENUM,
        options=LEARNED_PLANNING_BLOCKING_REASON_ENUMS,
        icon="mdi:alert-circle-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_history_days",
        translation_key="learned_planning_history_days",
        runtime_key="learned_planning_history_days",
        native_unit_of_measurement="d",
        icon="mdi:calendar-range",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_usable_days",
        translation_key="learned_planning_usable_days",
        runtime_key="learned_planning_usable_days",
        native_unit_of_measurement="d",
        icon="mdi:calendar-check-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_data_coverage",
        translation_key="learned_planning_data_coverage",
        runtime_key="learned_planning_data_coverage",
        native_unit_of_measurement="%",
        icon="mdi:database-check-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_sample_count",
        translation_key="learned_planning_sample_count",
        runtime_key="learned_planning_sample_count",
        icon="mdi:counter",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_expected_consumption_kwh",
        translation_key="learned_planning_expected_consumption_kwh",
        runtime_key="learned_planning_expected_consumption_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:home-lightning-bolt-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_available_battery_energy_kwh",
        translation_key="learned_planning_available_battery_energy_kwh",
        runtime_key="learned_planning_available_battery_energy_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:battery-high",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_reserve_margin_kwh",
        translation_key="learned_planning_reserve_margin_kwh",
        runtime_key="learned_planning_reserve_margin_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:shield-battery-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_forecast_adjustment_kwh",
        translation_key="learned_planning_forecast_adjustment_kwh",
        runtime_key="learned_planning_forecast_adjustment_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:weather-cloudy-alert",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_effective_charge_power_w",
        translation_key="learned_planning_effective_charge_power_w",
        runtime_key="learned_planning_effective_charge_power_w",
        native_unit_of_measurement="W",
        icon="mdi:ev-station",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_effective_window_slots",
        translation_key="learned_planning_effective_window_slots",
        runtime_key="learned_planning_effective_window_slots",
        icon="mdi:view-grid-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="learned_planning_window_score",
        translation_key="learned_planning_window_score",
        runtime_key="learned_planning_window_score",
        icon="mdi:chart-bell-curve",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_profile_typical_daily_consumption_kwh",
        translation_key="learned_profile_typical_daily_consumption_kwh",
        runtime_key="learned_profile_typical_daily_consumption_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:home-lightning-bolt-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_profile_average_house_load_w",
        translation_key="learned_profile_average_house_load_w",
        runtime_key="learned_profile_average_house_load_w",
        native_unit_of_measurement="W",
        icon="mdi:home-analytics",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_profile_current_slot_consumption_kwh",
        translation_key="learned_profile_current_slot_consumption_kwh",
        runtime_key="learned_profile_current_slot_consumption_kwh",
        native_unit_of_measurement="kWh",
        icon="mdi:clock-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="learned_profile_current_slot_average_w",
        translation_key="learned_profile_current_slot_average_w",
        runtime_key="learned_profile_current_slot_average_w",
        native_unit_of_measurement="W",
        icon="mdi:clock-fast",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),

    # --------------------------------------------------
    # PRICE TRANSPARENCY
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="price_daily_average",
        translation_key="price_daily_average",
        runtime_key="price_daily_average",
        icon="mdi:chart-line",
        state_class=SensorStateClass.MEASUREMENT,
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="current_peak_threshold",
        translation_key="current_peak_threshold",
        runtime_key="current_peak_threshold",
        icon="mdi:chart-bell-curve",
        state_class=SensorStateClass.MEASUREMENT,
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="current_valley_threshold",
        translation_key="current_valley_threshold",
        runtime_key="current_valley_threshold",
        icon="mdi:chart-bell-curve-cumulative",
        state_class=SensorStateClass.MEASUREMENT,
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economic_discharge_threshold",
        translation_key="economic_discharge_threshold",
        runtime_key="economic_discharge_threshold",
        icon="mdi:cash-clock",
        state_class=SensorStateClass.MEASUREMENT,
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="effective_discharge_threshold",
        translation_key="effective_discharge_threshold",
        runtime_key="effective_discharge_threshold",
        icon="mdi:chart-line-variant",
        state_class=SensorStateClass.MEASUREMENT,
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="house_load",
        translation_key="house_load",
        runtime_key="house_load",
        icon="mdi:home-lightning-bolt",
        native_unit_of_measurement="W",
    ),
    ZendureSensorEntityDescription(
        key="price_now",
        translation_key="price_now",
        runtime_key="price_now",
        icon="mdi:cash",
        state_class=SensorStateClass.MEASUREMENT,
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="feed_in_tariff",
        translation_key="feed_in_tariff",
        runtime_key="feed_in_tariff",
        icon="mdi:transmission-tower-export",
        state_class=SensorStateClass.MEASUREMENT,
        economics_device=True,
    ),

    # --------------------------------------------------
    # OFF-GRID / INSELSTECKDOSE (V4.2.x, optional)
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="offgrid_power_w",
        translation_key="offgrid_power_w",
        runtime_key="offgrid_power_w",
        native_unit_of_measurement="W",
        icon="mdi:power-socket-de",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="offgrid_mode",
        translation_key="offgrid_mode",
        runtime_key="offgrid_mode",
        device_class=SensorDeviceClass.ENUM,
        options=OFFGRID_MODE_ENUMS,
        icon="mdi:power-socket-de",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="offgrid_load_active",
        translation_key="offgrid_load_active",
        runtime_key="offgrid_load_active",
        device_class=SensorDeviceClass.ENUM,
        options=BOOLEAN_STATE_ENUMS,
        icon="mdi:power-plug-battery",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="offgrid_rule_reason",
        translation_key="offgrid_rule_reason",
        runtime_key="offgrid_rule_reason",
        device_class=SensorDeviceClass.ENUM,
        options=OFFGRID_RULE_REASON_ENUMS,
        icon="mdi:shield-power",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="offgrid_source_active",
        translation_key="offgrid_source_active",
        runtime_key="offgrid_source_active",
        device_class=SensorDeviceClass.ENUM,
        options=BOOLEAN_STATE_ENUMS,
        icon="mdi:solar-power-variant",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
        ZendureSensorEntityDescription(
        key="charge_source",
        translation_key="charge_source",
        runtime_key="charge_source",
        icon="mdi:source-branch",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="charge_price_applied",
        translation_key="charge_price_applied",
        runtime_key="charge_price_applied",
        icon="mdi:cash-clock",
        state_class=SensorStateClass.MEASUREMENT,
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="charge_grid_part_w",
        translation_key="charge_grid_part_w",
        runtime_key="charge_grid_part_w",
        native_unit_of_measurement="W",
        icon="mdi:transmission-tower-import",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="charge_pv_part_w",
        translation_key="charge_pv_part_w",
        runtime_key="charge_pv_part_w",
        native_unit_of_measurement="W",
        icon="mdi:solar-power-variant",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="charge_mixed_price_active",
        translation_key="charge_mixed_price_active",
        runtime_key="charge_mixed_price_active",
        device_class=SensorDeviceClass.ENUM,
        options=BOOLEAN_STATE_ENUMS,
        icon="mdi:scale-balance",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),

    # --------------------------------------------------
    # ECONOMICS
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="economics_daily_grid_charge_cost",
        translation_key="economics_daily_grid_charge_cost",
        runtime_key="economics_daily_grid_charge_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:transmission-tower-import",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_daily_pv_opportunity_cost",
        translation_key="economics_daily_pv_opportunity_cost",
        runtime_key="economics_daily_pv_opportunity_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:solar-power-variant",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_daily_export_revenue",
        translation_key="economics_daily_export_revenue",
        runtime_key="economics_daily_export_revenue",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:transmission-tower-export",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_daily_avoided_grid_import_cost",
        translation_key="economics_daily_avoided_grid_import_cost",
        runtime_key="economics_daily_avoided_grid_import_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:home-lightning-bolt-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_daily_battery_benefit",
        translation_key="economics_daily_battery_benefit",
        runtime_key="economics_daily_battery_benefit",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:battery-check-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_daily_native_pv_self_consumption_value",
        translation_key="economics_daily_native_pv_self_consumption_value",
        runtime_key="economics_daily_native_pv_self_consumption_value",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:home-lightning-bolt-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_grid_charge_cost",
        translation_key="economics_year_to_date_grid_charge_cost",
        runtime_key="economics_year_to_date_grid_charge_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:transmission-tower-import",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_pv_opportunity_cost",
        translation_key="economics_year_to_date_pv_opportunity_cost",
        runtime_key="economics_year_to_date_pv_opportunity_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:solar-power-variant",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_export_revenue",
        translation_key="economics_year_to_date_export_revenue",
        runtime_key="economics_year_to_date_export_revenue",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:transmission-tower-export",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_avoided_grid_import_cost",
        translation_key="economics_year_to_date_avoided_grid_import_cost",
        runtime_key="economics_year_to_date_avoided_grid_import_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:home-lightning-bolt-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_battery_benefit",
        translation_key="economics_year_to_date_battery_benefit",
        runtime_key="economics_year_to_date_battery_benefit",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:battery-check-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_native_pv_self_consumption_value",
        translation_key="economics_year_to_date_native_pv_self_consumption_value",
        runtime_key="economics_year_to_date_native_pv_self_consumption_value",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:home-lightning-bolt-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_economic_efficiency_pct",
        translation_key="economics_year_to_date_economic_efficiency_pct",
        runtime_key="economics_year_to_date_economic_efficiency_pct",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:finance",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_grid_charge_cost",
        translation_key="economics_total_grid_charge_cost",
        runtime_key="economics_total_grid_charge_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:transmission-tower-import",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_pv_opportunity_cost",
        translation_key="economics_total_pv_opportunity_cost",
        runtime_key="economics_total_pv_opportunity_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:solar-power-variant",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_export_revenue",
        translation_key="economics_total_export_revenue",
        runtime_key="economics_total_export_revenue",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:transmission-tower-export",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_avoided_grid_import_cost",
        translation_key="economics_total_avoided_grid_import_cost",
        runtime_key="economics_total_avoided_grid_import_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:home-lightning-bolt-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_battery_benefit",
        translation_key="economics_total_battery_benefit",
        runtime_key="economics_total_battery_benefit",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:battery-check-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_native_pv_self_consumption_value",
        translation_key="economics_total_native_pv_self_consumption_value",
        runtime_key="economics_total_native_pv_self_consumption_value",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:home-lightning-bolt-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_economic_efficiency_pct",
        translation_key="economics_total_economic_efficiency_pct",
        runtime_key="economics_total_economic_efficiency_pct",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:finance",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_daily_grid_to_battery_kwh",
        translation_key="economics_daily_grid_to_battery_kwh",
        runtime_key="economics_daily_grid_to_battery_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:battery-arrow-up-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_daily_pv_to_battery_kwh",
        translation_key="economics_daily_pv_to_battery_kwh",
        runtime_key="economics_daily_pv_to_battery_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-power-variant",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_daily_grid_export_kwh",
        translation_key="economics_daily_grid_export_kwh",
        runtime_key="economics_daily_grid_export_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:transmission-tower-export",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_daily_battery_to_home_kwh",
        translation_key="economics_daily_battery_to_home_kwh",
        runtime_key="economics_daily_battery_to_home_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:home-battery-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_daily_battery_to_grid_kwh",
        translation_key="economics_daily_battery_to_grid_kwh",
        runtime_key="economics_daily_battery_to_grid_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:battery-arrow-down-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_daily_native_pv_to_home_kwh",
        translation_key="economics_daily_native_pv_to_home_kwh",
        runtime_key="economics_daily_native_pv_to_home_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-power-variant",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_grid_to_battery_kwh",
        translation_key="economics_year_to_date_grid_to_battery_kwh",
        runtime_key="economics_year_to_date_grid_to_battery_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:battery-arrow-up-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_pv_to_battery_kwh",
        translation_key="economics_year_to_date_pv_to_battery_kwh",
        runtime_key="economics_year_to_date_pv_to_battery_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-power-variant",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_grid_export_kwh",
        translation_key="economics_year_to_date_grid_export_kwh",
        runtime_key="economics_year_to_date_grid_export_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:transmission-tower-export",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_battery_to_home_kwh",
        translation_key="economics_year_to_date_battery_to_home_kwh",
        runtime_key="economics_year_to_date_battery_to_home_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:home-battery-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_battery_to_grid_kwh",
        translation_key="economics_year_to_date_battery_to_grid_kwh",
        runtime_key="economics_year_to_date_battery_to_grid_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:battery-arrow-down-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_year_to_date_native_pv_to_home_kwh",
        translation_key="economics_year_to_date_native_pv_to_home_kwh",
        runtime_key="economics_year_to_date_native_pv_to_home_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-power-variant",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_grid_to_battery_kwh",
        translation_key="economics_total_grid_to_battery_kwh",
        runtime_key="economics_total_grid_to_battery_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:battery-arrow-up-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_pv_to_battery_kwh",
        translation_key="economics_total_pv_to_battery_kwh",
        runtime_key="economics_total_pv_to_battery_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-power-variant",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_grid_export_kwh",
        translation_key="economics_total_grid_export_kwh",
        runtime_key="economics_total_grid_export_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:transmission-tower-export",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_battery_to_home_kwh",
        translation_key="economics_total_battery_to_home_kwh",
        runtime_key="economics_total_battery_to_home_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:home-battery-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_battery_to_grid_kwh",
        translation_key="economics_total_battery_to_grid_kwh",
        runtime_key="economics_total_battery_to_grid_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:battery-arrow-down-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_total_native_pv_to_home_kwh",
        translation_key="economics_total_native_pv_to_home_kwh",
        runtime_key="economics_total_native_pv_to_home_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-power-variant",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_average_grid_charge_price",
        translation_key="economics_average_grid_charge_price",
        runtime_key="economics_average_grid_charge_price",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:transmission-tower-import",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_average_pv_opportunity_value",
        translation_key="economics_average_pv_opportunity_value",
        runtime_key="economics_average_pv_opportunity_value",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:solar-power-variant",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_average_battery_charge_price",
        translation_key="economics_average_battery_charge_price",
        runtime_key="economics_average_battery_charge_price",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:battery-charging-100",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_average_export_price",
        translation_key="economics_average_export_price",
        runtime_key="economics_average_export_price",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:transmission-tower-export",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_average_battery_discharge_value",
        translation_key="economics_average_battery_discharge_value",
        runtime_key="economics_average_battery_discharge_value",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:battery-arrow-down-outline",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="economics_average_native_pv_to_home_return",
        translation_key="economics_average_native_pv_to_home_return",
        runtime_key="economics_average_native_pv_to_home_return",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:solar-power-variant",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="autarky_now_pct",
        translation_key="autarky_now_pct",
        runtime_key="autarky_now_pct",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:home-percent",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="autarky_today_pct",
        translation_key="autarky_today_pct",
        runtime_key="autarky_today_pct",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:home-percent",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="autarky_week_pct",
        translation_key="autarky_week_pct",
        runtime_key="autarky_week_pct",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:home-percent",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="autarky_month_pct",
        translation_key="autarky_month_pct",
        runtime_key="autarky_month_pct",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:home-percent",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="autarky_quarter_pct",
        translation_key="autarky_quarter_pct",
        runtime_key="autarky_quarter_pct",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:home-percent",
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="autarky_year_pct",
        translation_key="autarky_year_pct",
        runtime_key="autarky_year_pct",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:home-percent",
        economics_device=True,
    ),

    # --------------------------------------------------
    # ECONOMICS
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="avg_charge_price",
        translation_key="avg_charge_price",
        runtime_key="avg_charge_price",
        icon="mdi:scale-balance",
        state_class=SensorStateClass.MEASUREMENT,
        economics_device=True,
    ),
    ZendureSensorEntityDescription(
        key="profit_eur",
        translation_key="profit_eur",
        runtime_key="profit_eur",
        icon="mdi:cash",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        economics_device=True,
    ),

    # --------------------------------------------------
    # CELL VOLTAGE (V3.5.0)
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="global_lowest_cell_voltage",
        translation_key="global_lowest_cell_voltage",
        runtime_key="global_lowest_cell_voltage",
        native_unit_of_measurement="V",
        icon="mdi:battery-heart-variant",
    ),
    ZendureSensorEntityDescription(
        key="cell_voltage_status",
        translation_key="cell_voltage_status",
        runtime_key="cell_voltage_status",
        device_class=SensorDeviceClass.ENUM,
        options=CELL_VOLTAGE_STATUS_ENUMS,
        icon="mdi:battery-alert-variant-outline",
    ),
    ZendureSensorEntityDescription(
        key="cell_voltage_soc_plausibility",
        translation_key="cell_voltage_soc_plausibility",
        runtime_key="cell_voltage_soc_plausibility",
        device_class=SensorDeviceClass.ENUM,
        options=CELL_VOLTAGE_SOC_PLAUSIBILITY_ENUMS,
        icon="mdi:battery-sync",
    ),
    ZendureSensorEntityDescription(
        key="cell_voltage_emergency_active",
        translation_key="cell_voltage_emergency_active",
        runtime_key="cell_voltage_emergency_active",
        device_class=SensorDeviceClass.ENUM,
        options=BOOLEAN_STATE_ENUMS,
        icon="mdi:battery-sync-outline",
    ),
    ZendureSensorEntityDescription(
        key="cell_voltage_discharge_blocked",
        translation_key="cell_voltage_discharge_blocked",
        runtime_key="cell_voltage_discharge_blocked",
        device_class=SensorDeviceClass.ENUM,
        options=BOOLEAN_STATE_ENUMS,
        icon="mdi:battery-lock",
    ),

    # --------------------------------------------------
    # DEBUG RECORDING (V4.4.0)
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="debug_recording_active",
        translation_key="debug_recording_active",
        runtime_key="debug_recording_active",
        device_class=SensorDeviceClass.ENUM,
        options=BOOLEAN_STATE_ENUMS,
        icon="mdi:bug-play-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="debug_recording_ends_at",
        translation_key="debug_recording_ends_at",
        runtime_key="debug_recording_ends_at",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:timer-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="debug_sample_count",
        translation_key="debug_sample_count",
        runtime_key="debug_sample_count",
        icon="mdi:counter",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="debug_last_package",
        translation_key="debug_last_package",
        runtime_key="debug_last_package",
        icon="mdi:file-code-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="debug_last_error",
        translation_key="debug_last_error",
        runtime_key="debug_last_error",
        icon="mdi:bug-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),

    # --------------------------------------------------
    # DEVICE / MODE
    # --------------------------------------------------
    ZendureSensorEntityDescription(
        key="device_profile",
        translation_key="device_profile",
        runtime_key="device_profile",
        device_class=SensorDeviceClass.ENUM,
        options=DEVICE_PROFILE_ENUMS,
        icon="mdi:battery-outline",
    ),
    ZendureSensorEntityDescription(
        key="season_mode",
        translation_key="season_mode",
        runtime_key="season_mode",
        device_class=SensorDeviceClass.ENUM,
        options=SEASON_MODE_ENUMS,
        icon="mdi:tune-variant",
    ),
    ZendureSensorEntityDescription(
        key="soc_limit_status",
        translation_key="soc_limit_status",
        runtime_key="soc_limit_status",
        device_class=SensorDeviceClass.ENUM,
        options=SOC_LIMIT_ENUMS,
        icon="mdi:shield-alert-outline",
    ),
)


# V4.4.0: Deep technical diagnostics now live in bounded JSON packages instead
# of permanent Recorder-facing entities. Keep the five sparse recording status
# sensors and the live shadow-allocation status required by the portal.
DEBUG_STATUS_SENSOR_KEYS = frozenset(
    {
        "debug_recording_active",
        "debug_recording_ends_at",
        "debug_sample_count",
        "debug_last_package",
        "debug_last_error",
    }
)

RETIRED_DIAGNOSTIC_SENSOR_KEYS = frozenset(
    description.key
    for description in _SENSOR_DESCRIPTIONS
    if description.entity_category == EntityCategory.DIAGNOSTIC
    and description.key not in DEBUG_STATUS_SENSOR_KEYS
    and description.key not in {
        "shadow_allocation_status",
        "surplus_load_preview_status",
        "phase_export_limit_status",
    }
)

SENSORS: tuple[ZendureSensorEntityDescription, ...] = tuple(
    description
    for description in _SENSOR_DESCRIPTIONS
    if description.key not in RETIRED_DIAGNOSTIC_SENSOR_KEYS
)

# V5-only full-charge maintenance entities stay outside the frozen V4.6
# description tuple so existing entity identity remains provably unchanged.
SENSORS += (
    ZendureSensorEntityDescription(
        key="grid_power",
        translation_key="grid_power",
        runtime_key="grid_power_w",
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:transmission-tower",
        suggested_display_precision=0,
    ),
    ZendureSensorEntityDescription(
        key="full_charge_maintenance_state",
        translation_key="full_charge_maintenance_state",
        runtime_key="full_charge_maintenance_state",
        device_class=SensorDeviceClass.ENUM,
        options=[item.value for item in MaintenanceState],
        icon="mdi:battery-sync-outline",
    ),
    ZendureSensorEntityDescription(
        key="full_charge_maintenance_active",
        translation_key="full_charge_maintenance_active",
        runtime_key="full_charge_maintenance_active",
        device_class=SensorDeviceClass.ENUM,
        options=BOOLEAN_STATE_ENUMS,
        icon="mdi:battery-arrow-up-outline",
    ),
    ZendureSensorEntityDescription(
        key="full_charge_maintenance_next_recommended",
        translation_key="full_charge_maintenance_next_recommended",
        runtime_key="full_charge_maintenance_next_recommended",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:calendar-clock-outline",
    ),
    ZendureSensorEntityDescription(
        key="full_charge_maintenance_last_confirmed",
        translation_key="full_charge_maintenance_last_confirmed",
        runtime_key="full_charge_maintenance_last_confirmed",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:battery-check-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="full_charge_maintenance_window",
        translation_key="full_charge_maintenance_window",
        runtime_key="full_charge_maintenance_window",
        device_class=SensorDeviceClass.ENUM,
        options=[item.value for item in MaintenanceWindow],
        icon="mdi:weather-sunset-up",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="full_charge_maintenance_block_reason",
        translation_key="full_charge_maintenance_block_reason",
        runtime_key="full_charge_maintenance_block_reason",
        device_class=SensorDeviceClass.ENUM,
        options=[item.value for item in MaintenanceBlockReason],
        icon="mdi:battery-alert-variant-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)

SHELLY_PRO_3EM_PHASE_SENSORS = (
    ZendureSensorEntityDescription(
        key="grid_phase_a_power",
        translation_key="grid_phase_a_power",
        runtime_key="grid_phase_a_power_w",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:alpha-a-circle-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
    ),
    ZendureSensorEntityDescription(
        key="grid_phase_b_power",
        translation_key="grid_phase_b_power",
        runtime_key="grid_phase_b_power_w",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:alpha-b-circle-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
    ),
    ZendureSensorEntityDescription(
        key="grid_phase_c_power",
        translation_key="grid_phase_c_power",
        runtime_key="grid_phase_c_power_w",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:alpha-c-circle-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
    ),
)

KSEM_PHASE_SENSORS = (
    replace(SHELLY_PRO_3EM_PHASE_SENSORS[0], translation_key="ksem_phase_a_power"),
    replace(SHELLY_PRO_3EM_PHASE_SENSORS[1], translation_key="ksem_phase_b_power"),
    replace(SHELLY_PRO_3EM_PHASE_SENSORS[2], translation_key="ksem_phase_c_power"),
)

NATIVE_ZENDURE_SENSOR_KEYS = frozenset(
    {
        "native_zendure_status",
        "native_zendure_bootstrap_source",
        "native_zendure_control",
        "native_zendure_device_count",
        "native_zendure_message_count",
        "native_zendure_last_message",
        "native_zendure_last_capture",
        "native_zendure_error",
        "native_zendure_watchdog",
    }
)

SENSORS += (
    ZendureSensorEntityDescription(
        key="native_zendure_bootstrap_source",
        translation_key="native_zendure_bootstrap_source",
        runtime_key="native_zendure_bootstrap_source",
        device_class=SensorDeviceClass.ENUM,
        options=["unknown", "cloud", "local_verified"],
        icon="mdi:lan-connect",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="native_zendure_status",
        translation_key="native_zendure_status",
        runtime_key="native_zendure_status",
        device_class=SensorDeviceClass.ENUM,
        options=["disabled", "discovering", "connecting", "capturing", "observing", "error"],
        icon="mdi:cloud-search-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="native_zendure_control",
        translation_key="native_zendure_control",
        runtime_key="native_zendure_control",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "disabled_zha_active",
            "native_transport_not_ready",
            "native_local_handover_cloud_active",
            "native_cloud_mqtt_active",
            "native_zensdk_active",
            "native_local_mqtt_active",
            "native_local_unsupported",
        ],
        icon="mdi:shield-lock-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="native_zendure_device_count",
        translation_key="native_zendure_device_count",
        runtime_key="native_zendure_device_count",
        icon="mdi:battery-multiple",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="native_zendure_message_count",
        translation_key="native_zendure_message_count",
        runtime_key="native_zendure_message_count",
        icon="mdi:message-processing-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="native_zendure_last_message",
        translation_key="native_zendure_last_message",
        runtime_key="native_zendure_last_message",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-check-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    ZendureSensorEntityDescription(
        key="native_zendure_last_capture",
        translation_key="native_zendure_last_capture",
        runtime_key="native_zendure_last_capture",
        icon="mdi:file-download-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="native_zendure_error",
        translation_key="native_zendure_error",
        runtime_key="native_zendure_error",
        icon="mdi:alert-circle-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    ZendureSensorEntityDescription(
        key="native_zendure_watchdog",
        translation_key="native_zendure_watchdog",
        runtime_key="native_zendure_watchdog",
        device_class=SensorDeviceClass.ENUM,
        options=["online", "degraded", "offline", "not_supported", "unknown"],
        icon="mdi:lan-check",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)

# V5.2 training lifecycle entities are separate from the frozen V4.6 set.
SENSORS += (
    TrainingSensorEntityDescription(
        key="regulation_training_active",
        translation_key="regulation_training_active",
        runtime_key="regulation_training_active",
        device_class=SensorDeviceClass.ENUM,
        options=BOOLEAN_STATE_ENUMS,
        icon="mdi:brain",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    TrainingSensorEntityDescription(
        key="regulation_training_sample_count",
        translation_key="regulation_training_sample_count",
        runtime_key="regulation_training_sample_count",
        icon="mdi:counter",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    TrainingSensorEntityDescription(
        key="regulation_training_saved_sessions",
        translation_key="regulation_training_saved_sessions",
        runtime_key="regulation_training_saved_sessions",
        icon="mdi:archive-check-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    TrainingSensorEntityDescription(
        key="regulation_training_result",
        translation_key="regulation_training_result",
        runtime_key="regulation_training_result",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "not_trained",
            "training",
            "candidate_proposed",
            "no_improvement",
            "insufficient_data",
            "interrupted",
        ],
        icon="mdi:chart-box-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    add_entities: AddEntitiesCallback,
) -> None:
    entity_registry = er.async_get(hass)
    for key in RETIRED_DIAGNOSTIC_SENSOR_KEYS:
        unique_id = f"{DOMAIN}_{entry.entry_id}_{key}"
        entity_id = entity_registry.async_get_entity_id("sensor", DOMAIN, unique_id)
        if entity_id is not None:
            entity_registry.async_remove(entity_id)

    coordinator = hass.data[DOMAIN][entry.entry_id]
    device_registry = dr.async_get(hass)
    integration_device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
    )
    entities = [
        ZendureSmartFlowSensor(
            entry,
            coordinator,
            description,
        )
        for description in SENSORS
    ]
    # Each configured group gets its own virtual device. Existing integration
    # and physical-device entities retain their original registry identities.
    from .battery_groups import reconcile_group_config
    from .const import CONF_BATTERY_GROUPS

    try:
        groups = reconcile_group_config(entry.options.get(CONF_BATTERY_GROUPS))["groups"]
    except (TypeError, ValueError):
        groups = {}
    for group_id, group in groups.items():
        entities.extend(
            BatteryGroupSystemSensor(entry, coordinator, group_id, group["name"], description)
            for description in NATIVE_MAIN_SENSORS
            if description.key in GROUP_METRIC_KEYS
        )
        entities.extend(
            BatteryGroupSystemSensor(
                entry, coordinator, group_id, group["name"],
                replace(description, key=group_key),
            )
            for description in NATIVE_PACK_SENSORS
            for pack_key, group_key in (
                ("temperature_c", "battery_max_temperature_c"),
                ("cell_min_v", "battery_min_cell_voltage_v"),
            )
            if description.key == pack_key
        )
        entities.extend(
            BatteryGroupSystemSensor(
                entry, coordinator, group_id, group["name"],
                replace(description, key="system_max_temperature_c",
                        translation_key="group_system_max_temperature_c"),
            )
            for description in NATIVE_MAIN_SENSORS
            if description.key == "temperature_c"
        )
    if coordinator.entities.grid_mode in (*GRID_MODE_SHELLY_PRO_3EM_OPTIONS, GRID_MODE_KSEM):
        entities.extend(
            ZendureSmartFlowSensor(
                entry, coordinator,
                description,
            )
            for description in (KSEM_PHASE_SENSORS if coordinator.entities.grid_mode == GRID_MODE_KSEM else SHELLY_PRO_3EM_PHASE_SENSORS)
        )
    add_entities(entities)

    known_native_entities: set[tuple[str, str, str]] = set()
    entity_registry = er.async_get(hass)
    optional_registry_initialized = False

    async def refresh_dashboard_native_sources() -> None:
        """Refresh entity IDs after native Zendure sensors are first discovered."""

        from .dashboard import async_update_dashboard_panel

        await async_update_dashboard_panel(hass)

    def add_discovered_native_entities() -> None:
        nonlocal optional_registry_initialized
        discovered = []
        for system in coordinator.native_zendure.hardware_overview():
            firmware = _measured_value(getattr(system, "firmware", None))
            device_registry.async_get_or_create(
                config_entry_id=entry.entry_id,
                identifiers={native_main_device_identifier(system.public_id)},
                name=native_device_name(system.display_name, system.model),
                manufacturer="Zendure",
                model=system.model or "Unknown Zendure system",
                serial_number=system.serial_number,
                sw_version=str(firmware) if firmware is not None else None,
                via_device_id=integration_device.id,
            )
            for description in NATIVE_MAIN_SENSORS:
                available = optional_native_main_sensor_available(
                    system, description.key
                )
                if description.key in OPTIONAL_NATIVE_MAIN_SENSOR_KEYS:
                    unique_id = native_hardware_unique_id(
                        entry.entry_id,
                        "main",
                        system.public_id,
                        description.key,
                    )
                    entity_id = entity_registry.async_get_entity_id(
                        "sensor", DOMAIN, unique_id
                    )
                    if entity_id is not None:
                        registered = entity_registry.async_get(entity_id)
                        action = optional_native_sensor_registry_action(
                            available=available,
                            disabled_by_integration=(
                                registered is not None
                                and registered.disabled_by
                                is er.RegistryEntryDisabler.INTEGRATION
                            ),
                            enabled=(
                                registered is not None
                                and registered.disabled_by is None
                            ),
                            initializing=not optional_registry_initialized,
                        )
                        if action == "enable":
                            entity_registry.async_update_entity(
                                entity_id, disabled_by=None
                            )
                        elif action == "disable":
                            entity_registry.async_update_entity(
                                entity_id,
                                disabled_by=er.RegistryEntryDisabler.INTEGRATION,
                            )
                key = ("main", system.public_id, description.key)
                if key not in known_native_entities:
                    known_native_entities.add(key)
                    effective_description = (
                        replace(
                            description,
                            entity_registry_enabled_default=available,
                        )
                        if description.key in OPTIONAL_NATIVE_MAIN_SENSOR_KEYS
                        else description
                    )
                    discovered.append(NativeZendureHardwareSensor(
                        entry,
                        coordinator,
                        kind="main",
                        public_id=system.public_id,
                        parent_public_id=None,
                        description=effective_description,
                    ))
            for pack in system.packs:
                for description in NATIVE_PACK_SENSORS:
                    key = ("pack", pack.public_id, description.key)
                    if key not in known_native_entities:
                        known_native_entities.add(key)
                        discovered.append(NativeZendureHardwareSensor(
                            entry,
                            coordinator,
                            kind="pack",
                            public_id=pack.public_id,
                            parent_public_id=system.public_id,
                            description=description,
                        ))
        if discovered:
            add_entities(discovered)
            if any(
                entity._kind == "main"
                and entity.entity_description.key in {"charge_power_w", "discharge_power_w"}
                for entity in discovered
            ):
                # Native hardware is discovered after the initial dashboard setup;
                # rebuild its source map once so live charge/discharge sensors are linked.
                hass.async_create_task(refresh_dashboard_native_sources())
        optional_registry_initialized = True

    add_discovered_native_entities()
    unsubscribe = coordinator.async_add_listener(add_discovered_native_entities)
    if hasattr(entry, "async_on_unload"):
        entry.async_on_unload(unsubscribe)


class BatteryGroupSystemSensor(CoordinatorEntity, SensorEntity):
    """A read-only aggregate belonging to one configured battery group."""

    _attr_has_entity_name = True

    def __init__(self, entry, coordinator, group_id, group_name, description):
        super().__init__(coordinator)
        self.entity_description = description
        self._group_id = group_id
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_group_{group_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_group_{group_id}")},
            name=f"{group_name} · BSFAI",
            manufacturer=INTEGRATION_MANUFACTURER,
            model=virtual_device_model(coordinator.hass.config.language),
            sw_version=INTEGRATION_VERSION,
            via_device_id=_device_id_for_identifiers(
                coordinator.hass, {(DOMAIN, entry.entry_id)}, entry.entry_id
            ),
        )

    @property
    def native_value(self):
        details = (self.coordinator.data or {}).get("details") or {}
        group = (details.get("group_system_metrics") or {}).get(self._group_id) or {}
        return group.get(self.entity_description.key)

    @property
    def extra_state_attributes(self):
        details = (self.coordinator.data or {}).get("details") or {}
        group = (details.get("group_system_metrics") or {}).get(self._group_id) or {}
        attributes = {
            "member_count": group.get("member_count"),
            "missing_member_count": group.get("missing_member_count"),
        }
        if self.entity_description.key == "system_max_temperature_c":
            attributes.update(group.get("system_temperature_details") or {})
        return attributes


class NativeZendureHardwareSensor(CoordinatorEntity, SensorEntity):
    """One native value attached to its physical Zendure HA device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        entry,
        coordinator,
        *,
        kind: str,
        public_id: str,
        parent_public_id: str | None,
        description: NativeHardwareSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._entry = entry
        self._kind = kind
        self._public_id = public_id
        self._parent_public_id = parent_public_id
        self._remaining_output_time = RemainingOutputTime()
        self._display_value_grace = NativeDisplayValueGrace(
            NATIVE_HARDWARE_DISPLAY_GRACE_SECONDS
        )
        self._display_grace_enabled = False
        self._display_value_is_stale = False
        self._display_grace_cancel = None
        self._attr_unique_id = native_hardware_unique_id(
            entry.entry_id,
            kind,
            public_id,
            description.key,
        )
        item = self._item()
        if kind == "main":
            firmware = _measured_value(getattr(item, "firmware", None))
            self._attr_device_info = DeviceInfo(
                identifiers={native_main_device_identifier(public_id)},
                name=(
                    native_device_name(item.display_name, item.model)
                    if item else "Zendure system"
                ),
                manufacturer="Zendure",
                model=(item.model or "Unknown Zendure system") if item else None,
                serial_number=item.serial_number if item else None,
                sw_version=str(firmware) if firmware is not None else None,
                via_device_id=_device_id_for_identifiers(
                    coordinator.hass,
                    {(DOMAIN, entry.entry_id)},
                    entry.entry_id,
                ),
            )
        else:
            firmware = _measured_value(getattr(item, "firmware", None))
            parent = self._parent_system()
            pack_number = (
                next(
                    (
                        index
                        for index, pack in enumerate(parent.packs, start=1)
                        if pack.public_id == public_id
                    ),
                    1,
                )
                if parent is not None
                else 1
            )
            parent_name = (
                native_device_name(parent.display_name, parent.model)
                if parent is not None else "Zendure"
            )
            serial_suffix = native_serial_suffix(
                item.serial_number if item else None
            )
            serial_label = f" · SN {serial_suffix}" if serial_suffix else ""
            self._attr_device_info = DeviceInfo(
                identifiers={native_pack_device_identifier(public_id)},
                name=(
                    f"{parent_name} "
                    f"{_battery_pack_label(coordinator.hass.config.language)} "
                    f"{pack_number}{serial_label}"
                ),
                manufacturer="Zendure",
                model=(item.pack_model or "Unknown battery pack") if item else None,
                serial_number=item.serial_number if item else None,
                sw_version=str(firmware) if firmware is not None else None,
                via_device_id=_device_id_for_identifiers(
                    coordinator.hass,
                    native_main_device_identifier(parent_public_id),
                    entry.entry_id,
                ),
            )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel_display_grace_timer)

    @callback
    def _handle_coordinator_update(self) -> None:
        super()._handle_coordinator_update()
        if self._display_value_is_stale:
            self._schedule_display_grace_expiry()
        else:
            self._cancel_display_grace_timer()

    def _schedule_display_grace_expiry(self) -> None:
        remaining = self._display_value_grace.remaining_seconds(
            now_monotonic=time.monotonic()
        )
        if remaining is None:
            self._cancel_display_grace_timer()
            if self._display_value_is_stale:
                self._display_value_is_stale = False
                self.async_write_ha_state()
            return
        self._cancel_display_grace_timer()
        self._display_grace_cancel = async_call_later(
            self.hass,
            remaining,
            self._handle_display_grace_expired,
        )

    @callback
    def _handle_display_grace_expired(self, _now) -> None:
        self._display_grace_cancel = None
        # A timer can fire slightly before the monotonic deadline.
        remaining = self._display_value_grace.remaining_seconds(
            now_monotonic=time.monotonic()
        )
        if remaining is not None:
            self._schedule_display_grace_expiry()
            return
        self._display_value_is_stale = False
        self.async_write_ha_state()

    def _cancel_display_grace_timer(self) -> None:
        if self._display_grace_cancel is not None:
            self._display_grace_cancel()
            self._display_grace_cancel = None

    def _parent_system(self):
        for system in self.coordinator.native_zendure.entity_hardware_overview():
            if system.public_id == self._parent_public_id:
                return system
        return None

    def _pack_display_direction(self, item):
        """Return a display-only estimate for a sparse legacy pack report."""
        if self._kind != "pack" or item is None:
            return None
        parent = self._parent_system()
        if parent is None:
            return None
        return infer_pack_display_direction(
            model=parent.model,
            online=parent.online,
            system=parent.measurements,
            pack=item.measurements,
            now=dt_util.utcnow(),
        )

    def _pack_display_measurement(self, item, measured):
        key = self.entity_description.measurement_key
        if self._kind != "pack" or key not in {
            "charge_power_w", "discharge_power_w", "power_w", "status"
        }:
            return measured
        estimate = self._pack_display_direction(item)
        if estimate is None:
            return measured
        value = {
            "charge_power_w": estimate.charge_w,
            "discharge_power_w": estimate.discharge_w,
            "power_w": estimate.discharge_w - estimate.charge_w,
            "status": "charge" if estimate.charge_w > 0 else "discharge",
        }[key]
        return MeasuredValue.available(value, observed_at=estimate.observed_at)

    def _measurement_display_state(
        self,
        measured,
        *,
        allow_grace: bool = True,
        missing_item: bool = False,
    ) -> NativeDisplayValueState:
        parent = self._parent_system() if self._kind == "pack" else self._item()
        selected_zensdk = bool(
            parent is not None
            and getattr(parent.selected_transport, "value", None) == "zensdk"
        )

        if not allow_grace:
            self._display_value_is_stale = False
            self._display_value_grace.reset()
            self._display_grace_enabled = False
            if measured is not None and measured.valid:
                return NativeDisplayValueState(True, measured.value)
            if legacy_display_retains_stale_value(parent, measured):
                return NativeDisplayValueState(True, measured.value)
            return NativeDisplayValueState(False, None)

        if selected_zensdk:
            self._display_grace_enabled = True
            if measured is not None and measured.valid:
                state = self._display_value_grace.update(
                    measured.value,
                    valid=True,
                    transient_failure=False,
                    now_monotonic=time.monotonic(),
                )
            elif legacy_display_retains_stale_value(parent, measured):
                self._display_value_grace.reset()
                state = NativeDisplayValueState(True, measured.value)
            else:
                transient_failure = missing_item or (
                    measured is not None
                    and measured.validity in {
                        ValueValidity.OFFLINE,
                        ValueValidity.STALE,
                    }
                )
                state = self._display_value_grace.update(
                    None,
                    valid=False,
                    transient_failure=transient_failure,
                    now_monotonic=time.monotonic(),
                )
            self._display_value_is_stale = state.stale
            return state

        if missing_item and self._display_grace_enabled:
            state = self._display_value_grace.update(
                None,
                valid=False,
                transient_failure=True,
                now_monotonic=time.monotonic(),
            )
            self._display_value_is_stale = state.stale
            return state

        self._display_value_grace.reset()
        self._display_grace_enabled = False
        self._display_value_is_stale = False
        if measured is not None and measured.valid:
            return NativeDisplayValueState(True, measured.value)
        if legacy_display_retains_stale_value(parent, measured):
            return NativeDisplayValueState(True, measured.value)
        return NativeDisplayValueState(False, None)

    def _measurement_available_for_display(
        self,
        measured,
        *,
        allow_grace: bool = True,
    ) -> bool:
        return self._measurement_display_state(
            measured,
            allow_grace=allow_grace,
        ).available

    def _measurement_value_for_display(self, measured):
        state = self._measurement_display_state(measured)
        return state.value if state.available else None

    def _item(self):
        for system in self.coordinator.native_zendure.entity_hardware_overview():
            if self._kind == "main" and system.public_id == self._public_id:
                return system
            if self._kind == "pack":
                for pack in system.packs:
                    if pack.public_id == self._public_id:
                        return pack
        return None

    @property
    def extra_state_attributes(self):
        item = self._item()
        attributes = {}
        if self._kind == "pack" and self.entity_description.measurement_key in {
            "charge_power_w", "discharge_power_w", "power_w", "status"
        }:
            estimate = self._pack_display_direction(item)
            if estimate is not None:
                attributes["direction_source"] = estimate.source
                attributes["direction_confidence"] = estimate.confidence
        if self._kind == "main" and item is not None:
            attributes["v4_migration_binding"] = (
                "confirmed" if item.migration_bound else "not_bound"
            )
            if self.entity_description.key == "switching_count":
                estimate = item.measurements.get("switching_count_is_estimate")
                attributes["estimated"] = bool(
                    estimate is not None and estimate.valid and estimate.value
                )
            if self.entity_description.key == "smartMode":
                measured = item.measurements.get("smartMode")
                raw_value = _measured_value(measured)
                state = smart_mode_state(raw_value)
                attributes.update(
                    {
                        "raw_value": raw_value,
                        "writes_to_flash": (
                            True if state == "persistent_storage"
                            else False if state == "temporary_control"
                            else None
                        ),
                        "restored_after_device_restart": (
                            True if state == "temporary_control"
                            else False if state == "persistent_storage"
                            else None
                        ),
                    }
                )
        if self._display_value_is_stale:
            attributes["display_stale"] = True
        return attributes or None

    def _remaining_output_minutes(self, item, measured) -> int | None:
        """Return the device's remaining discharge minutes, only while discharging.

        The value is meaningful only during discharge. When charging, idle, or
        reported as zero/invalid, the estimate carries no usable meaning, so the
        entity stays unavailable rather than pointing at ``now``.
        """

        discharge = item.measurements.get("discharge_power_w")
        return self._remaining_output_time.remaining_minutes(
            _measured_value(measured),
            _measured_value(discharge),
            estimate_available=self._measurement_available_for_display(
                measured,
                allow_grace=False,
            ),
            discharge_available=(
                discharge is not None and discharge.valid
            ),
        )

    def _remaining_output_timestamp(self, item, measured):
        """Absolute "battery empty at" time, stepping only when minutes change."""

        minutes = self._remaining_output_minutes(item, measured)
        return self._remaining_output_time.timestamp(
            minutes,
            now=dt_util.utcnow(),
        )

    @property
    def available(self) -> bool:
        item = self._item()
        if item is None:
            if self.entity_description.source in {"measurement", "firmware"}:
                return self._measurement_display_state(
                    None,
                    missing_item=True,
                ).available
            return False
        description = self.entity_description
        if description.source == "measurement":
            measured = item.measurements.get(description.measurement_key)
            measured = self._pack_display_measurement(item, measured)
            if (
                description.measurement_key == "localAPIEnable"
                and (measured is None or not measured.valid)
                and item.selected_transport.value == "zensdk"
            ):
                return True
            if description.measurement_key == "remainOutTime":
                return self._remaining_output_minutes(item, measured) is not None
            return self._measurement_available_for_display(measured)
        if description.source == "firmware":
            return self._measurement_available_for_display(item.firmware)
        if description.source == "product_id":
            return item.product_id is not None
        if description.source == "profile":
            return item.profile_key is not None
        if description.source == "last_message":
            return item.last_message_at is not None
        if description.source == "zensdk_ip_address":
            return item.zensdk_ip_address is not None
        return True

    @property
    def native_value(self):
        item = self._item()
        if item is None:
            if self.entity_description.source in {"measurement", "firmware"}:
                state = self._measurement_display_state(
                    None,
                    missing_item=True,
                )
                return state.value if state.available else None
            return None
        source = self.entity_description.source
        if source == "measurement":
            measured = item.measurements.get(self.entity_description.measurement_key)
            measured = self._pack_display_measurement(item, measured)
            if self.entity_description.measurement_key == "smartMode":
                return smart_mode_state(
                    self._measurement_value_for_display(measured)
                )
            if self.entity_description.measurement_key == "wifiState":
                raw_value = self._measurement_value_for_display(measured)
                if raw_value == 1:
                    return "connected"
                if raw_value == 0:
                    return "disconnected"
                return "unknown"
            if self.entity_description.measurement_key == "remainOutTime":
                return self._remaining_output_timestamp(item, measured)
            if (
                self.entity_description.measurement_key
                in _DOCUMENTED_ZENDURE_STATUS_KEYS
            ):
                return zendure_documented_status_state(
                    self.entity_description.measurement_key,
                    self._measurement_value_for_display(measured),
                )
            if (
                self.entity_description.measurement_key == "localAPIEnable"
                and (measured is None or not measured.valid)
                and item.selected_transport.value == "zensdk"
            ):
                return 1
            return self._measurement_value_for_display(measured)
        if source == "firmware":
            return self._measurement_value_for_display(item.firmware)
        if source == "product_id":
            return item.product_id
        if source == "profile":
            return item.profile_key
        if source == "online":
            return "online" if item.online else "offline"
        if source == "transport":
            return item.selected_transport.value
        if source == "zensdk_success_source":
            return item.zensdk_success_source
        if source == "zensdk_ip_address":
            return item.zensdk_ip_address
        if source == "control_state":
            return item.control_state.value
        if source == "hems":
            return item.hems_status.value
        if source == "last_message":
            return (
                dt_util.as_utc(item.last_message_at)
                if item.last_message_at is not None
                else None
            )
        return None


def _measured_value(value):
    return value.value if value is not None and value.valid else None


def _battery_pack_label(language: str | None) -> str:
    return {
        "de": "Batterie-Pack",
        "fr": "Bloc-batterie",
        "nl": "Accupakket",
    }.get(language, "Battery Pack")


def _device_id_for_identifiers(
    hass: HomeAssistant,
    identifiers,
    config_entry_id: str,
):
    """Resolve a registered parent device for Home Assistant's current API."""

    identifier = next(iter(identifiers), None)
    device = (
        dr.async_get(hass).async_get_device_by_identifier(
            identifier,
            config_entry_id,
        )
        if identifier is not None
        else None
    )
    return device.id if device is not None else None


class ZendureSmartFlowSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(
        self,
        entry,
        coordinator,
        description,
    ):
        super().__init__(coordinator)
        self.entity_description = description
        self._entry = entry

        if description.runtime_key in PRICE_SENSOR_KEYS:
            self._attr_native_unit_of_measurement = (
                coordinator.price_currency.price_unit
            )
            self._attr_suggested_display_precision = price_input_profile(
                coordinator.price_currency
            ).display_precision
        elif description.runtime_key in MONETARY_SENSOR_KEYS:
            self._attr_native_unit_of_measurement = (
                coordinator.price_currency.monetary_unit
            )

        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_{description.key}"

        # Training sensors use a separate description dataclass and belong to
        # the main control/planning device, not the economics virtual device.
        if getattr(description, "economics_device", False):
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{entry.entry_id}_economics")},
                translation_key="economics_and_prices",
                manufacturer=INTEGRATION_MANUFACTURER,
                model=virtual_device_model(coordinator.hass.config.language),
                sw_version=INTEGRATION_VERSION,
                via_device_id=_device_id_for_identifiers(
                    coordinator.hass,
                    {(DOMAIN, entry.entry_id)},
                    entry.entry_id,
                ),
            )
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, entry.entry_id)},
                translation_key="control_and_planning",
                manufacturer=INTEGRATION_MANUFACTURER,
                model=INTEGRATION_MODEL,
                sw_version=INTEGRATION_VERSION,
            )

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def extra_state_attributes(self):
        runtime_key = self.entity_description.runtime_key
        details = (self.coordinator.data or {}).get("details") or {}
        if runtime_key == "operation_plan_status":
            return {
                **(details.get("operation_plan") or {}),
                "entry_id": self.coordinator.entry.entry_id,
            }
        if runtime_key == "planned_next_action":
            operation_plan = details.get("operation_plan") or {}
            return operation_plan.get("next_action")
        if self.entity_description.runtime_key == "cell_voltage_soc_plausibility":
            return {"adaptive_cell_notices": details.get("adaptive_cell_notices", []),
                    "entry_id": self.coordinator.entry.entry_id}
        if self.entity_description.runtime_key == "shadow_allocation_status":
            return details.get("shadow_allocation")
        if self.entity_description.runtime_key == "phase_export_limit_status":
            return details.get("phase_export_limit")
        if self.entity_description.runtime_key == "surplus_load_preview_status":
            return details.get("surplus_load_preview")
        if self.entity_description.runtime_key == "external_cooling_status":
            return self.coordinator.external_cooling_status
        if self.entity_description.runtime_key != "native_zendure_watchdog":
            return getattr(self, "_attr_extra_state_attributes", None)
        return self.coordinator.native_zendure.sensor_data().get(
            "native_zendure_watchdog_attributes"
        )

    @property
    def native_value(self):
        key = self.entity_description.runtime_key
        details = (self.coordinator.data or {}).get("details") or {}
        if key == "external_cooling_status":
            return self.coordinator.external_cooling_status.get(
                "state", "not_configured"
            )
        if key in {
            "forecast_remaining_today_kwh", "forecast_tomorrow_kwh",
            "forecast_next_3h_kwh", "forecast_next_6h_kwh",
            "forecast_gross_remaining_today_kwh", "forecast_gross_tomorrow_kwh",
            "forecast_gross_next_3h_kwh", "forecast_gross_next_6h_kwh",
        } and details.get("forecast_status") != "available":
            return None
        if key in NATIVE_ZENDURE_SENSOR_KEYS:
            val = self.coordinator.native_zendure.sensor_data().get(key)
            if self.device_class == SensorDeviceClass.TIMESTAMP:
                return dt_util.as_utc(val) if val is not None else None
            return val

        data = self.coordinator.data or {}
        details = data.get("details") or {}

        if self.device_class == SensorDeviceClass.TIMESTAMP:
            val = details.get(key, data.get(key))
            if val is None:
                return None
            if hasattr(val, "tzinfo"):
                return dt_util.as_utc(val)
            if isinstance(val, str):
                dt = dt_util.parse_datetime(val)
                return dt_util.as_utc(dt) if dt else None
            return None

        if self.device_class == SensorDeviceClass.ENUM:
            val = details.get(key, data.get(key))
            options = self.entity_description.options or []

            if val is None:
                return None

            if options == BOOLEAN_STATE_ENUMS and isinstance(val, bool):
                return "yes" if val else "no"

            # Empty inactive reasons are represented by the stable enum state
            # "none" so the frontend can translate them as well.
            if val == "" and "none" in options:
                return "none"

            if val in options:
                return val

            # Unknown future enum values must never be mislabeled as the first
            # valid state. Keep the raw value visible for diagnostics.
            return str(val)

        val = details.get(key, data.get(key))

        if val is None:
            return None

        if key in {"debug_last_package", "debug_last_error"}:
            return safe_diagnostic_sensor_value(key, val)

        if key == "learned_planning_data_coverage":
            try:
                return round(float(val) * 100.0, 1)
            except Exception:
                return None

        if self.native_unit_of_measurement:
            try:
                return float(val)
            except Exception:
                return None

        return val
        
    @callback
    def _handle_coordinator_update(self) -> None:
        """Keep recorder-facing entities attribute-free in normal operation."""

        if self.entity_description.runtime_key == "native_zendure_device_count":
            self._attr_extra_state_attributes = (
                self.coordinator.native_zendure.topology_attributes()
            )
        elif self.entity_description.runtime_key == "regulation_training_result":
            evaluation = (self.coordinator.data or {}).get(
                "regulation_training_evaluation"
            )
            self._attr_extra_state_attributes = (
                {
                    "shadow_evaluation": evaluation,
                    "candidate_active": bool(
                        (self.coordinator.data or {}).get(
                            "regulation_training_candidate_active", False
                        )
                    ),
                    "candidate_available": bool(
                        (self.coordinator.data or {}).get(
                            "regulation_training_candidate_available", False
                        )
                    ),
                    "interrupted": bool(
                        (self.coordinator.data or {}).get(
                            "regulation_training_interrupted", False
                        )
                    ),
                }
                if isinstance(evaluation, dict)
                else None
            )
        else:
            self._attr_extra_state_attributes = None
        super()._handle_coordinator_update()
