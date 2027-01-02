from __future__ import annotations

try:
    from homeassistant.const import Platform
except ModuleNotFoundError as err:
    if err.name is None or not err.name.startswith("homeassistant"):
        raise

    from enum import StrEnum

    class Platform(StrEnum):
        """Minimal platform names for standalone core imports."""

        SENSOR = "sensor"
        NUMBER = "number"
        SELECT = "select"

# ==================================================
# Integration meta
# ==================================================
DOMAIN = "battery_smartflow_ai"
CONF_HEMS_DASHBOARD_ENABLED = "hems_dashboard_enabled"

INTEGRATION_NAME = "Battery SmartFlow AI"

VIRTUAL_DEVICE_MODELS = {
    "de": "Virtuelles Gerät",
    "en": "Virtual device",
    "fr": "Appareil virtuel",
    "nl": "Virtueel apparaat",
}


def virtual_device_model(language: str | None) -> str:
    """Return the short virtual-device label for the HA backend language."""
    language_code = (language or "en").replace("_", "-").split("-", 1)[0]
    return VIRTUAL_DEVICE_MODELS.get(language_code, VIRTUAL_DEVICE_MODELS["en"])


INTEGRATION_MANUFACTURER = "PalmManiac"
INTEGRATION_MODEL = "Home Assistant Integration"
INTEGRATION_VERSION = "6.2.0-rc11"

# V5 native Zendure discovery is observation-only in the first development
# build. The App Token is account discovery material and must never be copied
# to entity states, logs or diagnostics.
CONF_NATIVE_ZENDURE_APP_TOKEN = "native_zendure_app_token"
CONF_NATIVE_ZENDURE_SELECTED_DEVICE = "native_zendure_selected_device"
CONF_NATIVE_ZENDURE_ACTIVE_DEVICE = "native_zendure_active_device"
CONF_NATIVE_ZENDURE_DEVICE_SETUPS = "native_zendure_device_setups"
CONF_BATTERY_GROUPS = "battery_groups"
CONF_SURPLUS_LOADS = "surplus_loads"
CONF_SURPLUS_LOADS_ENABLED = "surplus_loads_enabled"
CONF_EXTERNAL_COOLING = "external_cooling"
CONF_EXTERNAL_COOLING_FAN_ENTITY = "fan_entity_id"
CONF_ENERGY_SCOPES = "energy_scopes"
CONF_ELECTRICAL_TOPOLOGY = "electrical_topology"
CONF_NATIVE_ZENDURE_ZENSDK_IP = "native_zendure_zensdk_ip"
CONF_NATIVE_ZENDURE_ZENSDK_IP_CLEAR = "native_zendure_zensdk_ip_clear"
CONF_NATIVE_ZENDURE_CONTROL_ENABLED = "native_zendure_control_enabled"
CONF_NATIVE_ZENDURE_ALWAYS_SMART_MODE_1 = "native_zendure_always_smart_mode_1"
CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER = "native_zendure_local_mqtt_server"
CONF_NATIVE_ZENDURE_LOCAL_MQTT_PORT = "native_zendure_local_mqtt_port"
CONF_NATIVE_ZENDURE_LOCAL_MQTT_USERNAME = "native_zendure_local_mqtt_username"
CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD = "native_zendure_local_mqtt_password"
CONF_NATIVE_ZENDURE_LEGACY_WIFI_SSID = "native_zendure_legacy_wifi_ssid"
CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD = "native_zendure_legacy_wifi_password"
CONF_NATIVE_ZENDURE_LEGACY_PROVISION = "native_zendure_legacy_provision"
# Explicit per-device communication path. New setups start with Cloud; entries
# created before RC10 retain the formerly automatic verified local path.
CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT = "native_zendure_control_transport"

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
]

# ==================================================
# Config Flow – required/optional entities
# ==================================================
CONF_SOC_ENTITY = "soc_entity"
CONF_PV_ENTITY = "pv_entity"
CONF_NATIVE_PV_ENTITY = "native_pv_entity"

