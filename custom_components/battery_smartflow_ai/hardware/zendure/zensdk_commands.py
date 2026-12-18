"""Typed, fail-closed ZenSDK command mapping for Zendure devices."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum

from ...core.models import ZendureTransport
from ...native_command_verification import (
    NativeCommandVerificationManager,
    ReadbackPolicy,
)
from ...native_device_command_gate import AuthorizedNativeCommand
from .cloud import ZendureCloudBootstrap
from .device_matrix import VerificationLevel, resolve_zendure_device
from .privacy import public_device_id
from .zensdk import GetJson, async_write_zensdk_properties


class ZenSdkCommandStatus(StrEnum):
    """Result of the HTTP transport step, not device confirmation."""

    SENT = "sent"
    REJECTED = "rejected"
    TRANSPORT_ERROR = "transport_error"


@dataclass(frozen=True, slots=True)
class ZenSdkCommandWrite:
    """One approved ZenSDK write set plus its readback contracts."""

    properties: Mapping[str, int]
    request_id: int


@dataclass(frozen=True, slots=True)
class ZenSdkCommandResult:
    """Privacy-safe command result retained while readback is pending."""

    status: ZenSdkCommandStatus
    reason: str
    verification_ids: tuple[str, ...] = ()
    writes_sent: int = 0
    requests_sent: int = 0
    http_status: int | None = None


def map_zensdk_command(
    authorized: AuthorizedNativeCommand,
    bootstrap: ZendureCloudBootstrap,
    *,
    first_request_id: int,
) -> ZenSdkCommandWrite:
    """Map a neutral command without needlessly rewriting the direction."""

    if not isinstance(authorized, AuthorizedNativeCommand):
        raise ValueError("gate_authorization_required")
    if authorized.transport is not ZendureTransport.ZENSDK:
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
    if matrix is None or not matrix.native_control_approved:
        raise ValueError("model_not_approved")
    if (
        matrix.transport(ZendureTransport.ZENSDK).write
        is not VerificationLevel.VERIFIED
    ):
        raise ValueError("transport_not_approved")

    command = authorized.command
    requested: dict[str, int] = {}
    # Direction changes, charging updates and an explicit stop must reach the
    # device as one complete state.  During a running discharge, keep avoiding
    # repeated ``acMode`` writes (which can reprocess the direction), but always
    # reassert ``smartMode=1`` alongside a positive output correction. Without
    # it, a correction after a previous stop can remain in persistent-storage
    # mode even though the device is active again.
    complete_directional_write = (
        command.should_write_mode
        or command.should_write_input
        or (
            command.should_write_output
            and _whole_watts(command.output_limit_w) == 0
        )
    )
    if complete_directional_write:
        input_w = _whole_watts(command.input_limit_w)
        output_w = _whole_watts(command.output_limit_w)
        active_w = input_w if command.ac_mode == "input" else output_w
        requested.update({
            "smartMode": matrix.smart_mode_for_setpoint(
                active_w, command.metadata
            ),
            "acMode": 1 if command.ac_mode == "input" else 2,
            "outputLimit": 0 if command.ac_mode == "input" else output_w,
            "inputLimit": input_w if command.ac_mode == "input" else 0,
        })
    elif command.should_write_output:
        output_w = _whole_watts(command.output_limit_w)
        requested.update({
            "smartMode": matrix.smart_mode_for_setpoint(
                output_w, command.metadata
            ),
            "outputLimit": output_w,
        })
    if command.should_write_min_soc:
        requested["minSoc"] = _soc_tenths(command.min_soc_pct)
    if command.should_write_max_soc:
        requested["socSet"] = _soc_tenths(command.max_soc_pct)
    if command.should_write_offgrid_mode:
        requested["gridOffMode"] = {
            "normal": 0,
            "eco": 1,
            "off": 2,
        }[command.offgrid_mode]
    if not requested:
        raise ValueError("empty_command")

    for property_name in requested:
        if (
            matrix.property_write_level(ZendureTransport.ZENSDK, property_name)
            is not VerificationLevel.VERIFIED
        ):
            raise ValueError(f"property_not_approved:{property_name}")
    return ZenSdkCommandWrite(dict(requested), first_request_id)


class ZendureZenSdkCommandAdapter:
    """Send typed ZenSDK writes once and correlate fresh readback reports."""

    def __init__(
        self,
        bootstrap: ZendureCloudBootstrap,
        post_json: GetJson,
        verification: NativeCommandVerificationManager,
        *,
        clock: Callable[[], datetime] | None = None,
        address_overrides: Mapping[str, str] | None = None,
    ) -> None:
        self._bootstrap = bootstrap
        self._post_json = post_json
        self._verification = verification
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._address_overrides = dict(address_overrides or {})
        self._request_id = 0
        self._last_diagnostics: dict[str, object] | None = None
        self._last_diagnostics_by_device: dict[str, dict[str, object]] = {}

    def diagnostics(self) -> dict[str, object] | None:
        """Return the latest payload-free, privacy-safe ZenSDK write result."""

        return dict(self._last_diagnostics) if self._last_diagnostics else None

    def diagnostics_by_device(self) -> dict[str, dict[str, object]]:
        """Return the latest write for each device using public diagnostic IDs."""
        return {
            public_device_id(device_id): dict(details)
            for device_id, details in self._last_diagnostics_by_device.items()
        }

    async def execute(
        self, authorized: AuthorizedNativeCommand
    ) -> ZenSdkCommandResult:
        """POST one approved write set; never retry or fall back."""

        now = self._clock()
        try:
            write = map_zensdk_command(
                authorized,
                self._bootstrap,
                first_request_id=self._request_id + 1,
            )
        except ValueError as error:
            return ZenSdkCommandResult(ZenSdkCommandStatus.REJECTED, str(error))

        prepared: list[tuple[str, int, str]] = []
        for property_name, value in write.properties.items():
            verification = self._verification.prepare(
                device_id=authorized.device_id,
                command_type=property_name,
                target_key=property_name,
                transport=ZendureTransport.ZENSDK,
                requested_value=value,
                final_value=value,
                readback=ReadbackPolicy(
                    property_name,
                    value,
                    0.0,
                ),
                prepared_at=now,
                max_attempts=1,
            )
            self._verification.gate(
                verification.command_id, accepted=True, at=now
            )
            prepared.append((property_name, value, verification.command_id))

        for _property_name, _value, command_id in prepared:
            self._verification.sent(command_id, at=self._clock())
        # The id belongs to an attempted request, even after an ambiguous
        # timeout. A request is never retried or split after it is sent.
        self._request_id = write.request_id
        outcome = await async_write_zensdk_properties(
            self._bootstrap,
            authorized.device_id,
            write.properties,
            write.request_id,
            self._post_json,
            address_override=self._address_overrides.get(authorized.device_id),
        )
        self._last_diagnostics = {
            "recorded_at": self._clock(),
            "device_id": authorized.device_id,
            "properties": sorted(write.properties),
            "requested_properties": dict(write.properties),
            "result": outcome.result,
            "http_status": outcome.http_status,
            "address_source": outcome.address_source,
            "error_type": outcome.error_type,
            "elapsed_seconds": outcome.elapsed_seconds,
        }
        self._last_diagnostics_by_device[authorized.device_id] = self._last_diagnostics
        for _property_name, _value, command_id in prepared:
            self._verification.transport_result(
                command_id,
                ok=outcome.accepted,
                status=(
                    f"http_{outcome.http_status}"
                    if outcome.http_status is not None
                    else outcome.result
                ),
                at=self._clock(),
            )
        if not outcome.accepted:
            return ZenSdkCommandResult(
                status=ZenSdkCommandStatus.TRANSPORT_ERROR,
                reason=outcome.result,
                verification_ids=tuple(item[2] for item in prepared),
                writes_sent=0,
                requests_sent=1,
                http_status=outcome.http_status,
            )

        return ZenSdkCommandResult(
            status=ZenSdkCommandStatus.SENT,
            reason="awaiting_readback",
            verification_ids=tuple(item[2] for item in prepared),
            writes_sent=len(prepared),
            requests_sent=1,
            http_status=outcome.http_status,
        )

    def observe_properties(
        self,
        *,
        device_id: str,
        properties: Mapping[str, object],
        observed_at: datetime,
    ) -> int:
        """Confirm only a new report for the exact device and property."""

        confirmed = 0
        for property_name, raw_value in properties.items():
            active = self._verification.active_for(device_id, property_name)
            if active is None or isinstance(raw_value, bool):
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
                source_transport=ZendureTransport.ZENSDK,
            ):
                confirmed += 1
        return confirmed


def _whole_watts(value: float) -> int:
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("invalid_power_value")
    return int(round(number))


def _soc_tenths(value: float | None) -> int:
    if value is None:
        raise ValueError("missing_soc_value")
    number = float(value)
    if number < 0 or number > 100:
        raise ValueError("invalid_soc_value")
    return int(round(number * 10))
