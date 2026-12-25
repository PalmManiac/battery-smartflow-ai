"""State-reading Zendure Cloud MQTT transport with typed property writes.

The public transport surface deliberately contains no arbitrary publish API.
State requests and gate-authorized commands use separately typed methods while
credentials remain inside the transport boundary.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import random
import socket
import ssl
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Protocol
from urllib.parse import urlsplit

from ...native_command_verification import NativeCommandVerificationManager
from ...native_device_command_gate import AuthorizedNativeCommand
from .cloud import CloudMqttCredentials, ZendureCloudBootstrap
from .cloud_mqtt_commands import (
    CloudCommandResult,
    CloudCommandStatus,
    CloudFunctionInvocation,
    CloudPropertyWrite,
    ZendureCloudCommandAdapter,
)
from .privacy import ZendureDiagnosticSanitizer, public_device_id
from .device_matrix import resolve_zendure_device
from ...native_cloud_refresh import CLOUD_TELEMETRY_REFRESH_AGE_SECONDS

CLOUD_STATE_METADATA_KEYS = frozenset(
    {
        "sn",
        "deviceKey",
        "productKey",
        "productModel",
        "deviceName",
        "online",
        "isHA",
        "packData",
        "timestamp",
        "ts",
    }
)


_LOGGER = logging.getLogger(__name__)
_MAX_RETAINED_MESSAGES = 10_000
_MAX_RECENT_DIAGNOSTIC_MESSAGES = 256
_MAX_DIAGNOSTIC_PROPERTY_NAMES = 100
_COMMAND_READBACK_TIMEOUT_SECONDS = 15.0
_SUBSCRIPTION_ACK_TIMEOUT_SECONDS = 5.0


class CloudMqttError(Exception):
    """Safe, classified Cloud MQTT failure."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class ConnectionState(StrEnum):
    """Observable state of the read-only Cloud transport."""

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"
    STOPPED = "stopped"


@dataclass(frozen=True, slots=True)
class CloudMqttMessage:
    """One lossless inbound MQTT message plus safe routing metadata."""

    received_at: datetime
    topic: str
    payload: bytes = field(repr=False)
    parsed_payload: Any = field(repr=False)
    payload_format: str
    device_candidate_id: str | None
    pack_id: str | None
    known_topic: bool
    session_number: int
    transport: str = "cloud_mqtt"
    retained: bool = False


@dataclass(slots=True)
class CloudMqttDeviceState:
    """Freshness facts observed for one discovered main device."""

    last_message_at: datetime | None = None
    online: bool | None = None
    property_updated_at: dict[str, datetime] = field(default_factory=dict)


MessageCallback = Callable[[str, bytes, bool], None]
ConnectCallback = Callable[[bool, str | None], None]
DisconnectCallback = Callable[[str | None], None]


class CloudMqttSession(Protocol):
    """Minimal typed session contract without an arbitrary publish surface."""

    def set_callbacks(
        self,
        on_connect: ConnectCallback,
        on_disconnect: DisconnectCallback,
        on_message: MessageCallback,
    ) -> None: ...

    def connect(self) -> None: ...

    def subscribe(self, topics: tuple[str, ...]) -> None: ...

    def request_all(
        self,
        product_id: str,
        device_id: str,
        message_id: int,
        timestamp: int,
    ) -> None: ...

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
        invocation: CloudFunctionInvocation,
        message_id: int,
        timestamp: int,
    ) -> bool: ...

    def disconnect(self) -> None: ...

    @property
    def connection_phase(self) -> str: ...

    @property
    def connection_diagnostics(self) -> Mapping[str, str | bool | int | None]: ...


SessionFactory = Callable[[CloudMqttCredentials], CloudMqttSession]


