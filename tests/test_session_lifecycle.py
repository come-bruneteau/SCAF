"""CORE-004 tests; all run on macOS, with no DCS/Windows/VR headset needed."""
import json
import tempfile
import unittest
from pathlib import Path

from core.models.aircraft_state import AircraftState
from core.networking.session_manager import SessionManager, parse_session_event


def packet(seq=1, time_s=1., name="M-2000C"):
    return {
        "protocol": "scaf.telemetry", "version": 1, "type": "aircraft.state",
        "sequence": seq, "timestamp": time_s, "aircraft": {"type": name},
        "data": {"speed_mps": 100, "altitude_m": 2000,
                 "fuel_internal_kg": 1400, "fuel_external_kg": None,
                 "acceleration_g": {"x": 0, "y": 1, "z": 0},
                 "position": {"lat_deg": None, "lon_deg": None, "alt_m": None},
                 "attitude": {"pitch_rad": 0, "bank_rad": 0}}
    }


class LifecycleTests(unittest.TestCase):
    def test_control_validation(self):
        self.assertEqual(parse_session_event({"protocol": "scaf.session", "version": 1,
                                              "type": "session.end"}), "end")
        self.assertIsNone(parse_session_event({"protocol": "scaf.session", "version": 2,
                                               "type": "session.end"}))
        self.assertIsNone(parse_session_event({"protocol": "scaf.session", "version": 1,
                                               "type": "session.end", "foo": "bar"}))

    def test_end_generates_pdf_once(self):
        with tempfile.TemporaryDirectory() as td:
            calls = []
            def fake_report(path):
                calls.append(path)
                report = path / "report" / "flight_report.pdf"
                report.parent.mkdir()
                report.write_bytes(b"mock PDF")
                return report
            m = SessionManager(Path(td), reporter=fake_report)
            p = packet()
            self.assertTrue(m.telemetry(p, AircraftState.from_packet(p)))
            directory = m.current.directory
            m.event("end")
            m.event("end")
            m.close()
            self.assertEqual(calls, [directory])
            self.assertTrue((directory / "report" / "flight_report.pdf").is_file())
            self.assertTrue(json.loads((directory / "metadata.json").read_text())["completed"])

    def test_two_missions_same_aircraft_create_two_reports(self):
        with tempfile.TemporaryDirectory() as td:
            calls = []
            def report(path):
                calls.append(path)
                return path / "report.pdf"
            m = SessionManager(Path(td), reporter=report)
            for i in range(2):
                m.event("start")
                p = packet(seq=1, time_s=1)
                m.telemetry(p, AircraftState.from_packet(p))
                m.event("end")
            m.close()
            self.assertEqual(len(calls), 2)
            self.assertEqual(len(set(calls)), 2)

    def test_legacy_time_reset_closes_session(self):
        with tempfile.TemporaryDirectory() as td:
            calls = []
            m = SessionManager(Path(td), reporter=lambda path: calls.append(path) or path)
            for seq, when in [(9, 50), (1, 1)]:
                p = packet(seq=seq, time_s=when)
                m.telemetry(p, AircraftState.from_packet(p))
            m.close()
            self.assertEqual(len(calls), 2)

    def test_idle_timeout_and_disable(self):
        with tempfile.TemporaryDirectory() as td:
            now = [0.]
            calls = []
            m = SessionManager(Path(td), reporter=lambda p: calls.append(p) or p,
                               clock=lambda: now[0], idle_timeout_s=15)
            p = packet()
            m.telemetry(p, AircraftState.from_packet(p))
            now[0] = 16
            m.idle_check()
            m.close()
            self.assertEqual(len(calls), 1)
        with tempfile.TemporaryDirectory() as td:
            now = [0.]
            m = SessionManager(Path(td), auto_report=False,
                               clock=lambda: now[0], idle_timeout_s=0)
            p = packet()
            m.telemetry(p, AircraftState.from_packet(p))
            now[0] = 100000
            m.idle_check()
            self.assertIsNotNone(m.current)
            m.close()

    def test_no_report_on_empty_end(self):
        with tempfile.TemporaryDirectory() as td:
            calls = []
            m = SessionManager(Path(td), reporter=lambda p: calls.append(p) or p)
            m.event("end")
            m.close()
            self.assertEqual(calls, [])

if __name__ == "__main__":
    unittest.main()