CONF_SOC_LIMIT_ENTITY = "soc_limit_entity"

# Preis ist optional (Sommer/PV-only Nutzer)
CONF_PRICE_EXPORT_ENTITY = "price_export_entity"  # Tibber Export (attributes.data)
CONF_PRICE_NOW_ENTITY = "price_now_entity"        # direct price sensor (currency/kWh)
CONF_DYNAMIC_FEED_IN_PRICE_ENTITY = "dynamic_feed_in_price_entity"

CONF_ADDITIONAL_BATTERY_CHARGE_ENTITY = "additional_battery_charge_entity"
CONF_ADDITIONAL_BATTERY_DISCHARGE_ENTITY = "additional_battery_discharge_entity"

# V4.0.0 optionale PV-Forecast-Sensoren (zuerst Solcast)
CONF_PV_FORECAST_TODAY_ENTITY = "pv_forecast_today_entity"
CONF_PV_FORECAST_TOMORROW_ENTITY = "pv_forecast_tomorrow_entity"
CONF_PV_FORECAST_CONFIG_ENTRIES = "pv_forecast_config_entries"

# Zendure Steuer-Entitäten
CONF_AC_MODE_ENTITY = "ac_mode_entity"            # select input/output
CONF_INPUT_LIMIT_ENTITY = "input_limit_entity"    # number W
CONF_OUTPUT_LIMIT_ENTITY = "output_limit_entity"  # number W

# Grid Setup (empfohlen, weil wir daraus den Hausverbrauch intern berechnen)
CONF_GRID_MODE = "grid_mode"
CONF_GRID_POWER_ENTITY = "grid_power_entity"      # +import / -export
CONF_GRID_IMPORT_ENTITY = "grid_import_entity"    # import W
CONF_GRID_EXPORT_ENTITY = "grid_export_entity"    # export W
CONF_SHELLY_PRO_3EM_HOST = "shelly_pro_3em_host"
CONF_KSEM_HOST = "ksem_host"
CONF_KSEM_TLS = "ksem_tls"
CONF_KSEM_UNIT = "ksem_unit"
CONF_SHELLY_PRO_3EM_PASSWORD = "shelly_pro_3em_password"
CONF_SHELLY_3EM_HOST = "shelly_3em_host"
CONF_SHELLY_3EM_PASSWORD = "shelly_3em_password"

# --- Config entry keys ---
CONF_PACK_CAPACITY_KWH = "pack_capacity_kwh"
CONF_BATTERY_AC_POWER_ENTITY = "battery_ac_power_entity"

# --- New for V3.2.0 ---
CONF_INSTALLED_PV_WP = "installed_pv_wp"
CONF_PROFILE_OVERRIDES = "profile_overrides"
CONF_REGULATION_TRAINING_CANDIDATE = "regulation_training_candidate"

# --- New for V3.5.0 ---
CONF_EXPERT_MODE_ENABLED = "expert_mode_enabled"
CONF_CELL_VOLTAGE_PROTECTION_ENABLED = "cell_voltage_protection_enabled"
CONF_ADAPTIVE_CELL_PROTECTION = "adaptive_cell_protection"
CONF_CELL_NOTICE_INTERVAL_MIN = "cell_notice_interval_min"
CONF_CELL_NOTICE_HA_NOTIFICATIONS = "cell_notice_ha_notifications"
CONF_CELL_IDLE_MONITORING = "cell_idle_monitoring"
CONF_CELL_IDLE_WARNING_V = "cell_idle_warning_v"
CONF_CELL_IDLE_CRITICAL_V = "cell_idle_critical_v"

CONF_LOWEST_CELL_VOLTAGE_PACK_1 = "lowest_cell_voltage_pack_1"
CONF_LOWEST_CELL_VOLTAGE_PACK_2 = "lowest_cell_voltage_pack_2"
CONF_LOWEST_CELL_VOLTAGE_PACK_3 = "lowest_cell_voltage_pack_3"
CONF_LOWEST_CELL_VOLTAGE_PACK_4 = "lowest_cell_voltage_pack_4"
CONF_LOWEST_CELL_VOLTAGE_PACK_5 = "lowest_cell_voltage_pack_5"
CONF_LOWEST_CELL_VOLTAGE_PACK_6 = "lowest_cell_voltage_pack_6"

