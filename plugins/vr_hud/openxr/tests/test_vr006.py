"""VR-006 unit/protocol and high-rate UDP integration checks; no DCS/Windows required."""
import asyncio
import math
import socket
import struct
import unittest

from core.models.aircraft_state import AircraftState
from plugins.vr_hud.openxr.bridge import (
    Attitude, AttitudeUDP, Bridge, FORMAT_V3, KNOTS_PER_MPS,
    MAGIC_V3, MISSING, SIZE_V3, encode_v3, parse_attitude,
)


def state():
    p = {
        "protocol": "scaf.telemetry", "version": 1, "type": "aircraft.state",
        "sequence": 3, "timestamp": 12.0, "aircraft": {"type": "M-2000C"},
        "data": {"speed_mps": 100.0, "altitude_m": 1500.0,
                 "fuel_internal_kg": 800.0, "fuel_external_kg": 300.0,
                 "acceleration_g": {"x": 0, "y": 2.5, "z": 0},
                 "position": {"lat_deg": None, "lon_deg": None, "alt_m": None},
                 "attitude": {"pitch_rad": 0.1, "bank_rad": 0.2}},
    }
    return AircraftState.from_packet(p)


class ProtocolTests(unittest.TestCase):
    def test_wire_layout_and_units(self):
        self.assertEqual(SIZE_V3, 36)
        pitch = math.radians(10)
        bank = math.radians(-20)
        data = encode_v3(state(), Attitude(pitch, bank, 0.83, 12.0), 7)
        self.assertEqual(struct.unpack(FORMAT_V3, data),
                         (MAGIC_V3, 7, round(100 * KNOTS_PER_MPS), 1500, 1100, 250, 1000, -2000, 830))

    def test_missing_values(self):
        data = encode_v3(None, None, 15)
        self.assertEqual(struct.unpack(FORMAT_V3, data),
                         (MAGIC_V3, 15, *([MISSING] * 7)))

    def test_attitude_parsing(self):
        att = parse_attitude(b"SA2,2.4,0.12,-0.5,0.85")
        self.assertAlmostEqual(att.pitch_rad, 0.12)
        self.assertAlmostEqual(att.bank_rad, -0.5)
        self.assertAlmostEqual(att.mach, 0.85)
        self.assertEqual(parse_attitude(b"SA2,2.4,0.12,-0.5,null").mach, None)
        for raw in (b"SA2,2.4,nan,0,1", b"SA2,2.4,0,999,1", b"SA2,2.4,0,0,-1",
                    b"FOO,2.4,0,0,1", b"SA2,2.4,0,0,inf", b"SA2,1,1,1,1,EXTRA", b"x" * 170):
            with self.subTest(raw=raw):
                self.assertIsNone(parse_attitude(raw))

    def test_high_rate_udp_bridge(self):
        async def run():
            loop = asyncio.get_running_loop()
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
                receiver.bind(("127.0.0.1", 0))
                receiver.setblocking(False)
                bridge = Bridge(receiver.getsockname())
                transport, _ = await loop.create_datagram_endpoint(
                    lambda: AttitudeUDP(bridge), local_addr=("127.0.0.1", 0))
                try:
                    bridge.state = state()
                    bridge.state_at = __import__("time").monotonic()
                    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    try:
                        sender.sendto(b"SA2,12.00,0.10,-0.30,0.79", transport.get_extra_info("sockname"))
                        message, _ = await asyncio.wait_for(loop.sock_recvfrom(receiver, 512), 1.0)
                        self.assertEqual(len(message), SIZE_V3)
                        fields = struct.unpack(FORMAT_V3, message)
                        self.assertEqual(fields[0], MAGIC_V3)
                        self.assertEqual(fields[-1], 790)
                        self.assertEqual(fields[3], 1500)
                    finally:
                        sender.close()
                finally:
                    transport.close()
                    bridge.close()
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
