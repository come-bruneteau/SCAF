"""One-PDF integration checks for optional Mission Validator navigation diagnostics."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from plugins.mission_validator.navigation import validate_navigation
from plugins.flight_report.python.src.generate_report import load_flight_plan, generate


def packet(seq: int, x: float, y: float, speed: float = 175.0) -> dict:
    return {
        'protocol': 'scaf.telemetry', 'version': 1, 'type': 'aircraft.state',
        'sequence': seq, 'timestamp': (seq - 1) * 0.2,
        'aircraft': {'type': 'M-2000C'},
        'data': {
            'speed_mps': speed, 'altitude_m': 2650,
            'fuel_internal_kg': 800, 'fuel_external_kg': 0,
            'acceleration_g': {'x': 0, 'y': 1, 'z': 0},
            'position': {'lat_deg': None, 'lon_deg': None, 'alt_m': None},
            'local_position': {'x_m': x, 'y_m': y},
        },
    }


def setup_session(folder: Path, points, *, bind=False):
    folder.mkdir(exist_ok=True, parents=True)
    (folder / 'metadata.json').write_text(json.dumps({
        'session_id': 'test-session', 'aircraft_type': 'M-2000C',
        'completed': True,
    }), encoding='utf-8')
    (folder / 'telemetry.jsonl').write_text(
        ''.join(json.dumps(packet(i + 1, x, y)) + '\n' for i, (x, y) in enumerate(points)),
        encoding='utf-8')
    plan = {
        'format': 'scaf.mission-plan.v1', 'source_miz': str(folder / 'demo.miz'),
        'theatre': 'synthetic', 'flyable_groups': [{
            'name': 'demo', 'units': [{'type': 'M-2000C'}],
            'waypoints': [
                {'name': 'A', 'x_m': 0, 'y_m': 0, 'speed_mps': 160, 'altitude_m': 2500},
                {'name': 'B', 'x_m': 1000, 'y_m': 0, 'speed_mps': 160, 'altitude_m': 2500},
            ],
        }],
    }
    if bind:
        navigation = validate_navigation(folder, plan, radius_m=500)
        (folder / 'navigation_validation.json').write_text(json.dumps(navigation), encoding='utf-8')
        (folder / 'mission_binding.json').write_text(json.dumps({
            'status': 'MATCHED', 'miz': plan['source_miz'], 'group': 'demo',
        }), encoding='utf-8')
        return navigation
    return None


class UnifiedReportTests(unittest.TestCase):
    def test_unassociated_plan_is_absent(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            setup_session(folder, [(0, 400), (1000, 400)])
            self.assertIsNone(load_flight_plan(folder))

    def test_pass_diagnostics_and_deltas(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            navigation = setup_session(folder, [(0, 400), (1000, 400)], bind=True)
            self.assertEqual(navigation['route_status'], 'PASS')
            self.assertEqual(navigation['distance_statistics']['mean_closest_distance_m'], 400)
            self.assertEqual(navigation['waypoint_diagnostics'][0]['speed_delta_mps'], 15)
            self.assertEqual(navigation['waypoint_diagnostics'][0]['altitude_delta_m'], 150)
            self.assertIs(load_flight_plan(folder)['verdict'], True)

    def test_missed_waypoint_measured_and_no_false_success(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            navigation = setup_session(folder, [(0, 0), (0, 800)], bind=True)
            self.assertEqual(navigation['route_status'], 'INCOMPLETE')
            self.assertIs(load_flight_plan(folder)['verdict'], False)
            self.assertEqual(navigation['waypoint_diagnostics'][1]['closest_distance_m'], 1000)

    def test_missing_position_has_undetermined_verdict(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            setup_session(folder, [(0, 0), (1000, 0)], bind=True)
            entries = [json.loads(s) for s in (folder / 'telemetry.jsonl').read_text().splitlines()]
            for e in entries:
                e['data']['local_position'] = None
            (folder / 'telemetry.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in entries))
            plan = {'format': 'scaf.mission-plan.v1', 'source_miz': str(folder / 'demo.miz'),
                    'theatre': 'synthetic', 'flyable_groups': [{
                        'name': 'demo', 'waypoints': [
                            {'x_m': 0, 'y_m': 0}, {'x_m': 1000, 'y_m': 0}]}]}
            (folder / 'navigation_validation.json').write_text(
                json.dumps(validate_navigation(folder, plan)), encoding='utf-8')
            self.assertIsNone(load_flight_plan(folder)['verdict'])

    def test_single_pdf_without_plan(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            setup_session(folder, [(0, 0), (1000, 0)])
            pdf, summary = generate(folder)
            self.assertTrue(pdf.is_file())
            self.assertNotIn('flight_plan', summary)
            self.assertEqual(len(list((folder / 'report').glob('*.pdf'))), 1)

    def test_single_pdf_with_plan(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            setup_session(folder, [(0, 400), (1000, 400)], bind=True)
            pdf, summary = generate(folder)
            self.assertTrue(pdf.is_file())
            self.assertTrue(summary['flight_plan']['verdict'])
            self.assertEqual(len(list((folder / 'report').glob('*.pdf'))), 1)


if __name__ == '__main__':
    unittest.main()