LOWEST_CELL_VOLTAGE_CONFIG_KEYS = [
    CONF_LOWEST_CELL_VOLTAGE_PACK_1,
    CONF_LOWEST_CELL_VOLTAGE_PACK_2,
    CONF_LOWEST_CELL_VOLTAGE_PACK_3,
    CONF_LOWEST_CELL_VOLTAGE_PACK_4,
    CONF_LOWEST_CELL_VOLTAGE_PACK_5,
    CONF_LOWEST_CELL_VOLTAGE_PACK_6,
]

CONF_OFFGRID_POWER_ENTITY = "offgrid_power_entity"
CONF_OFFGRID_MODE_ENTITY = "offgrid_mode_entity"

CONF_FEED_IN_TARIFF = "feed_in_tariff"

# Optional per-phase export limit (battery on a single phase)
CONF_PHASE_EXPORT_LIMIT_ENTITY = "phase_export_limit_entity"
CONF_PHASE_EXPORT_LIMIT_W = "phase_export_limit_w"
CONF_PHASE_EXPORT_BUFFER_W = "phase_export_buffer_w"
CONF_PHASE_EXPORT_FALLBACK_OUTPUT_W = "phase_export_fallback_output_w"
CONF_PHASE_EXPORT_PV_ENTITIES = "phase_export_pv_entities"

# --- Helper constants for dynamic GUI profile override entities ---
PROFILE_OVERRIDE_PREFIX = "profile_override_"

# --- Runtime settings ---
SETTING_BATTERY_PACKS = "battery_packs"

SETTING_VALLEY_FACTOR = "valley_factor"
SETTING_VERY_CHEAP_PRICE = "very_cheap_price"

# --- New runtime settings for V3.5.0 ---
SETTING_DISCHARGE_GRID_TARGET_W = "discharge_grid_target_w"
SETTING_CELL_VOLTAGE_WARNING = "cell_voltage_warning"
SETTING_CELL_VOLTAGE_CUTOFF = "cell_voltage_cutoff"
SETTING_CELL_VOLTAGE_RESUME = "cell_voltage_resume"

SETTING_PV_CHARGE_START_EXPORT_W = "pv_charge_start_export_w"

SETTING_FORECAST_BASE_LOAD = "forecast_base_load"

SETTING_LEARNED_PLANNING_ENABLED = "learned_planning_enabled"
SETTING_FULL_CHARGE_MAINTENANCE_ENABLED = "full_charge_maintenance_enabled"
SETTING_COLD_PROTECTION_WAKEUP_ENABLED = "cold_protection_wakeup_enabled"
SETTING_COLD_PROTECTION_WAKEUP_50W = "cold_protection_wakeup_50w"
SETTING_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS = "full_charge_maintenance_interval_days"

# Default
DEFAULT_PACK_CAPACITY_KWH = 2.88
DEFAULT_BATTERY_PACKS = 1

DEFAULT_VALLEY_FACTOR = 0.85
DEFAULT_VERY_CHEAP_PRICE = 0.0

# --- New defaults for V3.2.0 / V3.5.0 ---
DEFAULT_INSTALLED_PV_WP = 0.0

DEFAULT_EXPERT_MODE_ENABLED = False
DEFAULT_CELL_VOLTAGE_PROTECTION_ENABLED = False

DEFAULT_CELL_VOLTAGE_WARNING = 3.10
DEFAULT_CELL_VOLTAGE_CUTOFF = 3.00
DEFAULT_CELL_VOLTAGE_RESUME = 3.18

DEFAULT_PV_CHARGE_START_EXPORT_W = 80.0

DEFAULT_FORECAST_BASE_LOAD = 300.0

DEFAULT_LEARNED_PLANNING_ENABLED = True
DEFAULT_FULL_CHARGE_MAINTENANCE_ENABLED = False
DEFAULT_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS = 30