class ZendureCloudMqttTransport:
    """Receive all Cloud MQTT traffic for every discovered Zendure system."""

    def __init__(
        self,
        bootstrap: ZendureCloudBootstrap,
        *,
        session_factory: SessionFactory | None = None,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] | None = None,
        reconnect_delays: tuple[float, ...] = (1.0, 2.0, 5.0, 15.0, 30.0),
        max_messages: int = _MAX_RETAINED_MESSAGES,
        use_assigned_client_id: bool = True,
    ) -> None:
        self._bootstrap = bootstrap
        self._session_factory = session_factory or (
            PahoZendureCloudMqttSession
            if use_assigned_client_id
            else PahoReadOnlyMqttSession
        )
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._monotonic = monotonic or time.monotonic
        self._reconnect_delays = reconnect_delays
        self._messages: deque[CloudMqttMessage] = deque(maxlen=max_messages)
        self._diagnostic_messages: deque[dict[str, Any]] = deque(
            maxlen=_MAX_RECENT_DIAGNOSTIC_MESSAGES
        )
        self._diagnostic_message_count = 0
        self._state = ConnectionState.DISCONNECTED
        self._session: CloudMqttSession | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._connected = asyncio.Event()
        self._connect_failure: str | None = None
        self._stopping = False
        self._disconnect_reported = False
        self._disconnect_count = 0
        self._reconnect_count = 0
        self._last_disconnect_category = "none"
        self._reconnect_task: asyncio.Task[None] | None = None
        self._connect_task: asyncio.Task[None] | None = None
        self._session_number = 0
        self._request_message_id = 0
        self._state_read_times: dict[str, float] = {}
        self._state_read_counts: dict[str, int] = {}
        self._state_read_failures = 0
        self._last_message_at: datetime | None = None
        self._last_connection_phase = "not_started"
        self._last_connection_diagnostics: dict[
            str, str | bool | int | None
        ] = {
            "credential_source": "cloud_mqtt_block",
            "transport_security": "unknown",
            "endpoint_scope": "unknown",
            "socket_family": "unknown",
            "connect_packet_sent": False,
        }
        self._subscribed_topics: tuple[str, ...] = ()
        self._verification = NativeCommandVerificationManager()
        self._command_adapter: ZendureCloudCommandAdapter | None = None
        self._command_lock = asyncio.Lock()
        self._command_timeout_tasks: set[asyncio.Task[None]] = set()
        self._devices = {
            item.candidate.candidate_id: CloudMqttDeviceState(
                online=item.online
            )
            for item in bootstrap.devices
        }
        self._routes: list[tuple[str, str, str | None]] = []
        for item in bootstrap.devices:
            identity = item.candidate.identity
            if identity.device_id:
                self._routes.append(
                    (identity.device_id, item.candidate.candidate_id, identity.product_id)
                )

    @property
    def state(self) -> ConnectionState:
        return self._state

    @property
    def messages(self) -> tuple[CloudMqttMessage, ...]:
        return tuple(self._messages)

    @property
    def last_message_at(self) -> datetime | None:
        return self._last_message_at

    @property
    def device_states(self) -> Mapping[str, CloudMqttDeviceState]:
        return dict(self._devices)

    @property
    def state_refresh_diagnostics(self) -> dict[str, Any]:
        return {
            "minimum_interval_seconds": CLOUD_TELEMETRY_REFRESH_AGE_SECONDS,
            "requests": sum(self._state_read_counts.values()),
            "failures": self._state_read_failures,
            "per_device": {public_device_id(key): {"requests": count}
                           for key, count in self._state_read_counts.items()},
        }

    async def async_request_state(self, candidate_id: str) -> bool:
        """Bounded getAll read on the existing session; never a control write."""
        session = self._session
        if self._stopping or self._state is not ConnectionState.CONNECTED or session is None:
            return False
        route = next((route for route in self._routes
                      if route[1] == candidate_id and route[2]), None)
        if route is None:
            return False
        now = self._monotonic()
        last = self._state_read_times.get(candidate_id)
        if last is not None and now - last < CLOUD_TELEMETRY_REFRESH_AGE_SECONDS:
            return False
        # Reserve before awaiting: callers from different groups coalesce.
        self._state_read_times[candidate_id] = now
        self._request_message_id += 1
        message_id = self._request_message_id
        try:
            await asyncio.wait_for(asyncio.to_thread(
                session.request_all, route[2], route[0], message_id,
                int(self._clock().timestamp()),
            ), timeout=5.0)
        except Exception as error:
            self._state_read_failures += 1
            _LOGGER.debug("Cloud telemetry read failed (%s); keeping existing validity", type(error).__name__)
            return False
        self._state_read_counts[candidate_id] = self._state_read_counts.get(candidate_id, 0) + 1
        return True

    @property
    def diagnostic_messages(self) -> tuple[dict[str, Any], ...]:
        """Return a bounded metadata-only trace of recently received packets."""

        return tuple(
            {
                **item,
                "property_names": list(item["property_names"]),
            }
            for item in self._diagnostic_messages
        )

    @property
    def diagnostic_message_count(self) -> int:
        """Return the total number of packets seen by this transport."""

        return self._diagnostic_message_count

    @property
    def diagnostic_messages_dropped(self) -> int:
        """Return how many old packets fell out of the bounded trace."""

        return max(
            0,
            self._diagnostic_message_count - len(self._diagnostic_messages),
        )

    @property
    def command_diagnostics(self) -> Mapping[str, Any]:
        """Return bounded verification facts without MQTT payloads or identities."""

        return self._verification.diagnostics()

    async def async_execute_authorized(
        self, authorized: AuthorizedNativeCommand, *, property_test: bool = False
    ) -> CloudCommandResult:
        """Execute a gate-issued command; this is not an arbitrary publish API."""

        async with self._command_lock:
            if self._state is not ConnectionState.CONNECTED or self._session is None:
                return CloudCommandResult(
                    CloudCommandStatus.REJECTED, "transport_not_connected"
                )
            if self._command_adapter is None:
                self._command_adapter = ZendureCloudCommandAdapter(
                    self._bootstrap,
                    self._session,
                    self._verification,
                    clock=self._clock,
                )
            result = await asyncio.to_thread(
                self._command_adapter.execute, authorized, property_test=property_test
            )
            device = next((d for d in self._bootstrap.devices
                           if d.candidate.candidate_id == authorized.device_id), None)
            matrix = resolve_zendure_device(device.candidate.identity) if device else None
            legacy_refresh = matrix is not None and matrix.profile_key == "Hyper 2000"
            for command_id in result.verification_ids:
                self._schedule_command_timeout(
                    command_id, timeout=75.0 if legacy_refresh else _COMMAND_READBACK_TIMEOUT_SECONDS
                )
            if legacy_refresh and result.status is CloudCommandStatus.SENT:
                # Unchanged zero limits may produce no delta report. Ask for
                # real state, respecting the existing one-read/minute cap. The
                # bounded legacy window covers that cap; no cached/echo value
                # or looser matching tolerance may substitute for a reply.
                await self.async_request_state(authorized.device_id)
            return result

    @property
    def connection_variant(self) -> str:
        """Return a safe identifier for the currently tested Cloud dialect."""

        return "mqtt31_persistent"

    @property
    def connection_phase(self) -> str:
        """Return the furthest privacy-safe connection phase observed."""

        if self._session is not None:
            return str(
                getattr(self._session, "connection_phase", self._last_connection_phase)
            )
        return self._last_connection_phase

    @property
    def connection_diagnostics(self) -> Mapping[str, Any]:
        """Return only allow-listed, non-identifying connection facts."""

        diagnostics: dict[str, Any] = {}
        if self._session is not None:
            value = getattr(self._session, "connection_diagnostics", None)
            if isinstance(value, Mapping):
                diagnostics.update(value)
        if not diagnostics:
            diagnostics.update(self._last_connection_diagnostics)
        diagnostics.update({
            "disconnect_count": self._disconnect_count,
            "reconnect_count": self._reconnect_count,
            "last_disconnect_category": self._last_disconnect_category,
        })
        return diagnostics

    @property
    def topics(self) -> tuple[str, ...]:
        """Receive every topic authorized for the Zendure Cloud account."""

        # Legacy products do not consistently publish below the ZenSDK-style
        # product/device paths.  The account-scoped credentials and broker ACL
        # remain the security boundary; routing below still accepts state only
        # for devices returned by Zendure discovery.
        return ("#",)

    def _device_topics(self) -> tuple[str, ...]:
        """Return device-scoped topics for transports without account ACLs."""

        topics: set[str] = set()
        for device_id, _candidate_id, product_id in self._routes:
            if product_id:
                topics.add(f"/{product_id}/{device_id}/#")
                topics.add(f"iot/{product_id}/{device_id}/#")
            else:
                topics.add(f"/+/{device_id}/#")
                topics.add(f"iot/+/{device_id}/#")
        return tuple(sorted(topics))

    async def async_start(self, *, timeout: float = 15.0) -> None:
        """Start the subscriber and wait for the initial broker connection."""

        if self._state not in {ConnectionState.DISCONNECTED, ConnectionState.STOPPED}:
            return
        if not self._routes:
            raise CloudMqttError("no_routable_devices")
        self._loop = asyncio.get_running_loop()
        self._stopping = False
        self._connected.clear()
        self._connect_failure = None
        self._state = ConnectionState.CONNECTING
        await self._open_session()
        try:
            await asyncio.wait_for(self._connected.wait(), timeout=timeout)
        except TimeoutError:
            await self.async_stop()
            raise CloudMqttError("connection_timeout") from None
        if self._connect_failure is not None:
            reason = self._connect_failure
            await self.async_stop()
            raise CloudMqttError(reason)

    async def async_stop(self) -> None:
        """Stop reconnects and disconnect the read-only subscriber."""

        self._stopping = True
        timeout_tasks = tuple(self._command_timeout_tasks)
        self._command_timeout_tasks.clear()
        for timeout_task in timeout_tasks:
            timeout_task.cancel()
        if timeout_tasks:
            await asyncio.gather(*timeout_tasks, return_exceptions=True)
        task = self._reconnect_task
        self._reconnect_task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        connect_task, self._connect_task = self._connect_task, None
        if connect_task is not None and connect_task is not asyncio.current_task():
            connect_task.cancel()
            await asyncio.gather(connect_task, return_exceptions=True)
        session, self._session = self._session, None
        if session is not None:
            self._last_connection_phase = str(
                getattr(session, "connection_phase", self._last_connection_phase)
            )
            value = getattr(session, "connection_diagnostics", None)
            if isinstance(value, Mapping):
                self._last_connection_diagnostics = dict(value)
            try:
                await asyncio.to_thread(session.disconnect)
            except Exception:
                _LOGGER.warning("Zendure Cloud MQTT cleanup failed")
        self._connected.clear()
        self._state = ConnectionState.STOPPED

    def _schedule_command_timeout(self, command_id: str, *,
                                  timeout: float = _COMMAND_READBACK_TIMEOUT_SECONDS) -> None:
        task = asyncio.create_task(self._expire_command_readback(command_id, timeout=timeout))
        self._command_timeout_tasks.add(task)
        task.add_done_callback(self._command_timeout_tasks.discard)

    async def _expire_command_readback(self, command_id: str, *,
                                     timeout: float = _COMMAND_READBACK_TIMEOUT_SECONDS) -> None:
        try:
            await asyncio.sleep(timeout)
            command = self._verification.get(command_id)
            active = self._verification.active_for(
                command.device_id, command.target_key
            )
            if (
                active is not None
                and active.command_id == command_id
                and command.readback_at is None
            ):
                if command.command_type in {
                    "deviceAutomation_outputLimit_effect",
                    "deviceAutomation_inputLimit_effect",
                }:
                    self._verification.effect_not_observable_without_readback(
                        command_id,
                        observed_at=self._clock(),
                        reason="ac_power_not_observed_setpoint_unverified",
                    )
                else:
                    self._verification.readback_timeout(command_id)
        except asyncio.CancelledError:
            raise

    async def _open_session(self) -> None:
        self._session_number += 1
        session = self._session_factory(self._bootstrap.mqtt)
        session.set_callbacks(self._on_connect, self._on_disconnect, self._on_message)
        self._session = session
        self._command_adapter = None
        # The production backend starts Paho's non-blocking network loop here.
        # A custom backend may still perform blocking setup, so retain the
        # thread boundary to protect Home Assistant's event loop.
        await asyncio.to_thread(session.connect)

    def _threadsafe(self, callback: Callable[..., None], *args: Any) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(callback, *args)

    def _on_connect(self, successful: bool, reason: str | None) -> None:
        self._threadsafe(self._handle_connect, successful, reason)

    def _handle_connect(self, successful: bool, reason: str | None) -> None:
        if self._stopping:
            return
        if not successful:
            safe = ZendureDiagnosticSanitizer().sanitize(reason or "unknown")
            _LOGGER.warning(
                "Zendure Cloud MQTT authentication/connect failed: %s", safe
            )
            self._schedule_reconnect()
            return
        if self._session is None:
            return
        task = self._connect_task
        if task is not None and not task.done():
            return
        self._connect_task = asyncio.create_task(self._complete_connection())

    async def _complete_connection(self) -> None:
        """Wait for broker SUBACKs before treating Cloud MQTT as ready."""

        session = self._session
        if self._stopping or session is None:
            return
        try:
            requested_topics = self.topics
            try:
                await asyncio.to_thread(session.subscribe, requested_topics)
            except CloudMqttError as error:
                fallback_topics = self._device_topics()
                if requested_topics != ("#",) or not fallback_topics:
                    raise
                _LOGGER.warning(
                    "Zendure Cloud MQTT wildcard subscription was not accepted "
                    "(%s); falling back to device-scoped topics",
                    error.reason,
                )
                await asyncio.to_thread(session.subscribe, fallback_topics)
                requested_topics = fallback_topics
            self._subscribed_topics = requested_topics
            for device_id, candidate_id, product_id in self._routes:
                if product_id is None:
                    continue
                self._request_message_id += 1
                session.request_all(
                    product_id,
                    device_id,
                    self._request_message_id,
                    int(self._clock().timestamp()),
                )
                self._state_read_times[candidate_id] = self._monotonic()
                self._state_read_counts[candidate_id] = self._state_read_counts.get(candidate_id, 0) + 1
        except CloudMqttError as error:
            _LOGGER.warning(
                "Zendure Cloud MQTT state request failed: %s", error.reason
            )
            self._connect_failure = error.reason
            self._connected.set()
            return
        if self._stopping or session is not self._session:
            return
        self._state = ConnectionState.CONNECTED
        self._connected.set()
        if self._disconnect_count > self._reconnect_count:
            self._reconnect_count += 1
        if self._disconnect_reported:
            _LOGGER.info("Zendure Cloud MQTT reconnected")
        self._disconnect_reported = False
        _LOGGER.info(
            "Zendure Cloud MQTT connected; subscribed to %d state topics",
            len(self._subscribed_topics),
        )

    def _on_disconnect(self, reason: str | None) -> None:
        self._threadsafe(self._handle_disconnect, reason)

    def _handle_disconnect(self, reason: str | None) -> None:
        self._connected.clear()
        if self._stopping:
            return
        if self._state is ConnectionState.CONNECTED:
            self._disconnect_count += 1
            self._last_disconnect_category = _disconnect_category(reason)
        safe = ZendureDiagnosticSanitizer().sanitize(reason or "unknown")
        if bool(getattr(self._session, "manages_reconnect", False)):
            # Paho's network loop already owns reconnection for this session.
            # Starting our own replacement session here races that loop, can
            # multiply broker connections, and produces a warning per retry.
            self._state = ConnectionState.RECONNECTING
            if not self._disconnect_reported:
                _LOGGER.warning(
                    "Zendure Cloud MQTT disconnected; waiting for broker "
                    "reconnect: %s",
                    safe,
                )
                self._disconnect_reported = True
            else:
                _LOGGER.debug("Zendure Cloud MQTT still disconnected: %s", safe)
            return
        _LOGGER.warning("Zendure Cloud MQTT disconnected: %s", safe)
        self._schedule_reconnect()

    def _schedule_reconnect(self) -> None:
        if self._reconnect_task is None or self._reconnect_task.done():
            self._state = ConnectionState.RECONNECTING
            self._reconnect_task = asyncio.create_task(self._reconnect())

    async def _reconnect(self) -> None:
        attempt = 0
        while not self._stopping:
            delay = self._reconnect_delays[
                min(attempt, len(self._reconnect_delays) - 1)
            ]
            if self._stopping:
                return
            await asyncio.sleep(delay + random.uniform(0, min(0.25, delay / 4)))
            self._connected.clear()
            self._connect_failure = None
            old, self._session = self._session, None
            if old is not None:
                try:
                    await asyncio.to_thread(old.disconnect)
                except Exception:
                    _LOGGER.warning("Zendure Cloud MQTT reconnect cleanup failed")
            try:
                await self._open_session()
                await asyncio.wait_for(self._connected.wait(), timeout=15.0)
                if self._connect_failure is not None:
                    raise CloudMqttError(self._connect_failure)
                return
            except Exception as error:  # backend errors are sanitized before logging
                safe = ZendureDiagnosticSanitizer().sanitize_exception(error)
                _LOGGER.warning("Zendure Cloud MQTT reconnect failed: %s", safe)
                attempt += 1

    def _on_message(
        self,
        topic: str,
        payload: bytes,
        retained: bool = False,
    ) -> None:
        self._threadsafe(self._handle_message, topic, bytes(payload), retained)

    def _handle_message(
        self,
        topic: str,
        payload: bytes,
        retained: bool = False,
    ) -> None:
        received_at = self._clock()
        parsed, payload_format = _parse_payload(payload)
        # Local Legacy bridges mark their Cloud copy to prevent account-wide
        # consumers from treating it as a second physical observation.
        if isinstance(parsed, Mapping) and parsed.get("isHA") is True:
            return
        candidate_id, pack_id = self._route_message(topic, parsed)
        known_topic = (
            topic.endswith("/properties/report")
            or topic.endswith("/properties/read/reply")
            or topic.endswith("/properties/energy")
            or topic.endswith("/event/error")
            or topic.endswith("/event/device")
            or topic.endswith("/state")
        )
        message = CloudMqttMessage(
            received_at=received_at,
            topic=topic,
            payload=payload,
            parsed_payload=parsed,
            payload_format=payload_format,
            device_candidate_id=candidate_id,
            pack_id=pack_id,
            known_topic=known_topic,
            session_number=self._session_number,
            retained=retained,
        )
        self._messages.append(message)
        state_message = is_zendure_state_message(message)
        property_names = sorted(_property_names(parsed, topic=topic))
        self._diagnostic_message_count += 1
        self._diagnostic_messages.append(
            {
                "received_at": received_at,
                "device_id": (
                    public_device_id(candidate_id)
                    if candidate_id is not None
                    else None
                ),
                "topic_pattern": _diagnostic_topic_pattern(
                    topic,
                    candidate_id=candidate_id,
                    routes=self._routes,
                ),
                "payload_format": payload_format,
                "known_topic": known_topic,
                "state_message": state_message,
                "retained": retained,
                "property_names": property_names[
                    :_MAX_DIAGNOSTIC_PROPERTY_NAMES
                ],
                "property_name_count": len(property_names),
                "property_names_truncated": (
                    len(property_names) > _MAX_DIAGNOSTIC_PROPERTY_NAMES
                ),
            }
        )
        if state_message:
            self._last_message_at = received_at
        if candidate_id is not None and state_message:
            state = self._devices[candidate_id]
            state.last_message_at = received_at
            for name in _property_names(parsed, topic=topic):
                state.property_updated_at[name] = received_at
            online = _online_value(parsed)
            if online is not None:
                state.online = online
            properties = parsed.get("properties") if isinstance(parsed, Mapping) else None
            if isinstance(properties, Mapping) and self._command_adapter is not None:
                self._command_adapter.observe_properties(
                    device_id=candidate_id,
                    properties=properties,
                    observed_at=received_at,
                    retained=retained,
                )

    def _route_message(self, topic: str, parsed: Any) -> tuple[str | None, str | None]:
        segments = {part for part in topic.split("/") if part}
        payload_ids = _identity_values(parsed)
        for device_id, candidate_id, _product_id in self._routes:
            if device_id in segments or device_id in payload_ids:
                return candidate_id, _pack_identity(parsed, device_id)
        return None, _pack_identity(parsed, None)


