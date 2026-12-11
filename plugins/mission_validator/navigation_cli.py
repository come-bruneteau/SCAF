"""Mission Validator standalone CLI: route checks without requiring DCS."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .navigation import NavigationError, validate_navigation


def main():
    p = argparse.ArgumentParser(description='SCAF Mission Validator offline waypoint and leg validation')
    p.add_argument('session', type=Path)
    p.add_argument('--plan', type=Path, required=True, help='JSON created by Mission Validator inspect')
    p.add_argument('--group', help='Exact flyable group name (required for multi-group missions)')
    p.add_argument('--radius', type=float, default=1000.0, help='Waypoint acceptance radius in meters')
    p.add_argument('--segments', type=Path, help='Optional leg constraints JSON')
    p.add_argument('--out', type=Path)
    args = p.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding='utf-8-sig'))
        segments = json.loads(args.segments.read_text(encoding='utf-8-sig')) if args.segments else None
        result = validate_navigation(args.session, plan, group_name=args.group,
                                     radius_m=args.radius, segment_rules=segments)
        target = args.out or (args.session / 'navigation_validation.json')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print('[SCAF mission_validator] Route:', result['route_status'], '| Overall:', result['overall'])
        print('[SCAF mission_validator] Waypoints:', len(result['reached']), '/', result['waypoints'])
        print('[SCAF mission_validator] Report:', target)
    except (OSError, ValueError, NavigationError) as exc:
        p.exit(1, f'[SCAF mission_validator] ERROR: {exc}\n')


if __name__ == '__main__':
    main()