DEFAULT_OFFGRID_LOAD_ACTIVE_W = 50.0

DEFAULT_FEED_IN_TARIFF = 0.0

DEFAULT_PHASE_EXPORT_LIMIT_W = 800.0
DEFAULT_PHASE_EXPORT_BUFFER_W = 100.0
DEFAULT_PHASE_EXPORT_FALLBACK_OUTPUT_W = 800.0

# --------------------------------------------------
# Device profiles (V1.5.x / V3.2.0 overrides)
# --------------------------------------------------

CONF_DEVICE_PROFILE = "device_profile"

DEVICE_PROFILE_SF2400AC = "SF2400AC"
DEVICE_PROFILE_SF2400PRO = "SF2400Pro"
DEVICE_PROFILE_SF800 = "SF800"
DEVICE_PROFILE_SF800PRO = "SF800Pro"
DEVICE_PROFILE_SF1600AC = "SF1600AC"
DEVICE_PROFILE_SF3000MIXACPLUS = "SF3000MixAC+"
DEVICE_PROFILE_SF4000MIXACPLUS = "SF4000MixAC+"
DEVICE_PROFILE_SF4000MIXPRO = "SF4000MixPro"
DEVICE_PROFILE_HYPER2000 = "Hyper 2000"
DEVICE_PROFILE_HUB2000 = "HUB 2000"

DEFAULT_DEVICE_PROFILE = DEVICE_PROFILE_SF2400AC

GRID_MODE_NONE = "none"
GRID_MODE_SINGLE = "single"
GRID_MODE_SPLIT = "split"
GRID_MODE_SHELLY_PRO_3EM = "shelly_pro_3em"
GRID_MODE_SHELLY_PRO_3EM_MODBUS = "shelly_pro_3em_modbus"
GRID_MODE_SHELLY_3EM = "shelly_3em"
GRID_MODE_KSEM = "kostal_ksem"
GRID_MODE_DIRECT_SHELLY = (
    GRID_MODE_SHELLY_PRO_3EM,
    GRID_MODE_SHELLY_PRO_3EM_MODBUS,
    GRID_MODE_SHELLY_3EM,
)
GRID_MODE_DIRECT_METERS = (*GRID_MODE_DIRECT_SHELLY, GRID_MODE_KSEM)
GRID_MODE_SHELLY_PRO_3EM_OPTIONS = (
    GRID_MODE_SHELLY_PRO_3EM,
    GRID_MODE_SHELLY_PRO_3EM_MODBUS,
)

# ==================================================
# Runtime select modes (internal values remain EN)
# ==================================================
AI_MODE_AUTOMATIC = "automatic"
AI_MODE_SUMMER = "summer"      # stable internal key, UI label = Autarkie
AI_MODE_WINTER = "winter"      # migration-only legacy key
AI_MODE_ECONOMIC = "economic"
AI_MODE_MANUAL = "manual"

# Active selectable modes.
# Do not include winter anymore. Stored/legacy winter values are normalized
# to automatic in the coordinator.
AI_MODES = [AI_MODE_AUTOMATIC, AI_MODE_ECONOMIC, AI_MODE_SUMMER, AI_MODE_MANUAL]


def normalize_ai_mode(mode: str | None) -> str:
    """Normalize persisted legacy or invalid operating-mode values."""

    if mode == AI_MODE_WINTER:
        return AI_MODE_AUTOMATIC
    if mode in AI_MODES:
        return str(mode)
    return AI_MODE_AUTOMATIC

MANUAL_STANDBY = "standby"
MANUAL_CHARGE = "charge"
MANUAL_PV_SURPLUS = "pv_surplus"
MANUAL_DISCHARGE = "discharge"
MANUAL_CONST_DISCHARGE = "constant_discharge"

MANUAL_ACTIONS = [
    MANUAL_STANDBY,
    MANUAL_CHARGE,
    MANUAL_PV_SURPLUS,
    MANUAL_DISCHARGE,
    MANUAL_CONST_DISCHARGE,
]