def is_zendure_state_message(message: CloudMqttMessage) -> bool:
    """Return whether a packet can prove current device state.

    Broad Cloud subscriptions also receive our own reads and writes. Keep
    those packets for diagnostics, but never let command echoes refresh state
    or become sensor values.
    """

    topic = message.topic.rstrip("/")
    if topic.endswith(
        ("/properties/read", "/properties/write", "/function/invoke")
    ):
        return False
    if topic.endswith(("/event/error", "/event/device")):
        return True
    if message.known_topic:
        return True
    payload = message.parsed_payload
    if not isinstance(payload, Mapping):
        return False
    return isinstance(payload.get("properties"), Mapping) or isinstance(
        payload.get("packData"), list
    )


def _parse_payload(payload: bytes) -> tuple[Any, str]:
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError:
        return payload, "binary"
    try:
        return json.loads(text), "json"
    except (json.JSONDecodeError, ValueError):
        return text, "text"


def _property_write_request(
    product_id: str,
    device_id: str,
    writes: tuple[CloudPropertyWrite, ...],
) -> tuple[str, str]:
    """Build one atomic allow-listed Zendure Cloud property-write envelope."""

    if (
        not product_id
        or not device_id
        or not writes
        or any(not write.property_name for write in writes)
    ):
        raise CloudMqttError("invalid_write_address")
    return (
        f"iot/{product_id}/{device_id}/properties/write",
        json.dumps(
            {
                "properties": {
                    write.property_name: write.value for write in writes
                },
                "messageId": writes[0].message_id,
                "deviceId": device_id,
                "timestamp": writes[0].timestamp,
            },
            separators=(",", ":"),
        ),
    )


