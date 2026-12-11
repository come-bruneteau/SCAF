"""Deterministic tests for automatic DCS mission/session binding."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from plugins.mission_validator.mission_binding import (
    read_events, associate_event, choose_group, bind_session, scan_sessions,
)


def make_miz(path: Path, *, groups=1) -> None:
    def group(n):
        return ('{ ["name"]="Flight %d", ["units"]={[1]={ ["name"]="Pilot", '
                '["type"]="M-2000C", ["skill"]="Client" }}, '
                '["route"]={["points"]={[1]={ ["name"]="WP0", '
                '["x"]=0,["y"]=0,["alt"]=2500,["speed"]=160}, '
                '[2]={ ["name"]="WP1",["x"]=1000,["y"]=0,'
                '["alt"]=2500,["speed"]=160}}} }') % n
    groups_text = ','.join(f'[{i}]={group(i)}' for i in range(1, groups+1))
    lua = ('mission = { ["theatre"]="Caucasus", ["coalition"]={ ["blue"]={ '
           '["country"]={ [1]={ ["plane"]={ ["group"]={' + groups_text +
           '} } } } } } }')
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('mission', lua)


def make_session(base: Path, started: float, *, completed=True) -> Path:
    folder = base / 'flight-1'
    folder.mkdir()
    stamp = datetime.fromtimestamp(started, timezone.utc).isoformat()
    (folder / 'metadata.json').write_text(json.dumps({
        'completed': completed, 'session_id': 'flight-1',
        'aircraft_type': 'M-2000C', 'started_at_utc': stamp,
    }))
    sample = {'protocol': 'scaf.telemetry', 'version': 1, 'type': 'aircraft.state',
              'sequence': 1, 'timestamp': 0.0, 'aircraft': {'type': 'M-2000C'},
              'data': {'speed_mps': 160, 'altitude_m': 2500,
                       'fuel_internal_kg': 800, 'fuel_external_kg': 0,
                       'acceleration_g': {'x': 0, 'y': 1, 'z': 0},
                       'position': {'lat_deg': None, 'lon_deg': None, 'alt_m': None},
                       'local_position': {'x_m': 0, 'y_m': 0}}}
    sample2 = json.loads(json.dumps(sample));sample2['sequence']=2
    sample2['timestamp']=0.2;sample2['data']['local_position']['x_m']=1000
    (folder/'telemetry.jsonl').write_text(json.dumps(sample)+'\n'+json.dumps(sample2)+'\n')
    return folder


class BindingTests(unittest.TestCase):
    def test_event_log(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'events.tsv'
            path.write_text('100\tC:\\test\\flight.miz\ninvalid\n101\t/home/a.miz\n')
            self.assertEqual(len(read_events(path)), 2)

    def test_distinct_launches_same_mission(self):
        events=[{'epoch': 100, 'number': 1, 'miz': 'a.miz'},
                {'epoch': 300, 'number': 2, 'miz': 'a.miz'}]
        self.assertEqual(associate_event(101, events)[0]['number'], 1)
        self.assertEqual(associate_event(301, events)[0]['number'], 2)

    def test_same_second_ambiguous(self):
        events=[{'epoch': 100, 'number': i, 'miz': 'a.miz'} for i in (1, 2)]
        self.assertEqual(associate_event(100, events)[1], 'AMBIGUOUS_MISSION_EVENT')

    def test_missing_event(self):
        self.assertEqual(associate_event(100, [])[1], 'NO_MISSION_EVENT')

    def test_binding_and_navigation(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);miz=root/'flight.miz';make_miz(miz)
            folder=make_session(root, 101)
            report=bind_session(folder, events=[{'epoch': 100,'number':1,'miz':str(miz)}], radius_m=100)
            self.assertEqual(report['status'], 'MATCHED')
            self.assertEqual(report['navigation_overall'], 'PASS')
            self.assertTrue((folder/'navigation_validation.json').exists())
            self.assertEqual(scan_sessions(root, events=[]), [])

    def test_ambiguous_group_no_navigation(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);miz=root/'flight.miz';make_miz(miz,groups=2)
            folder=make_session(root, 101)
            report=bind_session(folder, manual_miz=miz)
            self.assertEqual(report['status'], 'AMBIGUOUS_GROUP')
            self.assertFalse((folder/'navigation_validation.json').exists())
            # User can explicitly select the group for an offline rerun.
            report=bind_session(folder, manual_miz=miz, group='Flight 2')
            self.assertEqual(report['status'], 'MATCHED')

    def test_unavailable_miz(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);folder=make_session(root, 101)
            report=bind_session(folder, events=[{'epoch':100,'number':1,'miz':str(root/'missing.miz')}])
            self.assertEqual(report['status'], 'MIZ_INACCESSIBLE')

    def test_early_session_not_finished(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);folder=make_session(root,101, completed=False)
            self.assertEqual(bind_session(folder, manual_miz=root/'missing.miz')['status'], 'SESSION_NOT_CLOSED')


if __name__ == '__main__':
    unittest.main()