def effective_manual_action(ai_mode: str | None, stored_action: str | None) -> str:
    """Apply the saved action only while manual mode is selected."""

    if normalize_ai_mode(ai_mode) != AI_MODE_MANUAL:
        return MANUAL_STANDBY
    return stored_action if stored_action in MANUAL_ACTIONS else MANUAL_STANDBY

# ==================================================
# Settings (Number entities) – entity keys
# ==================================================
SETTING_SOC_MIN = "soc_min"
SETTING_SOC_MAX = "soc_max"
SETTING_MAX_CHARGE = "max_charge"
SETTING_MAX_DISCHARGE = "max_discharge"

SETTING_PRICE_THRESHOLD = "price_threshold"
SETTING_VERY_EXPENSIVE_THRESHOLD = "very_expensive_threshold"

SETTING_EMERGENCY_SOC = "emergency_soc"           # Notladung wenn SoC <= x
SETTING_EMERGENCY_CHARGE = "emergency_charge"     # Notladeleistung (W)

SETTING_PROFIT_MARGIN_PCT = "profit_margin_pct"   # Arbitrage/Planung

SETTING_PEAK_FACTOR = "peak_factor"

# ==================================================
# Defaults
# ==================================================
UPDATE_INTERVAL = 10  # seconds
# Align event-triggered control evaluations with the faster ZenSDK telemetry
# cadence; rapid source updates are coalesced rather than causing a command
# attempt on every measurement.
GRID_EVENT_REFRESH_MIN_INTERVAL_S = 3.0
DIRECT_SHELLY_POLL_INTERVAL_S = 1.0
# Allow brief local-network or device-response delays without letting a Shelly
# request hang indefinitely. Poll scheduling remains independent at one second.
DIRECT_SHELLY_REQUEST_TIMEOUT_S = 3.0

DEFAULT_SOC_MIN = 12.0
DEFAULT_SOC_MAX = 100.0  # Herstellerempfehlung ✔

DEFAULT_MAX_CHARGE = 2400.0
DEFAULT_MAX_DISCHARGE = 700.0


DEFAULT_EMERGENCY_SOC = 8.0
DEFAULT_EMERGENCY_CHARGE = 1200.0

DEFAULT_PROFIT_MARGIN_PCT = 27.0

DEFAULT_PEAK_FACTOR = 1.35

# ==================================================
# Status / Enum values (internal)
# ==================================================
STATUS_INIT = "init"
STATUS_OK = "ok"
STATUS_SENSOR_INVALID = "sensor_invalid"
STATUS_PRICE_INVALID = "price_invalid"

AI_STATUS_STANDBY = "standby"
AI_STATUS_CHARGE_SURPLUS = "charge_surplus"
AI_STATUS_PRICE_CHARGE = "price_charge"
AI_STATUS_COVER_DEFICIT = "cover_deficit"
AI_STATUS_EXPENSIVE_DISCHARGE = "expensive_discharge"
AI_STATUS_VERY_EXPENSIVE_FORCE = "very_expensive_force"
AI_STATUS_EMERGENCY_CHARGE = "emergency_charge"
AI_STATUS_MANUAL = "manual"

RECO_STANDBY = "standby"
RECO_CHARGE = "charge"
RECO_DISCHARGE = "discharge"
RECO_EMERGENCY = "emergency_charge"

STATUS_ENUMS = [
    STATUS_INIT,
    STATUS_OK,
    STATUS_SENSOR_INVALID,
    STATUS_PRICE_INVALID,
]

AI_STATUS_ENUMS = [
    AI_STATUS_STANDBY,
    AI_STATUS_CHARGE_SURPLUS,
    AI_STATUS_PRICE_CHARGE,
    AI_STATUS_COVER_DEFICIT,
    AI_STATUS_EXPENSIVE_DISCHARGE,
    AI_STATUS_VERY_EXPENSIVE_FORCE,
    AI_STATUS_EMERGENCY_CHARGE,
    AI_STATUS_MANUAL,
]

