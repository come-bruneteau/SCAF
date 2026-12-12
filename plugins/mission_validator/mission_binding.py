"""Associate DCS mission launch events with completed SCAF flight sessions.

This component is deliberately separate from SCAF Core and the stable VR HUD.
It never executes code from .miz archives and never guesses a player group if
multiple matching flyable groups exist.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any

from .mission_reader import extract_plan, MissionReadError
from .navigation import validate_navigation, NavigationError


def atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)


def read_events(path: Path) -> list[dict]:
    """Accept only the local tab-separated launch journal produced by the DCS hook."""
    if not path.is_file():
        return []
    events = []
    # Reading only the tail would lose earlier mission-to-session associations.
    # Refuse unbounded archives instead; archived files can be moved by an operator.
    if path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError('Mission event log exceeds 4 MiB; archive it before continuing')
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        columns = line.split('\t', 1)
        if len(columns) != 2:
            continue
        try:
            epoch = int(columns[0])
        except ValueError:
            continue
        candidate = columns[1]
        if epoch < 1 or len(candidate) > 2048 or not candidate.lower().endswith('.miz'):
            continue
        events.append({'epoch': epoch, 'number': number, 'miz': candidate})
    return events


def session_started(metadata: dict) -> float:
    iso = metadata.get('started_at_utc')
    if not isinstance(iso, str):
        raise ValueError('Session lacks started_at_utc')
    moment = datetime.fromisoformat(iso.replace('Z', '+00:00'))
    if moment.tzinfo is None:
        raise ValueError('Session start must include a time zone')
    return moment.timestamp()


def associate_event(start_epoch: float, events: list[dict], *, window_seconds: int = 1800) -> tuple[dict | None, str]:
    """Choose a preceding launch; never match a launch from the session's future."""
    # The hook stores seconds; the session timestamp has fractional seconds.
    candidates = [e for e in events if 0 <= start_epoch - e['epoch'] <= window_seconds]
    if not candidates:
        return None, 'NO_MISSION_EVENT'
    latest = max(e['epoch'] for e in candidates)
    recent = [e for e in candidates if e['epoch'] == latest]
    if len(recent) != 1:
        return None, 'AMBIGUOUS_MISSION_EVENT'
    return recent[0], 'MATCHED'


def choose_group(plan: dict, aircraft_type: str, override: str | None = None) -> tuple[str | None, str]:
    groups = plan.get('flyable_groups', [])
    if override:
        matching = [g for g in groups if g.get('name') == override and
                    any(u.get('type') == aircraft_type for u in g.get('units', []))]
        return (override, 'MATCHED') if len(matching) == 1 else (None, 'GROUP_OVERRIDE_NOT_FOUND')
    matching = [g for g in groups if any(u.get('type') == aircraft_type and
                str(u.get('skill', '')).lower() in ('client', 'player') for u in g.get('units', []))]
    if len(matching) == 1:
        return matching[0]['name'], 'MATCHED'
    return None, 'AMBIGUOUS_GROUP' if matching else 'AIRCRAFT_NOT_FOUND'


def bind_session(session_dir: Path, *, events: list[dict] | None = None,
                 manual_miz: Path | None = None, group: str | None = None,
                 segments: dict | None = None, radius_m: float = 1000.0,
                 window_seconds: int = 1800, refresh_report: bool = False) -> dict:
    """Create a persistent audit record and navigation verdict for a closed session."""
    meta = json.loads((session_dir / 'metadata.json').read_text(encoding='utf-8'))
    if meta.get('completed') is not True:
        return {'status': 'SESSION_NOT_CLOSED'}
    if manual_miz is not None:
        mission = str(manual_miz)
        event = None
        source = 'MANUAL'
    else:
        event, status = associate_event(session_started(meta), events or [], window_seconds=window_seconds)
        if event is None:
            return {'status': status}
        mission = event['miz']
        source = 'DCS_HOOK'
    if not Path(mission).is_file():
        result = {'status': 'MIZ_INACCESSIBLE', 'source': source, 'miz': mission,
                  'event_epoch': event['epoch'] if event else None,
                  'event_line': event['number'] if event else None}
        atomic_json(session_dir / 'mission_binding.json', result)
        return result
    try:
        plan = extract_plan(Path(mission))
    except (OSError, ValueError, MissionReadError) as exc:
        result = {'status': 'PLAN_UNREADABLE', 'source': source, 'miz': mission,
                  'reason': str(exc),
                  'event_epoch': event['epoch'] if event else None,
                  'event_line': event['number'] if event else None}
        atomic_json(session_dir / 'mission_binding.json', result)
        return result
    chosen, status = choose_group(plan, str(meta.get('aircraft_type', '')), group)
    result = {'format': 'scaf.mission-binding.v1', 'status': status,
              'source': source, 'miz': mission, 'session_id': meta.get('session_id'),
              'aircraft_type': meta.get('aircraft_type'), 'group': chosen,
              'event_epoch': event['epoch'] if event else None,
              'event_line': event['number'] if event else None}
    if chosen is None:
        atomic_json(session_dir / 'mission_binding.json', result)
        return result
    atomic_json(session_dir / 'mission_plan.json', plan)
    try:
        navigation = validate_navigation(session_dir, plan, group_name=chosen,
                                         segment_rules=segments, radius_m=radius_m)
    except (OSError, ValueError, NavigationError) as exc:
        result['status'] = 'NAVIGATION_ERROR'
        result['reason'] = str(exc)
    else:
        atomic_json(session_dir / 'navigation_validation.json', navigation)
        result['navigation_overall'] = navigation['overall']
        result['navigation_route_status'] = navigation['route_status']
    atomic_json(session_dir / 'mission_binding.json', result)
    if refresh_report and result['status'] == 'MATCHED':
        # One canonical PDF, enriched after navigation is available.
        try:
            from plugins.flight_report.python.src.generate_report import generate
            generate(session_dir)
        except Exception as exc:
            result['report_refresh_error'] = str(exc)
            atomic_json(session_dir / 'mission_binding.json', result)
    return result