def _function_invoke_request(
    product_id: str,
    device_id: str,
    invocation: CloudFunctionInvocation,
    message_id: int,
    timestamp: int,
) -> tuple[str, str]:
    """Serialize one known legacy invocation; never expose generic publishing."""

    if not product_id or not device_id or message_id < 1 or timestamp < 1:
        raise CloudMqttError("invalid_invoke_address")
    if invocation.function == "deviceAutomation":
        if (
            not isinstance(invocation.arguments, tuple)
            or len(invocation.arguments) != 1
            or set(invocation.arguments[0])
            != {"autoModelProgram", "autoModelValue", "msgType", "autoModel"}
        ):
            raise CloudMqttError("invalid_legacy_arguments")
        auto_value = invocation.arguments[0]["autoModelValue"]
        if isinstance(auto_value, Mapping):
            allowed_value_keys = {
                "chargingType", "price", "chargingPower", "prices", "outPower", "freq"
            }
            if set(auto_value) - allowed_value_keys:
                raise CloudMqttError("invalid_legacy_arguments")
            if "prices" in auto_value and (
                not isinstance(auto_value["prices"], list)
                or len(auto_value["prices"]) != 24
                or any(not isinstance(item, int) for item in auto_value["prices"])
            ):
                raise CloudMqttError("invalid_legacy_arguments")
        elif not isinstance(auto_value, int) or isinstance(auto_value, bool):
            raise CloudMqttError("invalid_legacy_arguments")
    else:
        raise CloudMqttError("unsupported_function")

    payload: dict[str, Any] = {
        "function": invocation.function,
        "arguments": invocation.arguments,
        "messageId": message_id,
        "deviceId": device_id,
        "timestamp": timestamp,
    }
    if invocation.include_device_key:
        payload["deviceKey"] = device_id
    return (
        f"iot/{product_id}/{device_id}/function/invoke",
        json.dumps(payload, separators=(",", ":")),
    )