RECO_ENUMS = [
    RECO_STANDBY,
    RECO_CHARGE,
    RECO_DISCHARGE,
    RECO_EMERGENCY,
]

# ==================================================
# Planning enums (V1.4.0)
# ==================================================
NEXT_ACTION_STATE_ENUMS = [
    "none",
    "planned_charge",
    "planned_discharge",
    "charging_active",
    "discharging_active",
    "discharge_waiting_for_import",
    "manual_charge",
    "manual_discharge",
    "manual_constant_discharge",
    "emergency_charge",
    "pv_house_load_passthrough_active",
]

OPERATION_PLAN_STATUS_ENUMS = ["available", "no_data"]
PLANNED_OPERATION_ENUMS = [
    "none",
    "charge",
    "discharge",
    "charging_active",
    "discharging_active",
]

NEXT_PLANNED_ACTION_ENUMS = [
    "none",
    "charge",
    "discharge",
    "wait",
    "emergency",
]

# ==================================================
# Cell voltage status enums (V3.5.0)
# ==================================================
CELL_VOLTAGE_STATUS_ENUMS = [
    "disabled",
    "normal",
    "warning",
    "cutoff_active",
    "sensor_invalid",
]

# ==================================================
# Cell voltage SoC plausibility enums (V3.5.0)
# ==================================================
CELL_VOLTAGE_SOC_PLAUSIBILITY_ENUMS = [
    "normal",
    "warning",
    "critical",
    "not_available",
]

# ==================================================
# Forecast enums (V4.0.0)
# Forecast bleibt immer optional.
# ==================================================
FORECAST_STATUS_NOT_CONFIGURED = "not_configured"
FORECAST_STATUS_UNAVAILABLE = "unavailable"
FORECAST_STATUS_AVAILABLE = "available"

FORECAST_STATUS_ENUMS = [
    FORECAST_STATUS_NOT_CONFIGURED,
    FORECAST_STATUS_UNAVAILABLE,
    FORECAST_STATUS_AVAILABLE,
]

PV_OUTLOOK_UNKNOWN = "unknown"
PV_OUTLOOK_POOR = "poor"
PV_OUTLOOK_MIXED = "mixed"
PV_OUTLOOK_GOOD = "good"

PV_OUTLOOK_ENUMS = [
    PV_OUTLOOK_UNKNOWN,
    PV_OUTLOOK_POOR,
    PV_OUTLOOK_MIXED,
    PV_OUTLOOK_GOOD,
]

# ==================================================
# Charge strategy enums (V4.0.0 transparency)
# ==================================================
CHARGE_STRATEGY_ENUMS = [
    "none",
    "pv_surplus",
    "planning_latest_start",
    "planning_forecast_poor",
    "planning_forecast_mixed",
    "planning_reality_override",
    "reserve",
    "valley_boost",
    "valley_boost_mixed",
    "very_cheap",
    "emergency",
    "manual",
    "valley_opportunity",
    "valley_opportunity_mixed",
    "learned_planning",
]

STRATEGY_STATE_ENUMS = [
    "protection",
    "emergency_charge",
    "manual_charge",
    "manual_discharge",
    "manual_idle",
    "ac_charge_committed",
    "ac_charge_planned",
    "ac_charge_price",
    "ac_charge_learned",
    "ac_charge_reserve",
    "pv_surplus_charge",
    "load_coverage",
    "economic_discharge",
    "offgrid_support",
    "passthrough",
    "hold",
    "idle_ready",
    "idle_safe",
]

VISIBLE_STATE_ENUMS = [
    "ready",
    "safe_idle",
    "protection_active",
    "emergency_charge",
    "manual",
    "grid_charge",
    "pv_charge",
    "reserve_charge",
    "autarky_cover",
    "load_coverage",
    "economic_discharge",
    "waiting_for_charge_window",
    "waiting_blocked",
    "hold",
]

BOOLEAN_STATE_ENUMS = ["no", "yes"]

SOURCE_ACTION_ENUMS = [
    "idle",
    "charge",
    "discharge",
    "emergency",
    "passthrough",
]

