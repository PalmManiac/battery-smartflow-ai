"""Allow-listed Local MQTT commands for verified ZendureLegacy models."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Callable, Mapping, Protocol

from ...core.models import ZendureTransport
from ...native_command_verification import (
    NativeCommandVerificationManager,
    ReadbackPolicy,
)
from ...native_device_command_gate import AuthorizedNativeCommand
from .ace1500 import (
    ACE1500_MODE_HUB_PAIRED,
    ACE1500_MODE_METADATA_KEY,
    ACE1500_MODE_STANDALONE,
    ACE1500_PROFILE_KEY,
    ace1500_input_limit_w,
    ace1500_none_invocation,
)
from .cloud import ZendureCloudBootstrap
from .cloud_mqtt_commands import CloudPropertyWrite
from .device_matrix import VerificationLevel, resolve_zendure_device


class LocalMqttCommandStatus(StrEnum):
    SENT = "sent"
    REJECTED = "rejected"
    TRANSPORT_ERROR = "transport_error"


@dataclass(frozen=True, slots=True)
class LocalMqttInvocation:
    function: str
    arguments: tuple[Mapping[str, Any], ...]
    expected_properties: Mapping[str, float]


@dataclass(frozen=True, slots=True)
class LocalMqttPropertiesWrite:
    properties: Mapping[str, int]
    expected_properties: Mapping[str, float]
    before_invocation: LocalMqttInvocation | None = None


@dataclass(frozen=True, slots=True)
class LocalMqttCommandResult:
    status: LocalMqttCommandStatus
    reason: str
    verification_ids: tuple[str, ...] = ()
    publishes_sent: int = 0


class LocalMqttPublisher(Protocol):
    def write_properties(
        self,
        product_id: str,
        device_id: str,
        writes: tuple[CloudPropertyWrite, ...],
    ) -> bool: ...

    def invoke_function(
        self,
        product_id: str,
        device_id: str,
        invocation: LocalMqttInvocation,
        message_id: int,
        timestamp: int,
    ) -> bool: ...


def _device_profile_key(bootstrap: ZendureCloudBootstrap, device_id: str) -> str:
    device = next(
        (item for item in bootstrap.devices if item.candidate.candidate_id == device_id),
        None,
    )
    matrix = resolve_zendure_device(device.candidate.identity) if device else None
    return matrix.profile_key if matrix else ""


def map_local_mqtt_command(
    authorized: AuthorizedNativeCommand,
    bootstrap: ZendureCloudBootstrap,
) -> LocalMqttInvocation | LocalMqttPropertiesWrite:
    """Map an approved local command to its typed Zendure MQTT operation."""

    if not isinstance(authorized, AuthorizedNativeCommand):
        raise ValueError("gate_authorization_required")
    if authorized.transport is not ZendureTransport.LOCAL_MQTT:
        raise ValueError("wrong_transport")
    device = next(
        (
            item
            for item in bootstrap.devices
            if item.candidate.candidate_id == authorized.device_id
        ),
        None,
    )
    if device is None:
        raise ValueError("device_not_found")
    matrix = resolve_zendure_device(device.candidate.identity)
    if (
        matrix is None
        or not matrix.native_control_approved
        or matrix.transport(ZendureTransport.LOCAL_MQTT).write
        is not VerificationLevel.VERIFIED
    ):
        raise ValueError("model_not_approved")

    command = authorized.command
    if command.should_write_min_soc or command.should_write_max_soc:
        raise ValueError("soc_command_not_approved")
    input_w = _whole_watts(command.input_limit_w)
    output_w = _whole_watts(command.output_limit_w)
    model = matrix.profile_key

    if model == ACE1500_PROFILE_KEY:
        ace_mode = command.metadata.get(ACE1500_MODE_METADATA_KEY)
        if ace_mode == ACE1500_MODE_STANDALONE:
            ace_input = (
                ace1500_input_limit_w(input_w)
                if command.ac_mode == "input"
                else 0
            )
            properties = (
                {"inputLimit": -ace_input}
                if command.should_write_input
                else {}
            )
            expected = {
                # The normalizer exposes ACE inputLimit as a positive
                # magnitude even when the standalone wire value is negative.
                "inputLimit": float(ace_input)
            } if properties else {}
            invocation = LocalMqttInvocation(
                "deviceAutomation",
                (ace1500_none_invocation(),),
                {},
            )
            return LocalMqttPropertiesWrite(
                properties,
                expected,
                before_invocation=invocation,
            )
        if ace_mode not in {None, ACE1500_MODE_HUB_PAIRED}:
            raise ValueError("unsupported_ace1500_mode")
        if input_w > 0:
            auto_value = {
                "chargingType": 1,
                "chargingPower": -input_w,
                "freq": 0,
                "outPower": 0,
            }
        elif output_w > 0:
            auto_value = {
                "chargingType": 0,
                "chargingPower": 0,
                "freq": 0,
                "outPower": output_w,
            }
        else:
            auto_value = {
                "chargingType": 0,
                "chargingPower": 0,
                "freq": 0,
                "outPower": 0,
            }
        active = input_w > 0 or output_w > 0
        return LocalMqttInvocation(
            "deviceAutomation",
            (
                {
                    "autoModelProgram": 2 if active else 0,
                    "autoModelValue": auto_value,
                    "msgType": 1,
                    "autoModel": 8 if active else 0,
                },
            ),
            {"inputLimit": float(input_w), "outputLimit": float(output_w)},
        )

    if (
        model == "Hyper 2000"
        and input_w == 0
        and output_w == 0
        and command.should_write_input
        and command.should_write_output
    ):
        # Hyper power-off can leave a previously configured limit active.
        # Zero both hardware limits directly so handover verification observes
        # the stop that the group controller is waiting for.
        properties = {
            "inputLimit": 0,
            "outputLimit": 0,
        }
        if command.should_write_mode:
            properties = {
                "acMode": 1 if command.ac_mode == "input" else 2,
                **properties,
            }
        return LocalMqttPropertiesWrite(
            properties,
            {name: float(value) for name, value in properties.items()},
        )

    if command.ac_mode == "input" and input_w > 0:
        if model != "Hyper 2000":
            raise ValueError("input_not_supported")
        return LocalMqttInvocation(
            "deviceAutomation",
            (
                {
                    "autoModelProgram": 1,
                    "autoModelValue": {
                        "chargingType": 1,
                        "price": 2,
                        "chargingPower": input_w,
                        "prices": [1] * 24,
                        "outPower": 0,
                        "freq": 0,
                    },
                    "msgType": 1,
                    "autoModel": 8,
                },
            ),
            {"inputLimit": float(input_w), "outputLimit": 0.0},
        )

    if command.ac_mode == "output" and output_w > 0:
        auto_value: Any = (
            {
                "chargingType": 0,
                "chargingPower": 0,
                "freq": 0,
                "outPower": output_w,
            }
            if model == "Hyper 2000"
            else output_w
        )
        return LocalMqttInvocation(
            "deviceAutomation",
            (
                {
                    "autoModelProgram": 2,
                    "autoModelValue": auto_value,
                    "msgType": 1,
                    "autoModel": 8,
                },
            ),
            {"outputLimit": float(output_w), "inputLimit": 0.0},
        )

    auto_value = (
        {
            "chargingType": 0,
            "chargingPower": 0,
            "freq": 0,
            "outPower": 0,
        }
        if model == "Hyper 2000"
        else 0
    )
    return LocalMqttInvocation(
        "deviceAutomation",
        (
            {
                "autoModelProgram": 0,
                "autoModelValue": auto_value,
                "msgType": 1,
                "autoModel": 0,
            },
        ),
        {"inputLimit": 0.0, "outputLimit": 0.0},
    )


class ZendureLocalMqttCommandAdapter:
    """Publish one allow-listed invocation and correlate later reports."""

    def __init__(
        self,
        bootstrap: ZendureCloudBootstrap,
        publisher: LocalMqttPublisher,
        verification: NativeCommandVerificationManager,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._bootstrap = bootstrap
        self._publisher = publisher
        self._verification = verification
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._message_id = 0

    def execute(self, authorized: AuthorizedNativeCommand) -> LocalMqttCommandResult:
        now = self._clock()
        try:
            mapped_command = map_local_mqtt_command(authorized, self._bootstrap)
        except ValueError as error:
            return LocalMqttCommandResult(LocalMqttCommandStatus.REJECTED, str(error))

        profile_key = _device_profile_key(self._bootstrap, authorized.device_id)
        legacy_automation = (
            isinstance(mapped_command, LocalMqttInvocation)
            and mapped_command.function == "deviceAutomation"
            and profile_key in {"Hyper 2000", ACE1500_PROFILE_KEY}
        )
        product_id = _product_id(self._bootstrap, authorized.device_id)
        device_id = _device_id(self._bootstrap, authorized.device_id)
        message_id = self._message_id + 1
        publishes_sent = 0

        if (
            isinstance(mapped_command, LocalMqttPropertiesWrite)
            and mapped_command.before_invocation is not None
        ):
            try:
                invoked = self._publisher.invoke_function(
                    product_id,
                    device_id,
                    mapped_command.before_invocation,
                    message_id,
                    int(now.timestamp()),
                )
            except Exception:  # noqa: BLE001 - contain local publisher errors
                invoked = False
            if not invoked:
                self._message_id = message_id
                return LocalMqttCommandResult(
                    LocalMqttCommandStatus.TRANSPORT_ERROR,
                    "invoke_failed",
                    publishes_sent=0,
                )
            publishes_sent += 1
            self._message_id = message_id
            message_id += 1

        prepared: list[str] = []
        for property_name, value in mapped_command.expected_properties.items():
            if legacy_automation and value <= 0:
                # The automation invocation does not write these inactive
                # limits as properties; there is no exact echo to verify.
                continue
            effect_only = legacy_automation and value > 0
            verification = self._verification.prepare(
                device_id=authorized.device_id,
                command_type=(
                    f"deviceAutomation_{property_name}_effect"
                    if effect_only
                    else property_name
                ),
                target_key=property_name,
                transport=ZendureTransport.LOCAL_MQTT,
                requested_value=value,
                final_value=value,
                readback=ReadbackPolicy(property_name, value, 1.0),
                prepared_at=now,
                max_attempts=1,
            )
            self._verification.gate(verification.command_id, accepted=True, at=now)
            self._verification.sent(verification.command_id, at=now)
            prepared.append(verification.command_id)

        try:
            if isinstance(mapped_command, LocalMqttPropertiesWrite):
                if mapped_command.properties:
                    writes = tuple(
                        CloudPropertyWrite(
                            property_name,
                            value,
                            message_id,
                            int(now.timestamp()),
                        )
                        for property_name, value in mapped_command.properties.items()
                    )
                    sent = self._publisher.write_properties(
                        product_id,
                        device_id,
                        writes,
                    )
                    publishes_sent += 1
                    self._message_id = message_id
                else:
                    sent = publishes_sent > 0
            else:
                sent = self._publisher.invoke_function(
                    product_id,
                    device_id,
                    mapped_command,
                    message_id,
                    int(now.timestamp()),
                )
                publishes_sent += 1
                self._message_id = message_id
        except Exception:  # noqa: BLE001 - keep local publisher failures contained
            sent = False
        for command_id in prepared:
            self._verification.transport_result(
                command_id,
                ok=sent,
                status="published" if sent else "publish_failed",
                at=self._clock(),
            )
        return LocalMqttCommandResult(
            LocalMqttCommandStatus.SENT
            if sent
            else LocalMqttCommandStatus.TRANSPORT_ERROR,
            "awaiting_readback" if sent else "publish_failed",
            tuple(prepared),
            publishes_sent if sent else max(0, publishes_sent - 1),
        )

    def observe_properties(
        self,
        *,
        device_id: str,
        properties: Mapping[str, object],
        observed_at: datetime,
        retained: bool = False,
    ) -> int:
        confirmed = 0
        if not retained:
            for target_key, measured_key, direction in (
                ("outputLimit", "outputHomePower", "output"),
                ("inputLimit", "gridInputPower", "input"),
            ):
                command = self._verification.active_for(device_id, target_key)
                if (
                    command is None
                    or command.command_type
                    != f"deviceAutomation_{target_key}_effect"
                ):
                    continue
                try:
                    power_w = float(properties.get(measured_key))
                except (TypeError, ValueError):
                    power_w = 0.0
                if math.isfinite(power_w) and power_w > 30.0:
                    if self._verification.observe_effect_without_readback(
                        command.command_id,
                        observed_at=observed_at,
                        reason=f"measured_ac_{direction}_active_setpoint_unverified",
                    ):
                        confirmed += 1
        for property_name, raw_value in properties.items():
            active = self._verification.active_for(device_id, property_name)
            if active is None or isinstance(raw_value, bool):
                continue
            if active.command_type.startswith("deviceAutomation_"):
                continue
            try:
                value = float(raw_value)
            except (TypeError, ValueError):
                continue
            if self._verification.observe_readback(
                active.command_id,
                device_id=device_id,
                property_name=property_name,
                value=value,
                observed_at=observed_at,
                source_transport=ZendureTransport.LOCAL_MQTT,
                retained=retained,
            ):
                confirmed += 1
        return confirmed


def _whole_watts(value: float) -> int:
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("invalid_power_value")
    return int(round(number))


def _device(bootstrap: ZendureCloudBootstrap, candidate_id: str):
    return next(
        (
            item
            for item in bootstrap.devices
            if item.candidate.candidate_id == candidate_id
        ),
        None,
    )


def _device_id(bootstrap: ZendureCloudBootstrap, candidate_id: str) -> str:
    item = _device(bootstrap, candidate_id)
    value = item.candidate.identity.device_id if item is not None else None
    if not value:
        raise ValueError("device_id_missing")
    return value


def _product_id(bootstrap: ZendureCloudBootstrap, candidate_id: str) -> str:
    item = _device(bootstrap, candidate_id)
    value = item.candidate.identity.product_id if item is not None else None
    if not value:
        raise ValueError("product_id_missing")
    return value