def _identity_values(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, Mapping):
        for key, item in value.items():
            if str(key).casefold() in {"devicekey", "deviceid", "sn", "snnumber"} and isinstance(item, (str, int)):
                found.add(str(item))
            found.update(_identity_values(item))
    elif isinstance(value, list):
        for item in value:
            found.update(_identity_values(item))
    return found


def _pack_identity(value: Any, main_device_id: str | None) -> str | None:
    if not isinstance(value, Mapping):
        return None
    for key in ("packId", "packKey", "packSn", "packSN"):
        item = value.get(key)
        if isinstance(item, (str, int)) and str(item) != main_device_id:
            return str(item)
    return None


def _property_names(value: Any, *, topic: str = "") -> set[str]:
    if not isinstance(value, Mapping):
        return set()
    properties = value.get("properties")
    if isinstance(properties, Mapping):
        return {str(name) for name in properties}
    if topic.rstrip("/").endswith("/state"):
        return {
            str(name)
            for name in value
            if name not in CLOUD_STATE_METADATA_KEYS
        }
    return set()


def _diagnostic_topic_pattern(
    topic: str,
    *,
    candidate_id: str | None,
    routes: list[tuple[str, str, str | None]],
) -> str:
    """Describe a received topic without exporting account or device IDs."""

    segments = [part for part in topic.split("/") if part]
    if candidate_id is not None:
        for device_id, route_candidate_id, _product_id in routes:
            if route_candidate_id != candidate_id:
                continue
            try:
                device_index = segments.index(device_id)
            except ValueError:
                continue
            if segments and segments[0] == "iot":
                prefix = "iot"
            elif topic.startswith("/"):
                prefix = "slash"
            else:
                prefix = "root"
            suffix = "/".join(segments[device_index + 1 :]) or "<topic>"
            return f"{prefix}/<product>/<device>/{suffix}"

    category = next(
        (
            suffix.lstrip("/")
            for suffix in (
                "/properties/read/reply",
                "/properties/report",
                "/properties/write/reply",
                "/properties/energy",
                "/function/invoke/reply",
                "/event/error",
                "/event/device",
                "/state",
            )
            if topic.rstrip("/").endswith(suffix)
        ),
        "other",
    )
    return f"unrouted/{category}"


