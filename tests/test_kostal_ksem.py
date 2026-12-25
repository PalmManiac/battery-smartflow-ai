"""KSEM read-only Modbus decoding, transport and scope configuration."""

import asyncio
import ssl
import struct
import unittest
from unittest.mock import patch

from custom_components.battery_smartflow_ai.energy_scopes import (
    normalize_energy_scope_config,
)
from custom_components.battery_smartflow_ai.hardware.kostal_ksem import (
    KsemError,
    async_read_ksem,
    decode_ksem_power,
    validate_ksem_host,
    validate_ksem_unit,
)

MODULE = "custom_components.battery_smartflow_ai.hardware.kostal_ksem"


class _ModbusPeer:
    def __init__(self, *, failure=None):
        self.failure = failure
        self.requests = []
        self.response = bytearray()
        self.closed = False

    def write(self, request):
        tid, protocol, _length, unit, function, address, count = struct.unpack(">HHHBBHH", request)
        self.requests.append((unit, function, address, count))
        values = {0: (0, 1000, 0, 0), 40: (0, 2000, 0, 0),
                  80: (0, 0, 0, 500), 120: (1, 0, 0, 0)}
        pdu = bytes((3, 8)) + struct.pack(">4H", *values[address])
        if self.failure == "exception":
            pdu = bytes((0x83, 2))
        if self.failure == "transaction":
            tid = (tid + 1) & 0xFFFF
        self.response.extend(struct.pack(">HHHB", tid, protocol, len(pdu) + 1, unit) + pdu)

    async def drain(self):
        pass

    async def readexactly(self, count):
        if len(self.response) < count:
            raise asyncio.IncompleteReadError(bytes(self.response), count)
        result = bytes(self.response[:count])
        del self.response[:count]
        return result

    def close(self):
        self.closed = True

    async def wait_closed(self):
        pass


class KsemTests(unittest.IsolatedAsyncioTestCase):
    def test_decoding_and_validation(self):
        self.assertAlmostEqual(decode_ksem_power([1, 0, 0, 100]), 6543.6)
        self.assertAlmostEqual(decode_ksem_power([0, 0, 0, 123]), -12.3)
        for value in ([0], [0, -1, 0, 0], [0, True, 0, 0], [0, 65536, 0, 0]):
            with self.assertRaises(KsemError):
                decode_ksem_power(value)
        self.assertEqual(validate_ksem_host("KSEM.local"), "ksem.local")
        for host in ("", "http://192.168.1.1", "192.168.1.1:502", "user@host", "a/b"):
            with self.assertRaises(ValueError):
                validate_ksem_host(host)
        for unit in (0, 248, True, "1"):
            with self.assertRaises(ValueError):
                validate_ksem_unit(unit)

    async def test_reads_all_phases_without_writes(self):
        peer = _ModbusPeer()
        async def connect(host, port, **kwargs):
            self.assertEqual((host, port), ("192.168.1.5", 502))
            self.assertIsNone(kwargs["ssl"])
            return peer, peer
        with patch(f"{MODULE}.asyncio.open_connection", side_effect=connect):
            result = await async_read_ksem(host="192.168.1.5", unit=7)
        self.assertEqual(peer.requests, [(7, 3, a, 4) for a in (0, 40, 80, 120)])
        self.assertEqual((result.total_power_w, result.phase_a_power_w, result.phase_b_power_w), (100, 200, -50))
        self.assertAlmostEqual(result.phase_c_power_w, 6553.6)
        self.assertTrue(peer.closed)

    async def test_invalid_responses_close_connection(self):
        for failure, reason in (("exception", "modbus_exception_2"), ("transaction", "invalid_modbus_header")):
            peer = _ModbusPeer(failure=failure)
            async def connect(*args, peer=peer, **kwargs):
                return peer, peer
            with (
                patch(f"{MODULE}.asyncio.open_connection", side_effect=connect),
                self.assertRaisesRegex(KsemError, reason),
            ):
                await async_read_ksem(host="ksem.local")
            self.assertTrue(peer.closed)

    async def test_tls_failure_never_retries_plaintext(self):
        calls = []
        async def connect(host, port, **kwargs):
            calls.append((host, port, kwargs))
            raise ssl.SSLCertVerificationError("untrusted")
        with (
            patch(f"{MODULE}.asyncio.open_connection", side_effect=connect),
            self.assertRaisesRegex(KsemError, "tls_verification_failed"),
        ):
            await async_read_ksem(host="ksem.local", tls=True)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ("ksem.local", 802))
        self.assertTrue(calls[0][2]["ssl"].check_hostname)

    def test_scope_keeps_direct_source_and_rejects_mixed_sources(self):
        scope = {"name": "House", "grid_mode": "signed", "grid_ksem": {"host": "ksem.local", "tls": True, "unit": 2}}
        config = {"version": 1, "scopes": {"s": scope}}
        self.assertEqual(normalize_energy_scope_config(config)["scopes"]["s"]["grid_ksem"], scope["grid_ksem"])
        scope["grid_power_entities"] = ["sensor.grid"]
        with self.assertRaises(ValueError):
            normalize_energy_scope_config(config)
