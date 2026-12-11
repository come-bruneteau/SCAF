"""Regression tests for safe automatic mission-to-session association."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plugins.mission_validator.mission_binding import associate_event, scan_sessions


def session(root: Path, name: str, started: int, binding: dict | None = None):
    path = root / name
    path.mkdir()
    (path / 'metadata.json').write_text(json.dumps({
        'completed': True,
        'session_id': name,
        'started_at_utc': datetime.fromtimestamp(started, timezone.utc).isoformat(),
        'aircraft_type': 'M-2000C',
    }), encoding='utf-8')
    if binding is not None:
        (path / 'mission_binding.json').write_text(json.dumps(binding), encoding='utf-8')
    return path


class AssociationSafetyTests(unittest.TestCase):
    def test_future_launch_is_not_accepted(self):
        event = {'epoch': 101, 'number': 1, 'miz': 'future.miz'}
        self.assertEqual(associate_event(100.5, [event])[1], 'NO_MISSION_EVENT')

    def test_one_event_cannot_bind_two_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session(root, 'first', 101)
            session(root, 'second', 102)
            event = {'epoch': 100, 'number': 1, 'miz': 'a.miz'}
            calls = []

            def fake_bind(folder, *, events, **kwargs):
                found, status = associate_event(
                    101 if folder.name == 'first' else 102, events)
                calls.append((folder.name, status))
                if found is None:
                    return {'status': status}
                return {'status': 'MATCHED', 'source': 'DCS_HOOK',
                        'event_epoch': found['epoch'], 'event_line': found['number']}

            with patch('plugins.mission_validator.mission_binding.bind_session', side_effect=fake_bind):
                scan_sessions(root, events=[event])
            self.assertEqual(calls, [('first', 'MATCHED'), ('second', 'NO_MISSION_EVENT')])

    def test_prior_binding_reserves_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session(root, 'already', 101, {'status': 'MATCHED', 'source': 'DCS_HOOK',
                                           'event_epoch': 100, 'event_line': 1})
            session(root, 'new', 102)
            event = {'epoch': 100, 'number': 1, 'miz': 'a.miz'}
            with patch('plugins.mission_validator.mission_binding.bind_session') as bind:
                scan_sessions(root, events=[event])
                self.assertEqual(bind.call_count, 1)
                self.assertEqual(bind.call_args.kwargs['events'], [])


if __name__ == '__main__':
    unittest.main()
