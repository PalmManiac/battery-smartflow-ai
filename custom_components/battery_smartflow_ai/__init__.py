from __future__ import annotations

import asyncio
import logging

from .battery_groups import migrate_single_device_group
from .const import (
    CONF_BATTERY_GROUPS,
    CONF_ELECTRICAL_TOPOLOGY,
    CONF_ENERGY_SCOPES,
    CONF_EXTERNAL_COOLING,
    CONF_NATIVE_ZENDURE_ALWAYS_SMART_MODE_1,
    CONF_NATIVE_ZENDURE_APP_TOKEN,
    CONF_NATIVE_ZENDURE_CONTROL_ENABLED,
    CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT,
    CONF_NATIVE_ZENDURE_DEVICE_SETUPS,
    CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD,
    CONF_NATIVE_ZENDURE_LOCAL_MQTT_PORT,
    CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER,
    CONF_NATIVE_ZENDURE_LOCAL_MQTT_USERNAME,
    CONF_NATIVE_ZENDURE_SELECTED_DEVICE,
    DOMAIN,
    PLATFORMS,
)
from .debug_recorder import DebugRecorderHandoff
from .device_profiles import remove_deprecated_profile_overrides
from .surplus_loads import only_surplus_loads_changed

try:
    import homeassistant.helpers.config_validation as cv
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant, ServiceCall
except ModuleNotFoundError as err:
    if err.name is None or not err.name.startswith("homeassistant"):
        raise

    # Importing a neutral submodule first executes this package module.  Keep
    # that import path usable for standalone core tests without pretending
    # that Home Assistant is installed.
    cv = None
else:
    import voluptuous as vol

    from .coordinator import ZendureSmartFlowCoordinator

CONFIG_SCHEMA = (
    cv.config_entry_only_config_schema(DOMAIN) if cv is not None else None
)

_LOGGER = logging.getLogger(__name__)

SERVICE_START_DEBUG_RECORDING = "start_debug_recording"
SERVICE_STOP_DEBUG_RECORDING = "stop_debug_recording"
SERVICE_VERIFY_NATIVE_WRITE = "verify_native_write"
SERVICE_START_REGULATION_TRAINING = "start_regulation_training"
SERVICE_STOP_REGULATION_TRAINING = "stop_regulation_training"
SERVICE_APPLY_REGULATION_TRAINING_CANDIDATE = "apply_regulation_training_candidate"
SERVICE_RESET_REGULATION_TRAINING_CANDIDATE = "reset_regulation_training_candidate"
SERVICE_START_SURPLUS_MEASUREMENT = "start_surplus_measurement"
SERVICE_STOP_SURPLUS_MEASUREMENT = "stop_surplus_measurement"
SERVICE_CONFIGURE_EXTERNAL_COOLING = "configure_external_cooling"


class _DisabledNativeRuntime:
    """No-op used only by standalone compatibility tests without HA."""

    def start(self) -> None:
        return None

    async def async_stop(self) -> None:
        return None

    async def async_run_first_write_test(self):
        raise ValueError("native_device_not_ready")

    @property
    def control_enabled(self) -> bool:
        return False

    def hardware_overview(self) -> tuple:
        return ()


