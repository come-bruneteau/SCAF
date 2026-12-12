"""Additional non-mutating edge-case regression tests for the real SCAF modules."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from plugins.mission_validator.mission_binding import (
    associate_event, choose_group, bind_session, scan_sessions,
)
from plugins.mission_validator.navigation import validate_navigation


def make_session(root, *, completed=True, local_position=None):
    p = Path(root) / 'flight'
    p.mkdir()
    (p / 'metadata.json').write_text(json.dumps({
        'completed': completed, 'session_id': 'flight', 'aircraft_type': 'Su-25T',
        'started_at_utc': datetime.fromtimestamp(100, timezone.utc).isoformat(),
    }), encoding='utf-8')
    packet = {'protocol': 'scaf.telemetry', 'version': 1, 'type': 'aircraft.state',
              'sequence': 1, 'timestamp': 0.0, 'aircraft': {'type': 'Su-25T'},
              'data': {'speed_mps': 100, 'altitude_m': 2000, 'fuel_internal_kg': 900,
                       'fuel_external_kg': 0, 'acceleration_g': {'x': 0, 'y': 1, 'z': 0},
                       'position': {'lat_deg': None, 'lon_deg': None, 'alt_m': None},
                       'local_position': local_position}}
    (p / 'telemetry.jsonl').write_text(json.dumps(packet) + '\n', encoding='utf-8')
    return p


def simple_plan():
    return {'format': 'scaf.mission-plan.v1', 'theatre': 'Caucasus',
            'flyable_groups': [{'name': 'demo', 'units': [{'name': 'Pilot', 'type': 'Su-25T', 'skill': 'Player'}],
                               'waypoints': [{'name': 'WP0', 'x_m': 0, 'y_m': 0},
                                             {'name': 'WP1', 'x_m': 1000, 'y_m': 0}]}]}


class MissionEdgeCases(unittest.TestCase):
    def test_no_event_is_not_pass(self):
        with tempfile.TemporaryDirectory() as d:
            folder = make_session(d)
            result = bind_session(folder, events=[])
            self.assertEqual(result['status'], 'NO_MISSION_EVENT')
            self.assertFalse((folder/'navigation_validation.json').exists())

    def test_future_event_is_not_selected(self):
        self.assertEqual(associate_event(100, [{'epoch': 101, 'number': 1, 'miz': 'future.miz'}])[1], 'NO_MISSION_EVENT')

    def test_same_second_events_are_ambiguous(self):
        events = [{'epoch': 98, 'number': k, 'miz': 'a.miz'} for k in (1, 2)]
        self.assertEqual(associate_event(100, events)[1], 'AMBIGUOUS_MISSION_EVENT')

    def test_event_too_old_is_not_matched(self):
        self.assertEqual(associate_event(1901, [{'epoch': 100, 'number': 1, 'miz': 'a.miz'}])[1], 'NO_MISSION_EVENT')

    def test_two_same_aircraft_groups_ambiguous(self):
        plan = simple_plan()
        plan['flyable_groups'].append({'name': 'other', 'units': [{'type': 'Su-25T', 'skill': 'Client'}], 'waypoints': []})
        self.assertEqual(choose_group(plan, 'Su-25T'), (None, 'AMBIGUOUS_GROUP'))
        self.assertEqual(choose_group(plan, 'Su-25T', 'demo'), ('demo', 'MATCHED'))
        self.assertEqual(choose_group(plan, 'Su-25T', 'missing')[1], 'GROUP_OVERRIDE_NOT_FOUND')

    def test_aircraft_not_found(self):
        self.assertEqual(choose_group(simple_plan(), 'Mirage F1C')[1], 'AIRCRAFT_NOT_FOUND')

    def test_missing_miz_records_failure_not_pass(self):
        with tempfile.TemporaryDirectory() as d:
            folder = make_session(d)
            result = bind_session(folder, manual_miz=Path(d)/'not-there.miz')
            self.assertEqual(result['status'], 'MIZ_INACCESSIBLE')
            self.assertFalse((folder/'navigation_validation.json').exists())

    def test_corrupt_miz_records_failure_not_pass(self):
        with tempfile.TemporaryDirectory() as d:
            folder = make_session(d)
            path = Path(d)/'broken.miz'
            path.write_bytes(b'not a zip')
            self.assertEqual(bind_session(folder, manual_miz=path)['status'], 'PLAN_UNREADABLE')

    def test_unclosed_session_cannot_be_bound(self):
        with tempfile.TemporaryDirectory() as d:
            folder = make_session(d, completed=False)
            self.assertEqual(bind_session(folder, manual_miz=Path(d)/'missing.miz')['status'], 'SESSION_NOT_CLOSED')

    def test_missing_local_positions_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            folder = make_session(d, local_position=None)
            verdict = validate_navigation(folder, simple_plan(), radius_m=100)
            self.assertEqual(verdict['route_status'], 'UNKNOWN')
            self.assertEqual(verdict['overall'], 'UNKNOWN')

    def test_incomplete_path_cannot_pass(self):
        with tempfile.TemporaryDirectory() as d:
            folder = make_session(d, local_position={'x_m': 0, 'y_m': 0})
            verdict = validate_navigation(folder, simple_plan(), radius_m=100)
            self.assertEqual(verdict['route_status'], 'INCOMPLETE')
            self.assertNotEqual(verdict['overall'], 'PASS')

    def test_unassociated_session_is_not_silently_marked_matched(self):
        with tempfile.TemporaryDirectory() as d:
            folder = make_session(d)
            self.assertEqual(scan_sessions(Path(d), events=[]), [])
            self.assertFalse((folder/'mission_binding.json').exists())

if __name__ == '__main__':
    unittest.main()
