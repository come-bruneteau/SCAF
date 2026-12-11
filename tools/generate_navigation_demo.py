"""Generate synthetic SCAF telemetry and an explicit route, without DCS."""
import argparse
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--out', type=Path, default=Path('data/mission_validator/Mission Validator-demo'))
    p.add_argument('--fail', action='store_true', help='Deliberately skip second waypoint')
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    waypoints = [(0., 0.), (5000., 0.), (5000., 5000.)]
    path = [(i * 100., 0.) for i in range(51)] + [(5000., i * 100.) for i in range(1, 51)]
    if args.fail:
        path = [(0., 0.), (0., 5000.), (5000., 5000.)]
    plan = {'format': 'scaf.mission-plan.v1', 'source_miz': 'SYNTHETIC-DEMO-NOT-A-REAL-MIZ',
            'theatre': 'synthetic', 'flyable_groups': [{
                'name': 'SCAF-DEMO', 'coalition': 'blue', 'kind': 'plane',
                'units': [{'name': 'Demo pilot', 'type': 'M-2000C', 'skill': 'Client'}],
                'waypoints': [{'name': 'WP' + str(j), 'x_m': x, 'y_m': y,
                               'altitude_m': 2500, 'speed_mps': 160}
                              for j, (x, y) in enumerate(waypoints)]}]}
    (args.out / 'mission_plan.json').write_text(json.dumps(plan, indent=2) + '\n', encoding='utf-8')
    with (args.out / 'telemetry.jsonl').open('w', encoding='utf-8') as f:
        for i, (x, y) in enumerate(path):
            packet = {'protocol': 'scaf.telemetry', 'version': 1, 'type': 'aircraft.state',
                      'sequence': i + 1, 'timestamp': i * 0.2, 'aircraft': {'type': 'M-2000C'},
                      'data': {'speed_mps': 160, 'altitude_m': 2500,
                               'fuel_internal_kg': 1200, 'fuel_external_kg': 0,
                               'acceleration_g': {'x': 0, 'y': 1, 'z': 0},
                               'position': {'lat_deg': None, 'lon_deg': None, 'alt_m': None},
                               'local_position': {'x_m': x, 'y_m': y}}}
            f.write(json.dumps(packet) + '\n')
    print('[SCAF mission_validator] Synthetic', 'FAIL' if args.fail else 'PASS', 'route:', args.out)


if __name__ == '__main__':
    main()
