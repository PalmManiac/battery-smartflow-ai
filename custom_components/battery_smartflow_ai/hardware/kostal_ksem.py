"""Read KOSTAL KSEM G1/G2 active power over Modbus TCP."""

from __future__ import annotations

import asyncio
import secrets
import ssl
import struct
from dataclasses import dataclass
from urllib.parse import urlsplit


class KsemError(Exception):
    """A KSEM reading could not be obtained or decoded."""


@dataclass(frozen=True)
class KsemReading:
    """Signed active power in watts, positive for import."""

    total_power_w: float
    phase_a_power_w: float
    phase_b_power_w: float
    phase_c_power_w: float


def validate_ksem_host(host: str) -> str:
    """Accept a local IPv4 address or DNS name without URL components."""
    value = str(host or "").strip()
    if not value or any(char in value for char in "/@?#\\:") or any(c.isspace() for c in value):
        raise ValueError("invalid_ksem_host")
    parsed = urlsplit(f"http://{value}")
    if not parsed.hostname or parsed.path or parsed.port is not None:
        raise ValueError("invalid_ksem_host")
    return parsed.hostname


def validate_ksem_unit(unit: int) -> int:
    """Validate the Modbus TCP unit identifier."""
    if isinstance(unit, bool) or not isinstance(unit, int) or not 1 <= unit <= 247:
        raise ValueError("invalid_ksem_unit")
    return unit


def decode_ksem_power(registers: list[int] | tuple[int, ...]) -> float:
    """Decode one import/export pair, each a big-word-first uint32 in 0.1 W."""
    if len(registers) != 4 or any(
        isinstance(word, bool) or not isinstance(word, int) or not 0 <= word <= 0xFFFF
        for word in registers
    ):
        raise KsemError("invalid_registers")
    imported = (registers[0] << 16) | registers[1]
    exported = (registers[2] << 16) | registers[3]
    return (imported - exported) * 0.1


async def async_read_ksem(
    *, host: str, tls: bool = False, unit: int = 1, timeout_seconds: float = 3.0,
) -> KsemReading:
    """Read only the four documented active-power pairs using function 03.

    TLS uses the system trust store and verifies the server name. There is no
    plaintext retry if a TLS connection fails.
    """
    host = validate_ksem_host(host)
    unit = validate_ksem_unit(unit)

    async def exchange() -> KsemReading:
        context = ssl.create_default_context() if tls else None
        reader, writer = await asyncio.open_connection(
            host, 802 if tls else 502, ssl=context, server_hostname=host if tls else None,
        )
        try:
            values = []
            for address in (0, 40, 80, 120):
                transaction = secrets.randbelow(0x10000)
                pdu = struct.pack(">BHH", 3, address, 4)
                writer.write(struct.pack(">HHHB", transaction, 0, len(pdu) + 1, unit) + pdu)
                await writer.drain()
                header = await reader.readexactly(7)
                tid, protocol, length, response_unit = struct.unpack(">HHHB", header)
                if tid != transaction or protocol != 0 or response_unit != unit or not 2 <= length <= 254:
                    raise KsemError("invalid_modbus_header")
                response = await reader.readexactly(length - 1)
                if response[0] == 0x83:
                    raise KsemError(f"modbus_exception_{response[1] if len(response) > 1 else 0}")
                if len(response) != 10 or response[0] != 3 or response[1] != 8:
                    raise KsemError("invalid_modbus_response")
                values.append(decode_ksem_power(struct.unpack(">4H", response[2:])))
            return KsemReading(*values)
        finally:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), 0.2)
            except (TimeoutError, OSError):
                pass

    try:
        return await asyncio.wait_for(exchange(), timeout_seconds)
    except ssl.SSLError as err:
        raise KsemError("tls_verification_failed") from err
    except TimeoutError as err:
        raise KsemError("modbus_timeout") from err
    except (OSError, asyncio.IncompleteReadError) as err:
        raise KsemError("modbus_connection_failed") from err
