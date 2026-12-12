"""Offline replay acceptance tests, independent of the DCS runtime."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from plugins.vr_hud.gloc.replay import evaluate_session


def pkt(i: int, t: float, g):
    return {"protocol": "scaf.telemetry", "version": 1, "type": "aircraft.state",
            "sequence": i, "timestamp": t, "aircraft": {"type": "Su-25T"},
            "data": {"acceleration_g": {"x": 0, "y": g, "z": 0}}}


class GlocReplayTests(unittest.TestCase):
    def test_recorded_wrappers_and_raw_packets(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'telemetry.jsonl'
            packets = [pkt(i+1, i*.25, 7.5) for i in range(12)]
            lines = [json.dumps({'packet': p}) if i % 2 else json.dumps(p)
                     for i,p in enumerate(packets)]
            path.write_text('\n'.join(lines)+'\n', encoding='utf-8')
            rows,bad = evaluate_session(Path(d))
            self.assertEqual(len(rows),12)
            self.assertEqual(bad,0)
            self.assertGreater(rows[-1]['intensity'],0)

    def test_invalid_lines_reset_state(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'telemetry.jsonl'
            path.write_text(json.dumps(pkt(1,0,8))+'\n'+json.dumps(pkt(2,1,8))+'\n'+'bad\n'+
                            json.dumps(pkt(3,2,8))+'\n',encoding='utf-8')
            rows,bad = evaluate_session(Path(d))
            self.assertEqual(bad,1)
            self.assertEqual(len(rows),3)
            self.assertGreater(rows[1]['intensity'],0)
            self.assertEqual(rows[2]['intensity'],0)

    def test_missing_g_not_fabricated(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'telemetry.jsonl'
            p=pkt(1,0,5)
            p['data']['acceleration_g']=None
            path.write_text(json.dumps(p)+'\n',encoding='utf-8')
            rows,bad=evaluate_session(Path(d))
            self.assertEqual(bad,0)
            self.assertFalse(rows[0]['valid'])
            self.assertEqual(rows[0]['intensity'],0)

    def test_missing_session_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                evaluate_session(Path(d))


if __name__ == '__main__':
    unittest.main()
