"""Generate an offline PDF flight report from a SCAF telemetry session.

Run from repository root:
  python -m plugins.flight_report.python.src.generate_report data/sessions/SESSION_ID
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from contextlib import contextmanager
import os
import time
import uuid
from xml.sax.saxutils import escape


def nombre_fr(value, precision=1, signe=False):
    """Présentation numérique française, sans modifier les données JSON."""
    texte = f'{value:+,.{precision}f}' if signe else f'{value:,.{precision}f}'
    return texte.replace(',', '\u00a0').replace('.', ',')


def finite_number(value):
    """Return float for finite numeric telemetry values, otherwise None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def get_nested(obj, *keys):
    for key in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def read_session(session_dir: Path):
    telemetry_file = session_dir / 'telemetry.jsonl'
    if not telemetry_file.is_file():
        raise FileNotFoundError(f'Missing {telemetry_file}')
    meta_file = session_dir / 'metadata.json'
    meta = json.loads(meta_file.read_text(encoding='utf-8')) if meta_file.exists() else {}
    rows = []
    errors = []
    for line_number, line in enumerate(telemetry_file.read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            packet = obj.get('packet', obj)
            if not isinstance(packet, dict) or packet.get('protocol') != 'scaf.telemetry' or packet.get('version') != 1 or packet.get('type') != 'aircraft.state':
                raise ValueError('unsupported telemetry packet')
            timestamp = finite_number(packet.get('timestamp'))
            if timestamp is None:
                raise ValueError('missing/invalid timestamp')
            data = packet.get('data')
            if not isinstance(data, dict):
                raise ValueError('missing data')
            rows.append({
                'time_s': timestamp,
                'sequence': packet.get('sequence'),
                'received_at_utc': obj.get('received_at_utc'),
                'aircraft_type': get_nested(packet, 'aircraft', 'type'),
                'speed_mps': finite_number(data.get('speed_mps')),
                'altitude_m': finite_number(data.get('altitude_m')),
                'fuel_internal_kg': finite_number(data.get('fuel_internal_kg')),
                'fuel_external_kg': finite_number(data.get('fuel_external_kg')),
                'normal_g': finite_number(get_nested(data, 'acceleration_g', 'y')),
                'lat_deg': finite_number(get_nested(data, 'position', 'lat_deg')),
                'lon_deg': finite_number(get_nested(data, 'position', 'lon_deg')),
            })
        except (json.JSONDecodeError, ValueError) as exc:
            errors.append(f'line {line_number}: {exc}')
    if not rows:
        raise ValueError('No valid aircraft.state records in telemetry.jsonl')
    # Preserve input order for sequence loss detection; use chronological sort for plotting.
    sequences = [r['sequence'] for r in rows if type(r['sequence']) is int]
    sequence_gaps = sum(max(0, b - a - 1) for a, b in zip(sequences, sequences[1:]) if b > a)
    sequence_duplicates = sum(b == a for a, b in zip(sequences, sequences[1:]))
    nonmonotonic_time = sum(b['time_s'] < a['time_s'] for a, b in zip(rows, rows[1:]))
    rows.sort(key=lambda r: r['time_s'])
    return meta, rows, {'invalid_lines': len(errors), 'invalid_line_examples': errors[:5],
                        'sequence_gaps': sequence_gaps, 'sequence_duplicates': sequence_duplicates,
                        'time_resets': nonmonotonic_time}


def haversine_km(a, b):
    lat1, lon1 = a
    lat2, lon2 = b
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    x = math.sin(dlat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon/2)**2
    return 6371.0088 * (2 * math.atan2(math.sqrt(x), math.sqrt(max(0, 1-x))))


def summarize(meta, rows, quality):
    def numeric(name):
        return [r[name] for r in rows if r[name] is not None]
    speeds, alts, gs = numeric('speed_mps'), numeric('altitude_m'), numeric('normal_g')
    fuel = [(r['time_s'], r['fuel_internal_kg'], r['fuel_external_kg']) for r in rows if r['fuel_internal_kg'] is not None]
    fuel_start = fuel[0][1] if fuel else None
    fuel_end = fuel[-1][1] if fuel else None
    # Ignore abrupt position changes and invalid coord pairs; total distance is an estimate.
    track = [(r['time_s'], r['lat_deg'], r['lon_deg']) for r in rows if r['lat_deg'] is not None and r['lon_deg'] is not None and -90 <= r['lat_deg'] <= 90 and -180 <= r['lon_deg'] <= 180]
    distance_km = 0.0
    dropped_segments = 0
    for a, b in zip(track, track[1:]):
        dt = b[0] - a[0]
        d = haversine_km((a[1], a[2]), (b[1], b[2]))
        if 0 < dt <= 5 and d / (dt / 3600) <= 1800:
            distance_km += d
        else:
            dropped_segments += 1
    duration = max(0, rows[-1]['time_s'] - rows[0]['time_s'])
    def exposure(predicate):
        total = 0.0
        for a, b in zip(rows, rows[1:]):
            dt = b['time_s'] - a['time_s']
            if 0 < dt <= 1 and a['normal_g'] is not None and predicate(a['normal_g']):
                total += dt
        return round(total, 2)
    summary = {
        'session_id': meta.get('session_id', 'unknown'),
        'aircraft_type': meta.get('aircraft_type') or rows[0]['aircraft_type'] or 'inconnu',
        'record_count': len(rows), 'duration_s': round(duration, 2),
        'started_at_utc': meta.get('started_at_utc') or rows[0]['received_at_utc'],
        'completed': bool(meta.get('completed', False)),
        'min_speed_kmh': min(speeds)*3.6 if speeds else None,
        'max_speed_kmh': max(speeds)*3.6 if speeds else None,
        'mean_speed_kmh': mean(speeds)*3.6 if speeds else None,
        'min_altitude_m': min(alts) if alts else None,
        'max_altitude_m': max(alts) if alts else None,
        'min_normal_g': min(gs) if gs else None,
        'max_normal_g': max(gs) if gs else None,
        'time_over_3g_s': exposure(lambda g: g > 3),
        'time_under_0g_s': exposure(lambda g: g < 0),
        'fuel_start_kg': fuel_start, 'fuel_end_kg': fuel_end,
        'fuel_used_kg': max(0, fuel_start - fuel_end) if fuel_start is not None and fuel_end is not None else None,
        'track_distance_estimate_km': round(distance_km, 3) if len(track) > 1 else None,
        'track_points': len(track), 'track_skipped_segments': dropped_segments,
        'data_quality': quality,
    }
    return summary


def save_csv(rows, path):
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def draw_charts(rows, out_dir):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    charts = []
    series = [
        ('Vitesse indiquée', 'speed_mps', 'km/h', 3.6, 'speed.png'),
        ('Altitude', 'altitude_m', 'm', 1.0, 'altitude.png'),
        ('Carburant interne', 'fuel_internal_kg', 'kg', 1.0, 'fuel.png'),
        ('Facteur de charge normal', 'normal_g', 'g', 1.0, 'g_force.png'),
    ]
    for title, field, unit, factor, filename in series:
        pts = [(r['time_s'] - rows[0]['time_s'], r[field] * factor) for r in rows if r[field] is not None]
        if not pts:
            continue
        fig, ax = plt.subplots(figsize=(9, 3.3))
        ax.plot(*zip(*pts), linewidth=1.7)
        ax.set(title=title, xlabel='Temps de simulation (s)', ylabel=unit)
        ax.grid(alpha=0.25)
        if field == 'normal_g':
            ax.axhline(0, linestyle='--', linewidth=0.8, color='gray')
        fig.tight_layout()
        fp = out_dir / filename
        fig.savefig(fp, dpi=170)
        plt.close(fig)
        charts.append((title, fp))

    track = [(r['lat_deg'], r['lon_deg']) for r in rows if r['lat_deg'] is not None and r['lon_deg'] is not None and -90 <= r['lat_deg'] <= 90 and -180 <= r['lon_deg'] <= 180]
    if len(track) >= 2:
        lats, lons = zip(*track)
        fig, ax = plt.subplots(figsize=(9, 4.2))
        ax.plot(lons, lats, linewidth=1.4)
        ax.scatter([lons[0]], [lats[0]], label='Départ', marker='o', s=65)
        ax.scatter([lons[-1]], [lats[-1]], label='Arrivée', marker='X', s=65)
        ax.set(xlabel='Longitude (degrés)', ylabel='Latitude (degrés)', title='Trajectoire au sol (coordonnées géographiques)')
        ax.grid(alpha=0.25)
        ax.legend()
        # Approximate equal physical scales near current latitude.
        ax.set_aspect(1.0 / max(0.1, math.cos(math.radians(mean(lats)))), adjustable='datalim')
        fig.tight_layout()
        fp = out_dir / 'track.png'
        fig.savefig(fp, dpi=170)
        plt.close(fig)
        charts.append(('Trajectoire au sol', fp))
    return charts


def load_flight_plan(session_dir: Path):
    # Never infer flight-plan success from session completion alone.
    binding_path = session_dir / 'mission_binding.json'
    nav_path = session_dir / 'navigation_validation.json'
    if not binding_path.is_file() or not nav_path.is_file():
        return None
    try:
        binding = json.loads(binding_path.read_text(encoding='utf-8'))
        nav = json.loads(nav_path.read_text(encoding='utf-8'))
        if (binding.get('status') != 'MATCHED'
            or nav.get('format') != 'scaf.navigation.v1'
            or binding.get('group') != nav.get('group')
            or not isinstance(binding.get('miz'), str)
            or not isinstance(nav.get('mission'), str)
            or Path(binding['miz']).resolve() != Path(nav['mission']).resolve()):
            return None
        if not isinstance(nav.get('waypoint_diagnostics'), list):
            return None  # Older reports have no measurable deviation data.
        route = nav.get('route_status')
        overall = nav.get('overall')
        if route in ('FAIL', 'INCOMPLETE') or overall == 'FAIL':
            verdict = False
        elif route == 'UNKNOWN' or overall == 'UNKNOWN':
            verdict = None
        elif route == 'PASS' and overall == 'PASS':
            verdict = True
        else:
            verdict = None
        return {'verdict': verdict, 'route_status': route, 'overall': overall,
                'group': nav.get('group'), 'waypoints': nav['waypoint_diagnostics'],
                'statistics': nav.get('distance_statistics', {}),
                'segments': nav.get('segments', [])}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


@contextmanager
def report_lock(report_dir: Path, timeout_s: float = 90.0):
    # Serialize concurrent Core and Mission Validator report generation processes.
    lock = report_dir / '.flight_report.lock'
    end = time.monotonic() + timeout_s
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            break
        except FileExistsError:
            if time.monotonic() >= end:
                raise TimeoutError(f'Timed out waiting for {lock}')
            time.sleep(0.1)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(str(os.getpid()))
        yield
    finally:
        lock.unlink(missing_ok=True)


def make_pdf(summary, charts, pdf_path):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name='SCAFTitle', parent=styles['Title'], fontName='Helvetica-Bold', fontSize=20, leading=24, textColor=colors.HexColor('#172033'), spaceAfter=10))
    styles.add(ParagraphStyle(name='SmallNote', parent=styles['Normal'], fontSize=8.5, leading=12, textColor=colors.HexColor('#556274')))
    doc = SimpleDocTemplate(str(pdf_path), pagesize=A4, rightMargin=1.65*cm, leftMargin=1.65*cm, topMargin=1.5*cm, bottomMargin=1.5*cm)
    story = [Paragraph('SCAF / RAPPORT DE VOL', styles['SCAFTitle']), Paragraph(f"Session : {summary['session_id']}", styles['Normal']), Spacer(1, 10)]
    def fmt(key, precision=2, suffix=''):
        val = summary.get(key)
        return 'Non disponible' if val is None else f'{nombre_fr(val, precision)}{suffix}'
    fields = [
        ('Avion', str(summary['aircraft_type'])),
        ('Début (UTC)', str(summary['started_at_utc'] or 'Inconnu')),
        ('Statut de la session', 'Terminée' if summary['completed'] else 'Non terminée / métadonnées non finalisées'),
        ('Durée du vol (simulation)', fmt('duration_s', 1, ' s')),
        ('Échantillons valides', str(summary['record_count'])),
        ('Vitesse indiquée min. / max.', fmt('min_speed_kmh', 1) + ' / ' + fmt('max_speed_kmh', 1) + ' km/h'),
        ('Altitude min. / max.', fmt('min_altitude_m', 0) + ' / ' + fmt('max_altitude_m', 0) + ' m'),
        ('Facteur G min. / max.', fmt('min_normal_g') + ' / ' + fmt('max_normal_g') + ' g'),
        ('Durée au-dessus de +3 G', fmt('time_over_3g_s', 2, ' s')),
        ('Durée en dessous de 0 G', fmt('time_under_0g_s', 2, ' s')),
        ('Carburant interne consommé', fmt('fuel_used_kg', 2, ' kg')),
        ('Distance au sol (estimation)', fmt('track_distance_estimate_km', 2, ' km')),
    ]
    table = Table([[Paragraph(a, styles['Normal']), Paragraph(b, styles['Normal'])] for a, b in fields], colWidths=[6.8*cm, 9.3*cm], hAlign='LEFT')
    table.setStyle(TableStyle([('ROWBACKGROUNDS', (0,0),(-1,-1),[colors.white,colors.HexColor('#F3F6FA')]), ('VALIGN',(0,0),(-1,-1),'MIDDLE'), ('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]))
    story += [table, Spacer(1, 12), Paragraph('Qualité des données', styles['Heading2'])]
    quality = summary['data_quality']
    story.append(Paragraph(
        f"Lignes invalides : {quality['invalid_lines']} | "
        f"Séquences manquantes : {quality['sequence_gaps']} | "
        f"Séquences dupliquées : {quality['sequence_duplicates']} | "
        f"Retours en arrière du temps : {quality['time_resets']} | "
        f"Segments de trajectoire ignorés : {summary['track_skipped_segments']}",
        styles['SmallNote']))
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        'Note : le facteur G correspond à la composante Y de l’accélération DCS ; '
        'une vérification au tableau de bord est recommandée. La vitesse indiquée '
        'est celle de l’aéronef. La trajectoire géographique, lorsqu’elle est '
        'disponible, est reconstituée sans fond cartographique. La distance parcourue '
        'est une estimation. Les mesures décrivent les données enregistrées et ne '
        'constituent pas une évaluation de sécurité aérienne.', styles['SmallNote']))
    story.append(Spacer(1, 12))
    plan = summary.get('flight_plan')
    if plan is not None:
        story.append(Paragraph('Analyse du plan de vol', styles['Heading2']))
        verdict = plan['verdict']
        label = ('Oui' if verdict is True else 'Non' if verdict is False
                 else 'Indéterminé (données insuffisantes)')
        story.append(Paragraph('Plan de vol réussi : ' + label, styles['Normal']))
        story.append(Paragraph('Groupe : ' + escape(str(plan.get('group') or 'Non disponible')),
                               styles['SmallNote']))
        def pretty(value, unit):
            return 'Non disponible' if value is None else f'{nombre_fr(value, signe=True)} {unit}'
        def plain(value, unit):
            return 'Non disponible' if value is None else f'{nombre_fr(value)} {unit}'
        # Each diagnosed waypoint has one line per measurable criterion.
        # Only explicit rules can produce a compliance verdict (route target
        # speed is not an IAS speed limit).
        def number(value, suffix='', signed=False):
            if value is None:
                return 'Non disponible'
            return f'{nombre_fr(value, signe=True)}{suffix}' if signed else f'{nombre_fr(value)}{suffix}'

        def section_table(rows, widths):
            table = Table([[Paragraph(escape(str(cell)), styles['SmallNote'])
                            for cell in row] for row in rows], colWidths=widths,
                          repeatRows=1, hAlign='LEFT')
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#DFE8F4')),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1),
                 [colors.white, colors.HexColor('#F4F7FA')]),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ('LEFTPADDING', (0, 0), (-1, -1), 5),
                ('RIGHTPADDING', (0, 0), (-1, -1), 5),
            ]))
            return table

        for item in plan['waypoints']:
            title = 'Point de passage : ' + escape(str(item.get('name') or '?'))
            story.append(Paragraph(title, styles['Heading3']))
            reached = item.get('reached_in_order')
            story.append(Paragraph('Passage dans l’ordre : ' + ('Oui' if reached else 'Non'),
                                   styles['SmallNote']))
            distance = item.get('closest_distance_m')
            radius = item.get('allowed_radius_m')
            margin = item.get('distance_margin_m')
            distance_status = ('Non évalué' if distance is None else
                               'Conforme' if distance <= radius and reached else
                               'Hors ordre' if distance <= radius else 'Hors rayon')
            rows = [['Critère', 'Consigne / limite', 'Mesure', 'Écart', 'Conclusion'],
                    ['Distance au point', '≤ ' + number(radius, ' m'),
                     number(distance, ' m'), number(margin, ' m', signed=True),
                     distance_status],
                    ['Vitesse IAS',
                     'Route : ' + number(item.get('planned_speed_mps'), ' m/s'),
                     number(item.get('actual_speed_mps'), ' m/s'),
                     number(item.get('speed_delta_mps'), ' m/s', signed=True),
                     'Indicatif*' if item.get('speed_delta_mps') is not None else 'Non évalué'],
                    ['Altitude', number(item.get('planned_altitude_m'), ' m'),
                     number(item.get('actual_altitude_m'), ' m'),
                     number(item.get('altitude_delta_m'), ' m', signed=True),
                     'Indicatif**' if item.get('altitude_delta_m') is not None else 'Non évalué']]
            g_limits = item.get('normal_g_limits')
            g_actual = item.get('actual_normal_g')
            g_extra = item.get('normal_g_exceedance')
            g_goal = (number(g_limits[0], ' g') + ' à ' + number(g_limits[1], ' g')
                      if g_limits else 'Aucune limite')
            g_status = ('Non évalué' if not g_limits or g_actual is None
                        else 'Conforme' if g_extra == 0 else 'Dépassement')
            rows.append(['Facteur de charge G', g_goal,
                         number(g_actual, ' g'),
                         number(g_extra, ' g') if g_limits else 'Sans objet',
                         g_status])
            story.append(section_table(rows, [3.05*cm, 3.75*cm, 2.85*cm, 3.0*cm, 3.45*cm]))
            story.append(Spacer(1, 9))

        stats = plan['statistics']
        story.append(Paragraph(
            'Distance minimale moyenne aux points : ' +
            number(stats.get('mean_closest_distance_m'), ' m') +
            ' | Plus grande distance minimale : ' +
            number(stats.get('max_closest_distance_m'), ' m') +
            f" | Points évalués : {stats.get('evaluated_waypoints', 0)}",
            styles['SmallNote']))
        story.append(Spacer(1, 6))
        story.append(Paragraph('Contrôles par segment', styles['Heading3']))
        for leg in plan.get('segments', []):
            rows = [['Critère', 'Intervalle autorisé', 'Mesures min. / max.',
                     'Dépassement max.', 'Résultat']]
            for key, label, unit in [('altitude_m', 'Altitude', ' m'),
                                     ('ias_mps', 'Vitesse IAS', ' m/s'),
                                     ('normal_g', 'Facteur G', ' g')]:
                rule = leg.get(key)
                if rule is None:
                    continue
                lo, hi = rule['range']
                actual_lo, actual_hi = rule.get('observed_min'), rule.get('observed_max')
                exceed = (max(0, lo - actual_lo, actual_hi - hi)
                          if actual_lo is not None and actual_hi is not None else None)
                rows.append([label, number(lo, unit) + ' à ' + number(hi, unit),
                             number(actual_lo, unit) + ' / ' + number(actual_hi, unit),
                             number(exceed, unit),
                             {'PASS':'Conforme','FAIL':'Non conforme','UNKNOWN':'Indéterminé'}.get(
                                 rule.get('status'), 'Indéterminé')])
            if len(rows) > 1:
                story.append(Paragraph('Segment : ' +
                    escape(str(leg.get('from', '?'))) + ' → ' +
                    escape(str(leg.get('to', '?'))), styles['SmallNote']))
                story.append(section_table(rows, [3.05*cm, 3.75*cm, 3.6*cm, 2.5*cm, 3.2*cm]))
                story.append(Spacer(1, 7))
        story.append(Paragraph(
            '* La vitesse de route déclarée dans DCS ne représente pas nécessairement '
            'la vitesse indiquée (IAS). Leur différence est informative, sans critère '
            'de réussite. ** La différence d’altitude au point est informative sans '
            'tolérance explicite. Pour les contrôles par segment, le dépassement vaut '
            'zéro à l’intérieur des bornes, ou l’écart positif à la borne violée. '
            'Les distances aux points proviennent de la trajectoire échantillonnée '
            'et sont des estimations.', styles['SmallNote']))
        story.append(Spacer(1, 12))

    for title, chart_file in charts:
        img = Image(str(chart_file))
        max_w, max_h = 16.4 * cm, 8.1 * cm
        s = min(max_w/img.imageWidth, max_h/img.imageHeight)
        img.drawWidth, img.drawHeight = img.imageWidth*s, img.imageHeight*s
        story.append(KeepTogether([Paragraph(title, styles['Heading2']), img, Spacer(1, 6)]))
    def page_footer(canvas, doc_):
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(colors.HexColor('#7A8492'))
        canvas.drawString(1.65*cm, 1.0*cm, 'SCAF - ENSC | Analyse expérimentale de vol')
        canvas.drawRightString(A4[0]-1.65*cm, 1.0*cm, f'Page {doc_.page}')
    doc.build(story, onFirstPage=page_footer, onLaterPages=page_footer)


