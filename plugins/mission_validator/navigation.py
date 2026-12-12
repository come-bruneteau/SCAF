"""Mission Validator: deterministic DCS-local XY route validation against recorded SCAF packets.

This works without any map projection: mission x/y and LoGetSelfData.Position.x/z
are in the same DCS local world coordinate reference. No untrusted Lua is executed.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from core.models.aircraft_state import AircraftState, TelemetryValidationError


class NavigationError(ValueError):
    pass


def _finite_number(value: Any, label: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise NavigationError(f'{label}: finite number required')
    return float(value)


def _choose_group(plan: dict, group_name: str | None) -> dict:
    groups = plan.get('flyable_groups')
    if not isinstance(groups, list) or not groups:
        raise NavigationError('Plan does not contain flyable groups')
    if group_name is None:
        if len(groups) != 1:
            raise NavigationError('Multiple flyable groups: specify --group exactly')
        return groups[0]
    matched = [g for g in groups if g.get('name') == group_name]
    if len(matched) != 1:
        raise NavigationError(f'Group {group_name!r} not uniquely found')
    return matched[0]


def _segment_closest(a: tuple[float, float], b: tuple[float, float], p: tuple[float, float]) -> tuple[float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length_sq = dx * dx + dy * dy
    t = min(1.0, max(0.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length_sq)) if length_sq else 0.0
    return math.hypot(a[0] + t * dx - p[0], a[1] + t * dy - p[1]), t


def _position(packet: dict) -> tuple[float, float] | None:
    position = packet.get('data', {}).get('local_position')
    if position is None:
        return None
    if not isinstance(position, dict) or set(position) != {'x_m', 'y_m'}:
        return None
    try:
        return _finite_number(position['x_m'], 'x_m'), _finite_number(position['y_m'], 'y_m')
    except NavigationError:
        return None


def _limits(rule: dict | None, key: str) -> tuple[float, float] | None:
    if not rule or key not in rule:
        return None
    obj = rule[key]
    if not isinstance(obj, dict) or set(obj) != {'min', 'max'}:
        raise NavigationError(f'{key}: expected min/max')
    low = _finite_number(obj['min'], key + '.min')
    high = _finite_number(obj['max'], key + '.max')
    if low > high:
        raise NavigationError(f'{key}: min exceeds max')
    return low, high


def validate_navigation(session_dir: Path, plan: dict, *, group_name: str | None = None,
                        radius_m: float = 1000.0, segment_rules: dict | None = None) -> dict:
    """Evaluate ordered route plus optional per-leg IAS (m/s) and ASL altitude (m).

    Every sampled track segment is tested for proximity to waypoint discs to avoid
    missing a waypoint merely because samples are sparse. Results are UNKNOWN when
    a route has no usable local positions or measurements required for a rule.
    """
    radius_m = _finite_number(radius_m, 'radius_m')
    if not 0 < radius_m <= 20000:
        raise NavigationError('radius_m must be in (0, 20000]')
    if plan.get('format') != 'scaf.mission-plan.v1':
        raise NavigationError('Unsupported mission plan')
    group = _choose_group(plan, group_name)
    raw_wps = group.get('waypoints')
    if not isinstance(raw_wps, list) or not raw_wps:
        raise NavigationError('No route waypoints for selected group')
    wps = []
    for i, raw in enumerate(raw_wps):
        if not isinstance(raw, dict):
            raise NavigationError(f'WP{i}: expected object')
        wps.append({'index': i, 'name': raw.get('name') or f'WP{i}',
                    'xy': (_finite_number(raw.get('x_m'), f'WP{i}.x_m'),
                           _finite_number(raw.get('y_m'), f'WP{i}.y_m'))})
    legs = max(0, len(wps) - 1)
    leg_rules = []
    if segment_rules is not None:
        if not isinstance(segment_rules, dict) or set(segment_rules) != {'legs'} or not isinstance(segment_rules['legs'], list):
            raise NavigationError('segment_rules must contain a legs array')
        if len(segment_rules['legs']) != legs:
            raise NavigationError(f'Expected exactly {legs} leg rule entries')
        leg_rules = segment_rules['legs']
    else:
        leg_rules = [{} for _ in range(legs)]
    for item in leg_rules:
        if not isinstance(item, dict) or set(item) - {'altitude_m', 'ias_mps', 'normal_g'}:
            raise NavigationError('Unexpected segment rule')
    leg_states = [{'index': i, 'from': wps[i]['name'], 'to': wps[i + 1]['name'],
                   'checked_samples': 0, 'missing_samples': 0, 'violations': 0,
                   'first_violation': None, 'altitude_m': None, 'ias_mps': None, 'normal_g': None}
                  for i in range(legs)]
    for i, rule in enumerate(leg_rules):
        for key in ('altitude_m', 'ias_mps', 'normal_g'):
            limits = _limits(rule, key)
            if limits is not None:
                leg_states[i][key] = {'range': list(limits), 'status': 'UNKNOWN',
                                       'checked_samples': 0, 'missing_samples': 0, 'violations': 0,
                                       'first_violation': None, 'observed_min': None, 'observed_max': None}

    session_dir = Path(session_dir)
    path = session_dir / 'telemetry.jsonl'
    if not path.is_file():
        raise FileNotFoundError(path)
    track = []
    invalid = 0
    with path.open(encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
                packet = entry.get('packet', entry)
                state = AircraftState.from_packet(packet)
            except (ValueError, KeyError, TypeError, TelemetryValidationError):
                invalid += 1
                continue
            track.append((state, _position(packet)))

    # Analyze closest approaches separately from ordered pass/fail decisions.
    # Distances are computed over consecutive recorded positions in DCS local XY.
    closest = [None for _ in wps]
    for i, (state, xy) in enumerate(track):
        if xy is None:
            continue
        previous = track[i - 1] if i else None
        use_segment = (previous is not None and previous[1] is not None
                       and 0 < state.model_time_s - previous[0].model_time_s <= 5.0)
        a = previous[1] if use_segment else xy
        for j, waypoint in enumerate(wps):
            distance, t = _segment_closest(a, xy, waypoint['xy'])
            if closest[j] is not None and distance >= closest[j]['distance_m']:
                continue
            # Time and telemetry are interpolated on the closest track segment.
            before = previous[0] if use_segment else state
            def interpolated(field):
                start, end = getattr(before, field), getattr(state, field)
                return (start + (end - start) * t) if start is not None and end is not None else None
            closest[j] = {
                'distance_m': round(distance, 3),
                'model_time_s': round(before.model_time_s +
                    (state.model_time_s - before.model_time_s) * t, 3),
                'speed_mps': interpolated('indicated_airspeed_mps'),
                'altitude_m': interpolated('altitude_asl_m'),
                'normal_g': interpolated('normal_g'),
                'measurement': 'interpolated' if use_segment else 'sample',
            }

    achieved = []
    target_idx = 0
    out_of_order = []
    usable = 0
    prev_xy = None
    for state, xy in track:
        if xy is None:
            prev_xy = None
            continue
        usable += 1
        a = prev_xy if prev_xy is not None else xy
        b = xy
        # All waypoints intersected during the sample-to-sample movement, ordered
        # by track progress. Future hits preceding the expected waypoint flag a skip.
        hits = []
        for j in range(target_idx, len(wps)):
            dist, t = _segment_closest(a, b, wps[j]['xy'])
            if dist <= radius_m:
                hits.append((t, j, dist))
        hits.sort(key=lambda hit: (hit[0], hit[1]))
        for t, j, dist in hits:
            if j < target_idx:
                continue
            if j > target_idx:
                if j not in out_of_order:
                    out_of_order.append(j)
                continue
            achieved.append({'index': j, 'name': wps[j]['name'], 'sequence': state.sequence,
                             'model_time_s': state.model_time_s, 'distance_m': round(dist, 2)})
            target_idx += 1
        # Evaluate rules for the leg currently being flown, after starting WP0
        # and before finishing the last waypoint.
        active_leg = target_idx - 1
        if 0 <= active_leg < legs:
            out = leg_states[active_leg]
            out['checked_samples'] += 1
            for key, field in (('altitude_m', state.altitude_asl_m), ('ias_mps', state.indicated_airspeed_mps), ('normal_g', state.normal_g)):
                spec = out[key]
                if spec is None:
                    continue
                if field is None:
                    spec['missing_samples'] += 1
                else:
                    spec['checked_samples'] += 1
                    spec['observed_min'] = field if spec['observed_min'] is None else min(spec['observed_min'], field)
                    spec['observed_max'] = field if spec['observed_max'] is None else max(spec['observed_max'], field)
                    if not spec['range'][0] <= field <= spec['range'][1]:
                        spec['violations'] += 1
                        if spec['first_violation'] is None:
                            spec['first_violation'] = {'sequence': state.sequence, 'model_time_s': state.model_time_s,
                                                       'value': field}
        prev_xy = xy

    for leg in leg_states:
        for key in ('altitude_m', 'ias_mps', 'normal_g'):
            spec = leg[key]
            if spec is not None:
                spec['status'] = 'FAIL' if spec['violations'] else ('PASS' if spec['checked_samples'] else 'UNKNOWN')
    if usable == 0:
        route_status = 'UNKNOWN'
    elif target_idx == len(wps) and not out_of_order:
        route_status = 'PASS'
    else:
        route_status = 'FAIL' if out_of_order else 'INCOMPLETE'
    waypoint_diagnostics = []
    for j, wp in enumerate(wps):
        raw = raw_wps[j]
        observed = closest[j]
        planned_speed = raw.get('speed_mps')
        planned_altitude = raw.get('altitude_m')
        target_speed = (float(planned_speed) if type(planned_speed) in (float, int)
                        and math.isfinite(planned_speed) else None)
        target_altitude = (float(planned_altitude) if type(planned_altitude) in (float, int)
                           and math.isfinite(planned_altitude) else None)
        attained = any(item['index'] == j for item in achieved)
        def delta(actual, target):
            return round(actual - target, 3) if actual is not None and target is not None else None
        # A G-force limit is only a criterion when explicitly configured for the
        # incoming segment (first waypoint uses the first outgoing segment).
        leg_index = min(max(j - 1, 0), legs - 1) if legs else None
        g_limits = (_limits(leg_rules[leg_index], 'normal_g') if leg_index is not None else None)
        g_measured = observed['normal_g'] if observed else None
        g_exceedance = (max(g_limits[0] - g_measured, 0, g_measured - g_limits[1])
                        if g_limits is not None and g_measured is not None else None)
        waypoint_diagnostics.append({
            'index': j, 'name': wp['name'], 'reached_in_order': attained,
            'closest_distance_m': observed['distance_m'] if observed else None,
            'allowed_radius_m': radius_m,
            'distance_margin_m': round(observed['distance_m'] - radius_m, 3) if observed else None,
            'closest_time_s': observed['model_time_s'] if observed else None,
            'closest_measurement': observed['measurement'] if observed else None,
            'planned_speed_mps': target_speed,
            'actual_speed_mps': observed['speed_mps'] if observed else None,
            'speed_delta_mps': delta(observed['speed_mps'], target_speed) if observed else None,
            'planned_altitude_m': target_altitude,
            'actual_altitude_m': observed['altitude_m'] if observed else None,
            'altitude_delta_m': delta(observed['altitude_m'], target_altitude) if observed else None,
            'actual_normal_g': g_measured,
            'normal_g_limits': list(g_limits) if g_limits is not None else None,
            'normal_g_exceedance': round(g_exceedance, 3) if g_exceedance is not None else None,
        })
    distances = [wp['closest_distance_m'] for wp in waypoint_diagnostics
                 if wp['closest_distance_m'] is not None]
    distance_statistics = {
        'evaluated_waypoints': len(distances),
        'mean_closest_distance_m': round(sum(distances) / len(distances), 3) if distances else None,
        'max_closest_distance_m': max(distances) if distances else None,
    }
    statuses = [route_status] + [leg[key]['status'] for leg in leg_states for key in ('altitude_m','ias_mps','normal_g') if leg[key] is not None]
    overall = 'FAIL' if 'FAIL' in statuses else ('PASS' if all(v == 'PASS' for v in statuses) else 'UNKNOWN')
    return {'format': 'scaf.navigation.v1', 'session_dir': str(session_dir.resolve()),
            'mission': plan.get('source_miz'), 'theatre': plan.get('theatre'), 'group': group['name'],
            'radius_m': radius_m, 'waypoints': len(wps), 'reached': achieved,
            'missed': [{'index': i, 'name': wps[i]['name']} for i in range(target_idx, len(wps))],
            'out_of_order': out_of_order, 'position_samples': usable, 'invalid_samples': invalid,
            'route_status': route_status, 'segments': leg_states, 'overall': overall,
            'waypoint_diagnostics': waypoint_diagnostics,
            'distance_statistics': distance_statistics}