def _coordinator_for_call(hass: HomeAssistant, call: ServiceCall) -> ZendureSmartFlowCoordinator:
    """Resolve one config entry, defaulting only when it is unambiguous."""

    coordinators = hass.data.get(DOMAIN, {})
    entry_id = call.data.get("entry_id")
    if entry_id is None:
        if len(coordinators) == 1:
            return next(iter(coordinators.values()))
        raise ValueError(
            "entry_id is required when more than one Battery SmartFlow AI "
            "config entry is loaded"
        )
    coordinator = coordinators.get(str(entry_id))
    if coordinator is None:
        raise ValueError(f"Battery SmartFlow AI config entry not found: {entry_id}")
    return coordinator


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the integration (YAML not supported)."""
    if not hass.services.has_service(DOMAIN, "acknowledge_cell_notice"):
        async def async_acknowledge_cell_notice(call: ServiceCall) -> None:
            coordinator = _coordinator_for_call(hass, call)
            await coordinator.async_acknowledge_cell_notice(call.data["notice_id"])

        hass.services.async_register(
            DOMAIN, "acknowledge_cell_notice", async_acknowledge_cell_notice,
            schema=vol.Schema({vol.Optional("entry_id"): str, vol.Required("notice_id"): str}),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_START_SURPLUS_MEASUREMENT):
        async def async_start_surplus_measurement(call: ServiceCall) -> None:
            coordinator = _coordinator_for_call(hass, call)
            await coordinator.async_start_surplus_measurement(call.data["entity_id"])

        hass.services.async_register(
            DOMAIN,
            SERVICE_START_SURPLUS_MEASUREMENT,
            async_start_surplus_measurement,
            schema=vol.Schema({
                vol.Optional("entry_id"): str,
                vol.Required("entity_id"): str,
                vol.Required("confirm"): vol.In({True}),
            }),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_STOP_SURPLUS_MEASUREMENT):
        async def async_stop_surplus_measurement(call: ServiceCall) -> None:
            coordinator = _coordinator_for_call(hass, call)
            await coordinator.async_stop_surplus_measurement()

        hass.services.async_register(
            DOMAIN,
            SERVICE_STOP_SURPLUS_MEASUREMENT,
            async_stop_surplus_measurement,
            schema=vol.Schema({vol.Optional("entry_id"): str}),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_CONFIGURE_EXTERNAL_COOLING):
        async def async_configure_external_cooling(call: ServiceCall) -> None:
            coordinator = _coordinator_for_call(hass, call)
            await coordinator.async_configure_external_cooling(
                public_system_id=str(call.data["system_id"]),
                mode=str(call.data["mode"]),
                upper_temp_c=call.data.get("upper_temp_c"),
                lower_temp_c=call.data.get("lower_temp_c"),
                manual_on=call.data.get("manual_on"),
            )

        hass.services.async_register(
            DOMAIN,
            SERVICE_CONFIGURE_EXTERNAL_COOLING,
            async_configure_external_cooling,
            schema=vol.Schema(
                {
                    vol.Required("entry_id"): str,
                    vol.Required("system_id"): str,
                    vol.Required("mode"): vol.In({"automatic", "manual"}),
                    vol.Optional("upper_temp_c"): vol.Coerce(float),
                    vol.Optional("lower_temp_c"): vol.Coerce(float),
                    vol.Optional("manual_on"): bool,
                }
            ),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_START_DEBUG_RECORDING):
        async def async_start_debug_recording(call: ServiceCall) -> None:
            coordinator = _coordinator_for_call(hass, call)
            await coordinator.async_start_debug_recording(
                duration_minutes=int(call.data["duration_minutes"])
            )

        hass.services.async_register(
            DOMAIN,
            SERVICE_START_DEBUG_RECORDING,
            async_start_debug_recording,
            schema=vol.Schema(
                {
                    vol.Optional("entry_id"): str,
                    vol.Required("duration_minutes"): vol.All(
                        vol.Coerce(int),
                        vol.In({10, 30, 60, 120}),
                    ),
                }
            ),
        )

    if not hass.services.has_service(DOMAIN, SERVICE_STOP_DEBUG_RECORDING):
        async def async_stop_debug_recording(call: ServiceCall) -> None:
            coordinator = _coordinator_for_call(hass, call)
            await coordinator.async_stop_debug_recording()

        hass.services.async_register(
            DOMAIN,
            SERVICE_STOP_DEBUG_RECORDING,
            async_stop_debug_recording,
            schema=vol.Schema({vol.Optional("entry_id"): str}),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_VERIFY_NATIVE_WRITE):
        async def async_verify_native_write(call: ServiceCall) -> None:
            coordinator = _coordinator_for_call(hass, call)
            device_id = call.data.get("device_id")
            recovery = call.data.get("recovery_original_w")
            if recovery is not None:
                await coordinator.native_zendure.async_run_first_write_test(
                    device_id=device_id, recovery_original_w=float(recovery))
            elif device_id is None:
                await coordinator.native_zendure.async_run_first_write_test()
            else:
                await coordinator.native_zendure.async_run_first_write_test(device_id=device_id)

        hass.services.async_register(
            DOMAIN,
            SERVICE_VERIFY_NATIVE_WRITE,
            async_verify_native_write,
            schema=vol.Schema(
                {
                    vol.Optional("entry_id"): str,
                    vol.Required("confirm"): vol.In({True}),
                    vol.Optional("device_id"): str,
                    vol.Optional("recovery_original_w"): vol.All(vol.Coerce(float), vol.Range(min=0)),
                }
            ),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_START_REGULATION_TRAINING):
        async def async_start_regulation_training(call: ServiceCall) -> None:
            coordinator = _coordinator_for_call(hass, call)
            await coordinator.async_start_regulation_training(
                duration_minutes=int(call.data["duration_minutes"]),
                direction=str(call.data["direction"]),
            )

        hass.services.async_register(
            DOMAIN,
            SERVICE_START_REGULATION_TRAINING,
            async_start_regulation_training,
            schema=vol.Schema(
                {
                    vol.Optional("entry_id"): str,
                    vol.Required("duration_minutes"): vol.All(
                        vol.Coerce(int), vol.In({10, 30, 60, 120, 1440})
                    ),
                    vol.Optional("direction", default="both"): vol.In(
                        {"both", "charge", "discharge"}
                    ),
                }
            ),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_STOP_REGULATION_TRAINING):
        async def async_stop_regulation_training(call: ServiceCall) -> None:
            coordinator = _coordinator_for_call(hass, call)
            await coordinator.async_stop_regulation_training()

        hass.services.async_register(
            DOMAIN,
            SERVICE_STOP_REGULATION_TRAINING,
            async_stop_regulation_training,
            schema=vol.Schema({vol.Optional("entry_id"): str}),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_APPLY_REGULATION_TRAINING_CANDIDATE):
        async def async_apply_regulation_training_candidate(call: ServiceCall) -> None:
            coordinator = _coordinator_for_call(hass, call)
            await coordinator.async_apply_regulation_training_candidate()

        hass.services.async_register(
            DOMAIN,
            SERVICE_APPLY_REGULATION_TRAINING_CANDIDATE,
            async_apply_regulation_training_candidate,
            schema=vol.Schema(
                {
                    vol.Optional("entry_id"): str,
                    vol.Required("confirm"): vol.In({True}),
                }
            ),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_RESET_REGULATION_TRAINING_CANDIDATE):
        async def async_reset_regulation_training_candidate(call: ServiceCall) -> None:
            coordinator = _coordinator_for_call(hass, call)
            await coordinator.async_reset_regulation_training_candidate()

        hass.services.async_register(
            DOMAIN,
            SERVICE_RESET_REGULATION_TRAINING_CANDIDATE,
            async_reset_regulation_training_candidate,
            schema=vol.Schema(
                {
                    vol.Optional("entry_id"): str,
                    vol.Required("confirm"): vol.In({True}),
                }
            ),
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one entry once, even when HA retries overlapping startup work."""

    locks = hass.data.setdefault(f"{DOMAIN}_setup_locks", {})
    lock = locks.setdefault(entry.entry_id, asyncio.Lock())
    async with lock:
        if entry.entry_id in hass.data.get(DOMAIN, {}):
            _LOGGER.debug("Config entry %s is already initialized", entry.entry_id)
            return True
        try:
            return await _async_setup_entry_once(hass, entry)
        except BaseException:
            coordinator = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
            try:
                await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
            except Exception:  # pragma: no cover - cleanup after partial HA setup
                _LOGGER.debug(
                    "Could not unload partially set up platforms", exc_info=True
                )
            if coordinator is not None:
                native = getattr(coordinator, "native_zendure", None)
                stop = getattr(native, "async_stop", None)
                if callable(stop):
                    try:
                        await stop()
                    except Exception:  # pragma: no cover - cleanup is best effort
                        _LOGGER.debug(
                            "Could not stop partial native runtime", exc_info=True
                        )
                shutdown = getattr(coordinator, "async_shutdown", None)
                if callable(shutdown):
                    try:
                        await shutdown()
                    except Exception:  # pragma: no cover - cleanup is best effort
                        _LOGGER.debug(
                            "Could not shut down partial coordinator", exc_info=True
                        )
            raise