def generate(session_dir: Path, output_dir: Path | None = None):
    meta, rows, quality = read_session(session_dir)
    summary = summarize(meta, rows, quality)
    out = output_dir or (session_dir / 'report')
    out.mkdir(parents=True, exist_ok=True)
    # Prevent a Core PDF from racing a refreshed Mission Validator PDF.
    with report_lock(out):
        # Read the verdict under the lock so the last writer sees current data.
        plan = load_flight_plan(session_dir)
        if plan is not None:
            summary['flight_plan'] = plan
        save_csv(rows, out / 'telemetry.csv')
        (out / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        charts = draw_charts(rows, out)
        pdf_path = out / 'flight_report.pdf'
        tmp_pdf = out / ('.flight_report.' + uuid.uuid4().hex + '.pdf')
        try:
            make_pdf(summary, charts, tmp_pdf)
            tmp_pdf.replace(pdf_path)
        finally:
            tmp_pdf.unlink(missing_ok=True)

    return pdf_path, summary


def main():
    ap = argparse.ArgumentParser(description='Génération hors ligne du rapport de vol SCAF')
    ap.add_argument('session_dir', type=Path, help='Dossier contenant telemetry.jsonl et metadata.json')
    ap.add_argument('--output-dir', type=Path, default=None, help='Dossier de sortie (par défaut : SESSION/report)')
    args = ap.parse_args()
    pdf_path, summary = generate(args.session_dir, args.output_dir)
    print(f'Rapport généré : {pdf_path} ({summary["record_count"]} échantillons, {summary["duration_s"]} s)')


if __name__ == '__main__':
    main()