SOURCE_AC_MODE_ENUMS = ["input", "output"]

# Stable strategy/decision reasons exposed by the V4.3 adapter. These values
# remain language-independent recorder states and are translated by HA.
STRATEGY_REASON_ENUMS = [
    "none",
    "idle",
    "state_idle",
    "standby",
    "no_strategy_needed",
    "sensor_invalid",
    "soc_invalid",
    "grid_sensor_invalid",
    "grid_sensor_invalid_grace_hold",
    "soc_limits_invalid",
    "power_limits_invalid",
    "cell_voltage_sensor_invalid",
    "additional_battery_charging_block",
    "additional_battery_discharging_block",
    "pv_charge_blocked_by_discharge_protection",
    "pv_charge_blocked_no_stable_export",
    "soc_limit_upper",
    "soc_limit_lower",
    "soc_min_resume_block",
    "cell_voltage_cutoff_block",
    "emergency_latched_charge",
    "cell_voltage_emergency_charge",
    "manual_charge",
    "manual_constant_discharge",
    "manual_discharge",
    "manual_idle",
    "charge_commit_active",
    "charge_commit_waiting_price",
    "strategic_ac_charge_blocked_price_conflict",
    "learned_charge_window_active",
    "learned_charge_window_latest_start_reached",
    "learned_charge_window_deadline_too_close_start_now",
    "learned_charge_window_wait",
    "learned_charge_window_no_charge_needed",
    "planning_latest_start",
    "planning_forecast_poor",
    "planning_forecast_mixed",
    "planning_forecast_reality_override",
    "very_cheap_force_charge",
    "valley_boost_charge",
    "valley_boost_charge_mixed_forecast",
    "valley_opportunity_charge",
    "valley_opportunity_charge_mixed_forecast",
    "summer_peak_reserve_charge",
    "summer_peak_reserve_hold",
    "pv_surplus_charge",
    "pv_export_confirmed",
    "pv_house_load_passthrough",
    "offgrid_load_support",
    "offgrid_load_active_blocks_ac_charge",
    "summer_cover_deficit",
    "load_coverage",
    "adaptive_peak_discharge",
    "very_expensive_force_discharge",
    "price_based_discharge",
]

STRATEGIC_REASON_ENUMS = [*STRATEGY_REASON_ENUMS, "native_capacity_unavailable"]

DECISION_REASON_ENUMS = [
    "standby",
    "state_idle",
    "state_enter_discharge",
    "state_discharging",
    "state_enter_charge",
    "state_charging",
    "expensive_discharge",
    "very_expensive_force_discharge",
    "emergency_latched_charge",
    "summer_cover_deficit",
    "pv_surplus_charge",
    "soc_min_enforced",
    "pv_house_load_passthrough",
    "soc_limit_upper",
    "soc_limit_lower",
    "manual_mode",
    "manual_standby",
    "manual_charge",
    "manual_discharge",
    "manual_constant_discharge",
    "manual_idle",
    "idle",
    "adaptive_peak_discharge",
    "price_based_discharge",
    "valley_boost_charge",
    "planning_latest_start",
    "planning_forecast_poor",
    "planning_forecast_mixed",
    "learned_charge_window_not_ready",
    "learned_charge_window_wait",
    "learned_charge_window_active",
    "charge_commit_active",
    "charge_commit_waiting_price",
    "strategic_ac_charge_blocked_price_conflict",
    "economic_charge_advantage_too_small",
    "economic_charge_future_price_unavailable",
    "learned_charge_window_latest_start_reached",
    "learned_charge_window_no_charge_needed",
    "valley_opportunity_charge",
    "valley_opportunity_charge_mixed_forecast",
    "valley_boost_charge_mixed_forecast",
    "planning_forecast_reality_override",
    "very_cheap_force_charge",
    "additional_battery_charging_block",
    "additional_battery_discharging_block",
    "offgrid_load_active_blocks_ac_charge",
    "offgrid_load_support",
    "soc_min_resume_block",
    "cell_voltage_cutoff_block",
    "cell_voltage_emergency_charge",
    "pv_charge_blocked_by_discharge_protection",
    "learned_charge_window_deadline_too_close_start_now",
    "soc_invalid",
    "native_capacity_unavailable",
    "grid_sensor_invalid",
    "grid_sensor_invalid_grace_hold",
    "soc_limits_invalid",
    "power_limits_invalid",
    "cell_voltage_sensor_invalid",
    "summer_peak_reserve_charge",
    "summer_peak_reserve_hold",
]