async def _async_setup_entry_once(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})

    migration_notification_id = f"{DOMAIN}_native_v6_migration_{entry.entry_id}"
    try:
        from homeassistant.components import persistent_notification
    except ImportError:
        persistent_notification = None

    if persistent_notification is not None:
        if entry.data.get("connection_type") == "native":
            persistent_notification.async_dismiss(hass, migration_notification_id)
        else:
            persistent_notification.async_create(
                hass,
                "This entry still uses the V5 Home Assistant battery controls. V6 no "
                "longer sends commands through those entities. Open the integration "
                "entry and choose Reconfigure to connect Zendure natively. Your "
                "price, PV, grid, Shelly, options, and saved runtime data are kept "
                "during the guided conversion.",
                title="Battery SmartFlow AI: V6 reconfiguration required",
                notification_id=migration_notification_id,
            )
    if entry.data.get("connection_type") != "native":
        _LOGGER.warning(
            "Legacy Battery SmartFlow AI entry %s is read-only in V6; use the "
            "entry reconfigure flow to connect Zendure natively",
            entry.entry_id,
        )

    handoff: DebugRecorderHandoff = hass.data.setdefault(
        f"{DOMAIN}_debug_recorder_handoff", DebugRecorderHandoff()
    )
    handed_off_recorder = handoff.get(entry.entry_id)
    coordinator = ZendureSmartFlowCoordinator(
        hass, entry, debug_recorder=handed_off_recorder,
        debug_last_package=handoff.get_package(entry.entry_id),
    )
    handoff.discard_package(entry.entry_id)
    if cv is None:
        coordinator.native_zendure = _DisabledNativeRuntime()
    else:
        from .native_zendure_runtime import NativeZendureRuntime

        def remember_local_identities(bootstrap, confirmed: frozenset[str]) -> None:
            """Persist only LAN-confirmed ZenSDK identities for offline restart."""

            options = dict(entry.options)
            setup_map = options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS, {})
            if not isinstance(setup_map, dict):
                return
            records = setup_map.get("devices", {})
            if not isinstance(records, dict):
                return
            updated_records = dict(records)
            changed = False
            for device in bootstrap.devices:
                candidate_id = device.candidate.candidate_id
                if candidate_id not in confirmed:
                    continue
                record = records.get(candidate_id)
                if not isinstance(record, dict) or record.get("transport") != "zensdk":
                    continue
                identity = device.candidate.identity
                if not identity.serial_number or not identity.product_model:
                    continue
                updated = dict(record)
                updated["serial_number"] = identity.serial_number
                updated["model"] = identity.product_model
                if identity.product_id:
                    updated["product_id"] = identity.product_id
                if updated != record:
                    updated_records[candidate_id] = updated
                    changed = True
            if changed:
                options[CONF_NATIVE_ZENDURE_DEVICE_SETUPS] = {
                    **setup_map, "devices": updated_records,
                }
                hass.config_entries.async_update_entry(entry, options=options)

        migration = entry.data.get("v5_migration", {})
        migration_bound_device = (
            migration.get("native_candidate_id")
            if isinstance(migration, dict)
            and migration.get("binding_state") == "confirmed"
            else None
        )
        coordinator.native_zendure = NativeZendureRuntime(
            hass,
            app_token=entry.options.get(CONF_NATIVE_ZENDURE_APP_TOKEN),
            selected_device=entry.options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE),
            migration_bound_device=migration_bound_device,
            device_setups=entry.options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS),
            battery_groups=entry.options.get(CONF_BATTERY_GROUPS),
            control_enabled=bool(
                entry.options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)
            ),
            always_smart_mode_1=bool(
                entry.options.get(CONF_NATIVE_ZENDURE_ALWAYS_SMART_MODE_1, True)
            ),
            control_transport=entry.options.get(
                CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT
            ),
            local_mqtt_server=entry.options.get(
                CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER
            ),
            local_mqtt_port=entry.options.get(
                CONF_NATIVE_ZENDURE_LOCAL_MQTT_PORT, 1883
            ),
            local_mqtt_username=entry.options.get(
                CONF_NATIVE_ZENDURE_LOCAL_MQTT_USERNAME, ""
            ),
            local_mqtt_password=entry.options.get(
                CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD, ""
            ),
            notify=coordinator.async_update_listeners,
            remember_local_identities=remember_local_identities,
        )
    load_training = getattr(coordinator, "async_load_regulation_training", None)
    if callable(load_training):
        await load_training()
    hass.data[DOMAIN][entry.entry_id] = coordinator

    initialize_direct_shelly = getattr(
        coordinator, "async_initialize_direct_shelly_grid", None
    )
    if callable(initialize_direct_shelly):
        await initialize_direct_shelly()
    await coordinator.async_config_entry_first_refresh()
    if handed_off_recorder is not None:
        handoff.discard_if_same(entry.entry_id, handed_off_recorder)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.native_zendure.start()
    start_grid_event_refresh = getattr(
        coordinator, "async_start_grid_event_refresh", None
    )
    grid_event_unsubscribe = (
        start_grid_event_refresh() if callable(start_grid_event_refresh) else None
    )
    if grid_event_unsubscribe is not None:
        if hasattr(entry, "async_on_unload"):
            entry.async_on_unload(grid_event_unsubscribe)
        else:
            grid_event_unsubscribe()
    from .dashboard import async_update_dashboard_panel

    await async_update_dashboard_panel(hass)
    if hasattr(entry, "async_on_unload") and hasattr(entry, "add_update_listener"):
        entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
        if coordinator:
            measurement_task = getattr(coordinator, "_surplus_measurement_task", None)
            if measurement_task is not None and not measurement_task.done():
                measurement_task.cancel()
                try:
                    await measurement_task
                except asyncio.CancelledError:
                    pass
            checkpoint_training = getattr(
                coordinator, "async_checkpoint_regulation_training", None
            )
            if callable(checkpoint_training):
                await checkpoint_training(force=True)
            handoff: DebugRecorderHandoff = hass.data.setdefault(
                f"{DOMAIN}_debug_recorder_handoff", DebugRecorderHandoff()
            )
            handoff.retain_if_active(
                entry.entry_id, coordinator.debug_recorder_for_reload
            )
            handoff.retain_package(entry.entry_id, coordinator.debug_last_package_path)
            await coordinator.native_zendure.async_stop()
            shutdown = getattr(coordinator, "async_shutdown", None)
            if shutdown is not None:
                await shutdown()
            hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        from .dashboard import async_update_dashboard_panel

        await async_update_dashboard_panel(hass)
    return unload_ok


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device_entry
) -> bool:
    """Allow removal of Zendure devices no longer present in discovery.

    A missing device can be temporarily offline, so deletion is offered only
    after the native runtime no longer reports its public device ID. Pack
    devices can be removed first; then their parent system can be removed.
    """

    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is None:
        return False
    native = getattr(coordinator, "native_zendure", None)
    if native is None:
        return False

    identifier = next(
        (
            value
            for domain, value in device_entry.identifiers
            if domain == DOMAIN and isinstance(value, str)
        ),
        None,
    )
    if identifier is None:
        return False

    # Home Assistant treats systems with battery-pack child devices as
    # composite devices. Require those stale children to be removed first so
    # a failed parent deletion cannot partially purge the BSFAI configuration.
    from homeassistant.helpers import device_registry as dr

    registry = dr.async_get(hass)
    if any(
        child.via_device_id == device_entry.id
        for child in dr.async_entries_for_config_entry(registry, entry.entry_id)
    ):
        return False

    pack_prefix = "native_zendure_pack_"
    system_prefix = "native_zendure_"
    if identifier.startswith(pack_prefix):
        public_id = identifier[len(pack_prefix):]
        if any(
            pack.public_id == public_id
            for system in native.hardware_overview()
            for pack in system.packs
        ):
            return False
        return True

    if not identifier.startswith(system_prefix):
        return False
    public_id = identifier[len(system_prefix):]
    if any(system.public_id == public_id for system in native.hardware_overview()):
        return False

    system_id = native.setup_id_for_public_id(public_id)
    if system_id is None:
        return False

    options = dict(entry.options)
    setup_map = options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS, {})
    if isinstance(setup_map, dict):
        setup_map = dict(setup_map)
        records = setup_map.get("devices", {})
        if isinstance(records, dict):
            records = dict(records)
            records.pop(system_id, None)
            setup_map["devices"] = records
        options[CONF_NATIVE_ZENDURE_DEVICE_SETUPS] = setup_map

    if options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE) == system_id:
        options.pop(CONF_NATIVE_ZENDURE_SELECTED_DEVICE, None)

    group_config = options.get(CONF_BATTERY_GROUPS, {})
    if isinstance(group_config, dict):
        group_config = dict(group_config)
        groups = group_config.get("groups", {})
        if isinstance(groups, dict):
            groups = dict(groups)
            for group_id, group in tuple(groups.items()):
                if not isinstance(group, dict):
                    continue
                updated_group = dict(group)
                members = group.get("members", [])
                if not isinstance(members, list):
                    members = []
                updated_group["members"] = [
                    member
                    for member in members
                    if member != system_id
                ]
                groups[group_id] = updated_group
            group_config["groups"] = groups
        options[CONF_BATTERY_GROUPS] = group_config

    topology = options.get(CONF_ELECTRICAL_TOPOLOGY, {})
    if isinstance(topology, dict):
        topology = dict(topology)
        connections = topology.get("connections", [])
        if not isinstance(connections, list):
            connections = []
        topology["connections"] = [
            connection
            for connection in connections
            if not isinstance(connection, dict)
            or connection.get("device_id") != system_id
        ]
        options[CONF_ELECTRICAL_TOPOLOGY] = topology

    hass.config_entries.async_update_entry(entry, options=options)
    native.remove_device_setup(system_id)
    from .dashboard import async_update_dashboard_panel

    await async_update_dashboard_panel(hass)
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload after options changes, including native discovery setup."""

    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None:
        previous_cooling = getattr(
            coordinator, "_external_cooling_loaded_options", None
        )
        if previous_cooling is not None:
            previous_without_cooling = dict(previous_cooling)
            current_without_cooling = dict(entry.options)
            previous_without_cooling.pop(CONF_EXTERNAL_COOLING, None)
            current_without_cooling.pop(CONF_EXTERNAL_COOLING, None)
            if (
                previous_without_cooling == current_without_cooling
                and previous_cooling != dict(entry.options)
            ):
                await coordinator.update_external_cooling_options(entry.options)
                return
        previous = getattr(coordinator, "_surplus_loaded_options", None)
        current = dict(entry.options)
        if previous is not None and only_surplus_loads_changed(previous, current):
            await coordinator.update_surplus_load_options(current)
            return
    await hass.config_entries.async_reload(entry.entry_id)

async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate old config entries to new version."""
    new_version = int(entry.version)
    new_data = dict(entry.data)
    new_options = remove_deprecated_profile_overrides(entry.options)

    if new_version == 1:
        # Falls pack_capacity_kwh noch nicht existiert → Default setzen
        if "pack_capacity_kwh" not in new_data:
            new_data["pack_capacity_kwh"] = 2.88
        new_version = 2

    if new_version == 2:
        # V4.3.0-dev8.1:
        # The improved power regulation is now the only active command path.
        # Remove the obsolete user switch, including stored False values from
        # existing installations.
        new_options.pop("regulation_v42_enabled", None)
        new_version = 3

    if new_version == 3:
        from .v5_migration import initial_v5_migration_state

        # Retain every V4.7 setting and the authoritative Z-HA path. Native
        # discovery and identity migration are not native-write consent.
        new_data.setdefault(
            "v5_migration",
            dict(initial_v5_migration_state(entry.entry_id).as_dict()),
        )
        new_version = 4

    if new_version == 4:
        # The old options UI allowed a per-entry SoC discharge resume margin.
        # Current device profiles own this value; remove stale user overrides.
        new_options = remove_deprecated_profile_overrides(new_options)
        new_version = 5

    if new_version == 5:
        new_options[CONF_BATTERY_GROUPS] = migrate_single_device_group(
            new_options.get(CONF_BATTERY_GROUPS),
            setup_map=new_options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS),
            selected_device_id=(
                new_options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
                or new_data.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
            ),
        )
        new_version = 6

    if new_version == 6:
        from .v6_migration import migrate_legacy_energy_scope

        new_options[CONF_BATTERY_GROUPS] = migrate_single_device_group(
            new_options.get(CONF_BATTERY_GROUPS),
            setup_map=new_options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS),
            selected_device_id=(
                new_options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
                or new_data.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
            ),
        )
        try:
            new_options[CONF_ENERGY_SCOPES] = migrate_legacy_energy_scope(
                options=new_options,
                data=new_data,
            )
        except (TypeError, ValueError):
            # Keep the original V5 sources authoritative if an incomplete or
            # conflicting legacy mapping cannot be represented safely.
            _LOGGER.warning(
                "Could not migrate legacy energy settings for entry %s; "
                "preserving them for reconfiguration",
                entry.entry_id,
                exc_info=True,
            )
        new_version = 7

    if (
        new_version != entry.version
        or new_data != dict(entry.data)
        or new_options != dict(entry.options)
    ):
        hass.config_entries.async_update_entry(
            entry,
            data=new_data,
            options=new_options,
            version=new_version,
        )

    return True