def _online_value(value: Any) -> bool | None:
    if not isinstance(value, Mapping):
        return None
    raw = value.get("online")
    if isinstance(raw, bool):
        return raw
    if raw in (0, 1):
        return bool(raw)
    return None


class PahoReadOnlyMqttSession:
    """Paho session exposing only typed state and property operations."""

    # ``loop_start`` reconnects an asynchronous Paho client itself.  The
    # transport must not create a competing replacement session on disconnect.
    manages_reconnect = True

    def __init__(self, credentials: CloudMqttCredentials) -> None:
        try:
            import paho.mqtt.client as mqtt
        except ImportError as error:
            raise CloudMqttError("mqtt_dependency_missing") from error

        self._host, self._port, self._tls = _parse_broker_url(credentials.url)
        self._connection_phase = "created"
        self._endpoint_scope = "unknown"
        self._socket_family = "unknown"
        self._connect_packet_sent = False
        self._last_disconnect_packet_from_server: bool | None = None
        self._last_disconnect_reason_code: int | None = None
        self._client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=self._client_id(credentials),
            clean_session=False,
            protocol=mqtt.MQTTv31,
        )
        self._client.username_pw_set(credentials.username, credentials.password)
        self._client.reconnect_delay_set(min_delay=5, max_delay=60)
        if self._tls:
            self._client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
        self._on_connect: ConnectCallback | None = None
        self._on_disconnect: DisconnectCallback | None = None
        self._on_message: MessageCallback | None = None
        self._subscription_condition = threading.Condition()
        self._subscription_results: dict[int, bool] = {}
        self._subscription_ack_count = 0
        self._subscription_rejected_count = 0
        self._subscription_status = "not_requested"

    @staticmethod
    def _client_id(credentials: CloudMqttCredentials) -> str:
        """Use a private identity for non-Zendure MQTT sessions."""

        return _bsfai_client_id(credentials.client_id)

    @property
    def connection_phase(self) -> str:
        return self._connection_phase

    @property
    def connection_diagnostics(self) -> Mapping[str, str | bool | int | None]:
        return {
            "credential_source": "cloud_mqtt_block",
            "transport_security": "tls" if self._tls else "plain",
            "endpoint_scope": self._endpoint_scope,
            "socket_family": self._socket_family,
            "connect_packet_sent": self._connect_packet_sent,
            "last_disconnect_packet_from_server": (
                self._last_disconnect_packet_from_server
            ),
            "last_disconnect_reason_code": self._last_disconnect_reason_code,
            "subscription_status": getattr(
                self, "_subscription_status", "not_requested"
            ),
            "subscription_ack_count": getattr(self, "_subscription_ack_count", 0),
            "subscription_rejected_count": getattr(
                self, "_subscription_rejected_count", 0
            ),
        }

    def set_callbacks(
        self,
        on_connect: ConnectCallback,
        on_disconnect: DisconnectCallback,
        on_message: MessageCallback,
    ) -> None:
        self._on_connect = on_connect
        self._on_disconnect = on_disconnect
        self._on_message = on_message
        self._client.on_connect = self._paho_connect
        self._client.on_disconnect = self._paho_disconnect
        self._client.on_subscribe = self._paho_subscribe
        self._client.on_message = self._paho_message
        self._client.on_socket_open = self._paho_socket_open
        self._client.on_socket_register_write = self._paho_register_write
        self._client.on_socket_unregister_write = self._paho_unregister_write

    def connect(self) -> None:
        self._connection_phase = "dns_or_tcp_connect"
        self._client.connect_async(self._host, self._port, keepalive=60)
        self._client.loop_start()

    def subscribe(self, topics: tuple[str, ...]) -> None:
        if not topics:
            raise CloudMqttError("subscribe_failed")
        with self._subscription_condition:
            self._subscription_results.clear()
            self._subscription_status = "awaiting_ack"
        self._connection_phase = "mqtt_subscribe_pending"
        message_ids: list[int] = []
        for topic in topics:
            result, _mid = self._client.subscribe(topic, qos=0)
            if result != 0:
                self._subscription_status = "request_failed"
                raise CloudMqttError("subscribe_failed")
            message_ids.append(_mid)
        deadline = time.monotonic() + _SUBSCRIPTION_ACK_TIMEOUT_SECONDS
        with self._subscription_condition:
            acknowledged = self._subscription_condition.wait_for(
                lambda: all(mid in self._subscription_results for mid in message_ids),
                timeout=max(0.0, deadline - time.monotonic()),
            )
            if not acknowledged:
                self._subscription_status = "ack_timeout"
                self._connection_phase = "mqtt_suback_timeout"
                raise CloudMqttError("subscribe_timeout")
            accepted = all(self._subscription_results[mid] for mid in message_ids)
            if not accepted:
                self._subscription_status = "rejected"
                self._connection_phase = "mqtt_suback_rejected"
                raise CloudMqttError("subscribe_rejected")
            self._subscription_status = "accepted"
            self._connection_phase = "mqtt_suback_accepted"

    def _paho_subscribe(
        self,
        _client: Any,
        _userdata: Any,
        message_id: int,
        reason_codes: Any,
        _properties: Any,
    ) -> None:
        if not isinstance(reason_codes, (list, tuple)):
            reason_codes = (reason_codes,)
        accepted = bool(reason_codes) and all(
            _subscription_reason_success(code) for code in reason_codes
        )
        with self._subscription_condition:
            self._subscription_results[message_id] = accepted
            self._subscription_ack_count += 1
            if not accepted:
                self._subscription_rejected_count += 1
            self._subscription_condition.notify_all()

    def request_all(
        self,
        product_id: str,
        device_id: str,
        message_id: int,
        timestamp: int,
    ) -> None:
        topic, payload = _get_all_request(
            product_id, device_id, message_id, timestamp
        )
        result = self._client.publish(topic, payload, qos=1, retain=False)
        result_code = getattr(result, "rc", None)
        if result_code is None:
            try:
                result_code = result[0]
            except (IndexError, TypeError):
                result_code = None
        if result_code != 0:
            raise CloudMqttError("state_request_failed")

    def write_properties(
        self,
        product_id: str,
        device_id: str,
        writes: tuple[CloudPropertyWrite, ...],
    ) -> bool:
        topic, payload = _property_write_request(product_id, device_id, writes)
        result = self._client.publish(topic, payload, qos=0, retain=False)
        result_code = getattr(result, "rc", None)
        if result_code is None:
            try:
                result_code = result[0]
            except (IndexError, TypeError):
                return False
        return result_code == 0

    def invoke_function(
        self,
        product_id: str,
        device_id: str,
        invocation: CloudFunctionInvocation,
        message_id: int,
        timestamp: int,
    ) -> bool:
        topic, payload = _function_invoke_request(
            product_id, device_id, invocation, message_id, timestamp
        )
        result = self._client.publish(topic, payload, qos=0, retain=False)
        result_code = getattr(result, "rc", None)
        if result_code is None:
            try:
                result_code = result[0]
            except (IndexError, TypeError):
                return False
        return result_code == 0

    def disconnect(self) -> None:
        try:
            self._client.disconnect()
        finally:
            self._client.loop_stop()

    def _paho_connect(
        self,
        _client: Any,
        _userdata: Any,
        _flags: Any,
        reason_code: Any,
        _properties: Any,
    ) -> None:
        successful = _reason_code_success(reason_code)
        self._connection_phase = (
            "mqtt_connack_accepted" if successful else "mqtt_connack_rejected"
        )
        if self._on_connect is not None:
            self._on_connect(successful, None if successful else str(reason_code))

    def _paho_socket_open(self, _client: Any, _userdata: Any, mqtt_socket: Any) -> None:
        self._socket_family = _safe_socket_family(mqtt_socket)
        self._endpoint_scope = _safe_peer_scope(mqtt_socket)
        self._connection_phase = "tcp_connected_waiting_for_mqtt_connack"

    def _paho_register_write(self, _client: Any, _userdata: Any, _socket: Any) -> None:
        if self._connection_phase.startswith("tcp_connected"):
            self._connection_phase = "mqtt_connect_queued"

    def _paho_unregister_write(self, _client: Any, _userdata: Any, _socket: Any) -> None:
        if self._connection_phase in {
            "tcp_connected_waiting_for_mqtt_connack",
            "mqtt_connect_queued",
        }:
            self._connect_packet_sent = True
            self._connection_phase = "mqtt_connect_sent_waiting_for_connack"

    def _paho_disconnect(
        self,
        _client: Any,
        _userdata: Any,
        _flags: Any,
        reason_code: Any,
        _properties: Any,
    ) -> None:
        self._last_disconnect_packet_from_server = (
            _disconnect_packet_from_server(_flags)
        )
        self._last_disconnect_reason_code = _reason_code_number(reason_code)
        if self._on_disconnect is not None:
            reason = (
                None
                if _reason_code_success(reason_code)
                else (
                    f"{reason_code}; reason_code="
                    f"{self._last_disconnect_reason_code}; "
                    "disconnect_packet_from_server="
                    f"{self._last_disconnect_packet_from_server}"
                )
            )
            self._on_disconnect(
                reason
            )

    def _paho_message(self, _client: Any, _userdata: Any, message: Any) -> None:
        if self._on_message is not None:
            self._on_message(
                str(message.topic),
                bytes(message.payload),
                bool(getattr(message, "retain", False)),
            )