def scan_sessions(sessions_dir: Path, **options: Any) -> list[dict]:
    """Match one hook launch to at most one recorded session.

    Previous matches are reserved before processing new sessions, including
    matches for sessions that have already been processed in earlier loops.
    """
    results = []
    metadata_files = list(sessions_dir.glob('*/metadata.json'))
    consumed: set[tuple[int, int]] = set()

    for metadata in metadata_files:
        binding = metadata.parent / 'mission_binding.json'
        if not binding.is_file():
            continue
        try:
            previous = json.loads(binding.read_text(encoding='utf-8'))
            if previous.get('source') == 'DCS_HOOK':
                epoch, line = previous.get('event_epoch'), previous.get('event_line')
                if type(epoch) is int and type(line) is int:
                    consumed.add((epoch, line))
        except (OSError, ValueError, TypeError, AttributeError):
            continue

    def start_time(metadata: Path) -> float:
        try:
            return session_started(json.loads(metadata.read_text(encoding='utf-8')))
        except (OSError, ValueError, TypeError, AttributeError):
            return float('inf')

    for metadata in sorted(metadata_files, key=lambda p: (start_time(p), str(p))):
        folder = metadata.parent
        if (folder / 'mission_binding.json').exists():
            continue
        try:
            local_options = dict(options)
            local_options['refresh_report'] = True
            local_options['events'] = [e for e in options.get('events', [])
                                       if (e['epoch'], e['number']) not in consumed]
            result = bind_session(folder, **local_options)
            if result.get('source') == 'DCS_HOOK':
                epoch, line = result.get('event_epoch'), result.get('event_line')
                if type(epoch) is int and type(line) is int:
                    consumed.add((epoch, line))
            if result['status'] not in ('SESSION_NOT_CLOSED', 'NO_MISSION_EVENT'):
                results.append({'session': str(folder), **result})
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            results.append({'session': str(folder), 'status': 'ERROR', 'reason': str(exc)})
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description='SCAF Mission Validator: automatic mission/session binding')
    sub = parser.add_subparsers(dest='command', required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--group', help='Exact group name when several aircraft match')
    common.add_argument('--segments', type=Path, help='JSON containing per-leg limits')
    common.add_argument('--radius', type=float, default=1000.0)
    once = sub.add_parser('bind', parents=[common], help='Validate a completed session against an explicit .miz')
    once.add_argument('session', type=Path)
    once.add_argument('--miz', type=Path, required=True)
    watch = sub.add_parser('watch', parents=[common], help='Monitor mission events and closed flight sessions')
    watch.add_argument('--events', type=Path, required=True)
    watch.add_argument('--sessions-dir', type=Path, default=Path('data/sessions'))
    watch.add_argument('--interval', type=float, default=1.0)
    watch.add_argument('--window-seconds', type=int, default=1800)
    args = parser.parse_args()
    try:
        segments = json.loads(args.segments.read_text(encoding='utf-8')) if args.segments else None
        if args.radius <= 0 or (args.command == 'watch' and args.interval <= 0):
            parser.error('radius and interval must be positive')
        if args.command == 'bind':
            result = bind_session(args.session, manual_miz=args.miz, group=args.group,
                                  segments=segments, radius_m=args.radius, refresh_report=True)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            if result['status'] != 'MATCHED':
                raise SystemExit(2)
        else:
            if args.window_seconds <= 0:
                parser.error('window-seconds must be positive')
            print('[SCAF mission_validator] Monitoring mission events and sessions', flush=True)
            while True:
                events = read_events(args.events)
                for result in scan_sessions(args.sessions_dir, events=events, group=args.group,
                                            segments=segments, radius_m=args.radius,
                                            window_seconds=args.window_seconds):
                    print(json.dumps(result, ensure_ascii=False), flush=True)
                time.sleep(args.interval)
    except KeyboardInterrupt:
        print('\n[SCAF mission_validator] Stopped')
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(1, f'[SCAF mission_validator] ERROR: {exc}\n')


if __name__ == '__main__':
    main()
