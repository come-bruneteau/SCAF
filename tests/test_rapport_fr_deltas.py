"""Régression des écarts et du PDF unique, sans démarrage DCS."""
import json
from pathlib import Path
import tempfile
import unittest

from plugins.mission_validator.navigation import validate_navigation
from plugins.flight_report.python.src.generate_report import generate


def packet(sequence, x, *, speed=195, altitude=2950, g=3):
    return {'protocol': 'scaf.telemetry', 'version': 1, 'type': 'aircraft.state',
            'sequence': sequence, 'timestamp': (sequence - 1) * 0.2,
            'aircraft': {'type': 'M-2000C'}, 'data': {
                'speed_mps': speed, 'altitude_m': altitude,
                'fuel_internal_kg': 800, 'fuel_external_kg': 0,
                'acceleration_g': {'x': 0, 'y': g, 'z': 0},
                'position': {'lat_deg': None, 'lon_deg': None, 'alt_m': None},
                'local_position': {'x_m': x, 'y_m': 0}}}


class RapportFrancaisTests(unittest.TestCase):
    def test_each_delta_and_criterion(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            plan = {'format': 'scaf.mission-plan.v1', 'source_miz': str(folder/'essai.miz'),
                    'theatre': 'synthetic', 'flyable_groups': [{
                        'name': 'demo', 'waypoints': [
                            {'name': 'A', 'x_m': 0, 'y_m': 0, 'altitude_m': 2500, 'speed_mps': 160},
                            {'name': 'B', 'x_m': 1000, 'y_m': 0, 'altitude_m': 2500, 'speed_mps': 160}]}]}
            (folder/'metadata.json').write_text(json.dumps({
                'session_id': 'example', 'aircraft_type': 'M-2000C', 'completed': True}))
            (folder/'telemetry.jsonl').write_text('\n'.join(json.dumps(packet(i+1, x))
                                                       for i, x in enumerate([0, 500, 1000]))+'\n')
            limits = {'legs': [{'normal_g': {'min': 0, 'max': 2.5},
                                'ias_mps': {'min': 150, 'max': 180},
                                'altitude_m': {'min': 2400, 'max': 2800}}]}
            nav = validate_navigation(folder, plan, radius_m=500, segment_rules=limits)
            self.assertEqual(nav['overall'], 'FAIL')
            self.assertEqual(nav['waypoint_diagnostics'][0]['speed_delta_mps'], 35)
            self.assertEqual(nav['waypoint_diagnostics'][0]['altitude_delta_m'], 450)
            self.assertEqual(nav['waypoint_diagnostics'][0]['normal_g_exceedance'], 0.5)
            leg = nav['segments'][0]
            self.assertEqual(leg['ias_mps']['observed_max'], 195)
            self.assertEqual(leg['altitude_m']['observed_max'], 2950)
            self.assertEqual(leg['normal_g']['observed_max'], 3)
            (folder/'navigation_validation.json').write_text(json.dumps(nav))
            (folder/'mission_binding.json').write_text(json.dumps({
                'status': 'MATCHED', 'miz': plan['source_miz'], 'group': 'demo'}))
            pdf, summary = generate(folder)
            self.assertFalse(summary['flight_plan']['verdict'])
            self.assertEqual(len(list(pdf.parent.glob('*.pdf'))), 1)
            try:
                import fitz
            except ImportError:
                return  # PyMuPDF is optional; the PDF was generated successfully.
            with fitz.open(str(pdf)) as doc:
                content = '\n'.join(page.get_text() for page in doc)
            for label in ('RAPPORT DE VOL', 'Critère', 'Vitesse IAS',
                          'Facteur G', 'Dépassement', 'Contrôles par segment'):
                self.assertIn(label, content)
            for english in ('FLIGHT REPORT', 'Aircraft', 'Ground track', 'Valid samples'):
                self.assertNotIn(english, content)

    def test_g_without_limit_is_not_a_failure(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            plan = {'format':'scaf.mission-plan.v1', 'flyable_groups': [{'name': 'demo',
                    'waypoints': [{'x_m':0, 'y_m':0}, {'x_m':1000, 'y_m':0}]}]}
            (folder/'telemetry.jsonl').write_text('\n'.join(json.dumps(packet(i+1,x,g=8))
                                                  for i,x in enumerate([0,1000]))+'\n')
            nav = validate_navigation(folder, plan, radius_m=100)
            self.assertEqual(nav['overall'], 'PASS')
            self.assertIsNone(nav['waypoint_diagnostics'][0]['normal_g_limits'])

if __name__ == '__main__':
    unittest.main()
