"""Headless live G-load integration tests; no VR headset or network required."""
from __future__ import annotations

import json
import time
import unittest
from plugins.vr_hud.gloc.engine import GlocEngine
from plugins.vr_hud.gloc.live import LiveController, LiveFeed, LiveSample, parse_live_packet


def packet(seq=1, t=0.0, g=1.0, aircraft="Su-25T"):
    return {"protocol": "scaf.telemetry", "version": 1, "type": "aircraft.state",
            "sequence": seq, "timestamp": t, "aircraft": {"type": aircraft},
            "data": {"speed_mps": 100, "altitude_m": 2000,
                     "fuel_internal_kg": 400, "fuel_external_kg": 0,
                     "acceleration_g": {"x": 0, "y": g, "z": 0},
                     "position": {"lat_deg": None, "lon_deg": None, "alt_m": None}}}


class LiveGlocTests(unittest.TestCase):
    def test_valid_packet(self):
        item = parse_live_packet(json.dumps(packet(4, 1.5, 6.0)), received_monotonic=20.0)
        self.assertEqual((item.sequence, item.time_s, item.normal_g, item.aircraft_type), (4, 1.5, 6, "Su-25T"))
        self.assertEqual(item.received_monotonic, 20)

    def test_missing_g_cannot_be_fabricated(self):
        result = parse_live_packet(json.dumps(packet(g=None)))
        self.assertIsNone(result.normal_g)

    def test_invalid_packet_rejected(self):
        for raw in ('{}', '{"timestamp":NaN}', 'not json', json.dumps({**packet(), "version": 2})):
            with self.subTest(raw=raw), self.assertRaises((ValueError, TypeError)):
                parse_live_packet(raw)

    def test_only_local_ws_allowed(self):
        for uri in ("ws://example.com:50501", "wss://remote:50501", "ws://192.168.1.1:50501"):
            with self.subTest(uri=uri), self.assertRaises(ValueError):
                LiveFeed(uri)

    def test_queue_is_bounded(self):
        feed = LiveFeed()
        for i in range(500):
            feed.enqueue(LiveSample(i, 2, i+1, "Su-25T", float(i)))
        samples = feed.drain()
        self.assertEqual(len(samples), 256)
        self.assertEqual(samples[-1].sequence, 500)

    def test_high_g_rises_and_low_g_recovers(self):
        controller = LiveController(GlocEngine())
        rows = [LiveSample(i * .2, 8, i+1, "Su-25T", i * .2) for i in range(21)]
        controller.accept(rows)
        peak = controller.view(4.0, True)[1]
        self.assertGreater(peak, .1)
        controller.accept([LiveSample(4.2 + i * .2, 1.0, 22+i, "Su-25T", 4.2 + i*.2) for i in range(10)])
        self.assertLess(controller.view(6.0, True)[1], peak)

    def test_disconnect_clears_effect(self):
        c = LiveController(GlocEngine())
        c.accept([LiveSample(0, 8, 1, "Su-25T", 20), LiveSample(1, 8, 2, "Su-25T", 21)])
        self.assertGreater(c.view(21, True)[1], 0)
        self.assertEqual(c.view(21.1, False), (None, 0.0, "DISCONNECTED"))
        self.assertEqual(c.engine.exposure, 0)

    def test_stale_data_clears_effect(self):
        c = LiveController(GlocEngine())
        c.accept([LiveSample(0, 8, 1, "Su-25T", 20), LiveSample(1, 8, 2, "Su-25T", 21)])
        self.assertEqual(c.view(23, True), (None, 0.0, "WAITING FOR DATA"))

    def test_sequence_restart_resets_effect(self):
        c = LiveController(GlocEngine())
        c.accept([LiveSample(0, 8, 1, "Su-25T", 20), LiveSample(1, 8, 2, "Su-25T", 21)])
        frame = c.accept([LiveSample(0, 8, 1, "Su-25T", 22)])
        self.assertEqual(frame.intensity, 0)

    def test_aircraft_change_resets_effect(self):
        c = LiveController(GlocEngine())
        c.accept([LiveSample(0, 8, 1, "Su-25T", 20), LiveSample(1, 8, 2, "Su-25T", 21)])
        frame = c.accept([LiveSample(1.2, 8, 3, "M-2000C", 22)])
        self.assertEqual(frame.intensity, 0)

    def test_invalid_time_rejected(self):
        with self.assertRaises(ValueError):
            parse_live_packet(json.dumps(packet()), received_monotonic=float('nan'))


if __name__ == "__main__":
    unittest.main()