def _safe_socket_family(mqtt_socket: Any) -> str:
    """Classify a socket family without exporting an address."""

    family = getattr(mqtt_socket, "family", None)
    if family == socket.AF_INET:
        return "ipv4"
    if family == socket.AF_INET6:
        return "ipv6"
    return "other"


def _reason_code_success(reason_code: Any) -> bool:
    """Handle Paho 2.x ReasonCode objects and legacy integer codes."""

    is_failure = getattr(reason_code, "is_failure", None)
    if isinstance(is_failure, bool):
        return not is_failure
    value = getattr(reason_code, "value", reason_code)
    try:
        return int(value) == 0
    except (TypeError, ValueError):
        return str(reason_code).strip().casefold() == "success"


def _subscription_reason_success(reason_code: Any) -> bool:
    """Accept only MQTT SUBACK grants (QoS 0-2), not merely CONNACK success."""

    is_failure = getattr(reason_code, "is_failure", None)
    if isinstance(is_failure, bool):
        return not is_failure
    value = getattr(reason_code, "value", reason_code)
    try:
        return int(value) in {0, 1, 2}
    except (TypeError, ValueError, OverflowError):
        text = str(reason_code).strip().casefold()
        return text in {"granted qos 0", "granted qos 1", "granted qos 2"}