TECHNICAL_REASON_ENUMS = [
    "none",
    "sensor_invalid",
    "soc_invalid",
    "grid_sensor_invalid",
    "soc_limits_invalid",
    "power_limits_invalid",
    "cell_voltage_sensor_invalid",
    "hold_no_power_change",
    "idle_zero_power",
    "manual_constant_output_step_limited",
    "passthrough_output_step_limited",
    "output_inside_deadband",
    "output_increase_to_reduce_import",
    "output_fast_increase_to_reduce_import",
    "phase_export_hold_repeated_reading",
    "output_decrease_to_avoid_export",
    "output_fast_decrease_to_avoid_export",
    "output_inside_deadband_near_zero_persistent_import_trim",
    "output_increase_to_reduce_import_near_zero_persistent_import_trim",
    "output_fast_increase_to_reduce_import_near_zero_persistent_import_trim",
    "output_decrease_to_avoid_export_near_zero_persistent_import_trim",
    "output_fast_decrease_to_avoid_export_near_zero_persistent_import_trim",
    "output_inside_deadband_discharge_keepalive",
    "output_decrease_to_avoid_export_discharge_keepalive",
    "output_fast_decrease_to_avoid_export_discharge_keepalive",
    "pv_input_inside_deadband",
    "pv_input_increase_from_export",
    "pv_input_fast_increase_from_export",
    "pv_input_decrease_to_avoid_import",
    "pv_input_fast_decrease_to_avoid_import",
    "pv_input_inside_deadband_current_grid_cap",
    "pv_input_increase_from_export_current_grid_cap",
    "pv_input_fast_increase_from_export_current_grid_cap",
    "pv_input_decrease_to_avoid_import_current_grid_cap",
    "pv_input_fast_decrease_to_avoid_import_current_grid_cap",
    "manual_charge_fixed_input_power",
    "planned_charge_fixed_input_power",
    "emergency_charge_fixed_input_power",
    "ramp_down_output_step_limited",
    "ramp_down_input_step_limited",
    "blocked_by_arbiter_pv_charge_wait_current_export",
]

# ==================================================
# Charge commit enums (V4.3.0-dev2)
# ==================================================

CHARGE_COMMIT_TYPE_ENUMS = [
    "none",
    "planning",
    "learned",
    "very_cheap",
    "valley",
    "opportunity",
    "reserve",
]

CHARGE_COMMIT_ABORT_REASON_ENUMS = [
    "none",
    "target_soc_reached",
    "max_soc_reached",
    "target_unreachable_battery_full",
    "target_nearly_reached_discharge_window",
    "learned_charge_no_longer_needed",
    "automatic_peak_reserve_no_longer_allowed",
    "deadline_passed",
    "battery_full",
    "price_window_expired",
    "price_condition_lost",
    "protection_cutoff",
    "cell_voltage_cutoff",
    "soc_invalid",
    "sensor_invalid",
    "additional_battery_discharging_blocks_charge",
    "offgrid_load_blocks_ac_charge",
    "autarky_mode_selected",
    "manual_mode_selected",
    "user_disabled_automatic",
    "device_error",
    "unsafe_measurements",
]

AUTOMATIC_WEIGHTING_ENUMS = [
    "inactive",
    "pv_oriented",
    "balanced",
    "price_oriented",
    "reserve_oriented",
]

# ==================================================
# Zendure AC Mode options
# ==================================================
ZENDURE_MODE_INPUT = "input"
ZENDURE_MODE_OUTPUT = "output"
