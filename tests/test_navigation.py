import json
from pathlib import Path
import tempfile
import unittest

from plugins.mission_validator.navigation import validate_navigation, NavigationError


def plan():
    return {'format': 'scaf.mission-plan.v1', 'theatre': 'synthetic',
            'flyable_groups': [{'name': 'demo', 'units': [{'type': 'M-2000C'}],
                                'waypoints': [
                                    {'name': 'A', 'x_m': 0, 'y_m': 0},
                                    {'name': 'B', 'x_m': 1000, 'y_m': 0},
                                    {'name': 'C', 'x_m': 1000, 'y_m': 1000}]}]}


def packet(i, pos, *, altitude=1200, speed=160):
    return {'protocol': 'scaf.telemetry', 'version': 1, 'type': 'aircraft.state',
            'sequence': i + 1, 'timestamp': i * 0.2, 'aircraft': {'type': 'M-2000C'},
            'data': {'speed_mps': speed, 'altitude_m': altitude,
                     'fuel_internal_kg': 900, 'fuel_external_kg': 0,
                     'acceleration_g': {'x': 0, 'y': 1, 'z': 0},
                     'position': {'lat_deg': None, 'lon_deg': None, 'alt_m': None},
                     'local_position': None if pos is None else {'x_m': pos[0], 'y_m': pos[1]}}}


class NavigationTests(unittest.TestCase):
    def evaluate(self, points, *, radius=50, spec=None, plan_arg=None):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder/'telemetry.jsonl').write_text(''.join(json.dumps(packet(i, pt)) + '\n' for i, pt in enumerate(points)))
            return validate_navigation(folder, plan_arg or plan(), radius_m=radius, segment_rules=spec)

    def test_ordered_waypoints(self):
        result = self.evaluate([(0, 0), (500, 0), (1000, 0), (1000, 500), (1000, 1000)])
        self.assertEqual(result['route_status'], 'PASS')
        self.assertEqual(result['overall'], 'PASS')
        self.assertEqual(len(result['reached']), 3)

    def test_sparse_track_segment_intersection(self):
        result = self.evaluate([(0, 0), (1000, 0), (1000, 1000)])
        self.assertEqual(result['route_status'], 'PASS')

    def test_incomplete(self):
        result = self.evaluate([(0, 0), (500, 0)])
        self.assertEqual(result['route_status'], 'INCOMPLETE')
        self.assertEqual(result['overall'], 'UNKNOWN')

    def test_wrong_order(self):
        result = self.evaluate([(0, 0), (1000, 1000), (1000, 0), (1000, 1000)], radius=50)
        self.assertEqual(result['route_status'], 'FAIL')
        self.assertTrue(result['out_of_order'])

    def test_no_local_position_unknown(self):
        result = self.evaluate([None, None])
        self.assertEqual(result['route_status'], 'UNKNOWN')
        self.assertEqual(result['overall'], 'UNKNOWN')

    def test_leg_ias_violation(self):
        limits = {'legs': [{'ias_mps': {'min': 120, 'max': 130}}, {}]}
        result = self.evaluate([(0, 0), (200, 0), (700, 0)], spec=limits)
        self.assertEqual(result['segments'][0]['ias_mps']['status'], 'FAIL')
        self.assertEqual(result['overall'], 'FAIL')

    def test_multi_group_needs_selection(self):
        p = plan()
        p['flyable_groups'].append({'name': 'other', 'waypoints': [{'x_m': 1, 'y_m': 2}]})
        with self.assertRaisesRegex(NavigationError, 'specify --group'):
            self.evaluate([(0, 0)], plan_arg=p)

    def test_bad_radius(self):
        with self.assertRaises(NavigationError):
            self.evaluate([(0, 0)], radius=-100)


if __name__ == '__main__':
    unittest.main()