def _disconnect_packet_from_server(flags: Any) -> bool | None:
    """Return Paho's broker-packet flag only when it is an actual boolean."""

    value = getattr(flags, "is_disconnect_packet_from_server", None)
    return value if isinstance(value, bool) else None


def _reason_code_number(reason_code: Any) -> int | None:
    """Extract Paho's numeric reason code without retaining arbitrary text."""

    value = getattr(reason_code, "value", reason_code)
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _bsfai_client_id(cloud_client_id: str) -> str:
    """Return a stable MQTT 3.1 ID distinct from Zendure-HA's identity.

    MQTT 3.1 brokers may restrict client IDs to 23 characters.  Hashing the
    account-provided ID keeps the BSFAI identity stable without exposing the
    original identifier in the broker session name.
    """

    digest = hashlib.sha256(cloud_client_id.encode("utf-8")).hexdigest()[:16]
    return f"bsfai-{digest}"


class PahoZendureCloudMqttSession(PahoReadOnlyMqttSession):
    """Cloud session using the client identity assigned by Zendure.

    Zendure accepts authentication with another client ID but does not route
    device traffic to that session. Its assigned ID is therefore part of the
    Cloud MQTT credentials, just like username and password.
    """

    @staticmethod
    def _client_id(credentials: CloudMqttCredentials) -> str:
        return credentials.client_id


def _get_all_request(
    product_id: str,
    device_id: str,
    message_id: int,
    timestamp: int,
) -> tuple[str, str]:
    """Build the sole allow-listed outbound state request."""

    return (
        f"iot/{product_id}/{device_id}/properties/read",
        json.dumps(
            {
                "properties": ["getAll"],
                "messageId": message_id,
                "deviceId": device_id,
                "timestamp": timestamp,
            },
            separators=(",", ":"),
        ),
    )


def _safe_peer_scope(mqtt_socket: Any) -> str:
    """Classify the connected peer without retaining its address."""

    try:
        peer = mqtt_socket.getpeername()
        raw_address = peer[0] if isinstance(peer, tuple) and peer else peer
        address = ipaddress.ip_address(str(raw_address).split("%", 1)[0])
    except (OSError, TypeError, ValueError):
        return "unknown"
    if address.is_loopback:
        return "loopback"
    if address.is_private or address.is_link_local:
        return "private"
    if address.is_global:
        return "public"
    return "other"


def _disconnect_category(reason: str | None) -> str:
    """Classify disconnects without retaining/exporting broker text."""

    normalized = str(reason or "").casefold()
    if any(token in normalized for token in ("auth", "refused", "denied")):
        return "broker_rejected"
    if any(
        token in normalized
        for token in ("network", "socket", "timeout", "reset", "eof", "connection")
    ):
        return "network_or_transport_error"
    if normalized in {"0", "success", "normal", "normal disconnection"}:
        return "normal_disconnect"
    return "unclassified"


def _parse_broker_url(value: str) -> tuple[str, int, bool]:
    """Parse Zendure's schema-free port-1883 broker as plain MQTT.

    TLS is enabled only when Zendure explicitly returns an MQTT TLS scheme.
    This mirrors the official Zendure-HA Cloud connection behavior while
    retaining support for an explicit secure endpoint.
    """

    parsed = urlsplit(value if "://" in value else f"mqtt://{value}")
    if not parsed.hostname or parsed.scheme not in {"mqtt", "mqtts", "ssl", "tcp"}:
        raise CloudMqttError("invalid_broker_url")
    tls = parsed.scheme in {"mqtts", "ssl"}
    try:
        port = parsed.port or (8883 if tls else 1883)
    except ValueError:
        raise CloudMqttError("invalid_broker_url") from None
    return parsed.hostname, port, tls
