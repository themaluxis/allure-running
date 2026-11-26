#!/usr/bin/env python3
"""Normalise les exports Health Sync (FIT/TCX/GPX/KML/CSV) en activités JSON enrichies.

Principes : aucune valeur n'est inventée (les champs absents restent null) ; les
métriques dérivées (allure ajustée, dérive cardiaque, meilleurs efforts…) sont
calculées à pleine résolution ici, puis des flux sous-échantillonnés sont conservés
pour le dashboard. Les champs historiques (date_debut, distance_metres, splits_km…)
sont préservés pour report.py et l'agent.
"""
import bisect, csv, hashlib, json, math, os, pickle, statistics, sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from fitparse import FitFile
import gpxpy

ROOT = Path(__file__).resolve().parent.parent
RAW = Path(os.environ.get('RAW_DIR') or ROOT / 'data/raw')
OUT = Path(os.environ.get('ACTIVITIES_DIR') or ROOT / 'data/activities')
STATE = Path(os.environ.get('STATE_DIR') or ROOT / 'state')
ATHLETE_FILE = Path(os.environ.get('ATHLETE_FILE') or ROOT / 'athlete.json')

SUPPORTED = {'.fit': 0, '.tcx': 1, '.gpx': 2, '.kml': 3, '.csv': 4}
PRIORITY = {'fit': 0, 'tcx': 1, 'gpx': 2, 'kml': 3, 'csv': 4}
RUN_TYPES = {'running', 'run', 'trail', 'trail_running', 'treadmill', 'treadmill_running', 'virtual_run',
             'jogging', 'course_à_pied', 'course', 'course_sur_tapis', 'trail_running', 'generic'}
STREAM_POINTS = 420           # points max conservés par flux pour le dashboard
ELEV_THRESHOLD_M = 3.0        # bande morte pour le cumul de dénivelé
GRADE_WINDOW_M = 40.0         # fenêtre de calcul de la pente
BEST_EFFORTS = [(400, '400 m'), (1000, '1 km'), (1609.344, '1 mile'), (2000, '2 km'), (3000, '3 km'),
                (5000, '5 km'), (10000, '10 km'), (15000, '15 km'), (21097.5, 'Semi-marathon'), (42195, 'Marathon')]
SEMI = 180.0 / 2 ** 31
GPX_NUMERIC_TYPES = {'9': 'running'}  # <type>9</type> : course à pied dans les GPX de Strava et de Samsung Health
WALK_CAD = 140.0              # pas/min : en dessous (et lent), on considère que c'est de la marche
WALK_SPD = 2.2                # m/s (~7:35 /km)
USER_DIR = STATE / 'user'     # réglages saisis dans le dashboard (profil.json, annotations.json, programme.json)
# Cache de lecture : relire un FIT avec fitparse coûte jusqu'à ~5 s sur le Pi et tous les fichiers étaient relus à chaque
# mise à jour. On garde le résultat brut des lecteurs (avant analyse) par empreinte du fichier ; la clé inclut le code de
# parse.py, donc toute modification du parseur invalide le cache. L'analyse, elle, est toujours refaite (profil athlète).
READ_CACHE = STATE / 'cache' / 'read'
CODE_FP = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]


# ----------------------------------------------------------------------------- utilitaires
def iso(x):
    if not x:
        return None
    if isinstance(x, str):
        try:
            x = datetime.fromisoformat(x.replace('Z', '+00:00'))
        except ValueError:
            return None
    if x.tzinfo is None:
        x = x.replace(tzinfo=timezone.utc)
    return x.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def parse_dt(x):
    if x is None:
        return None
    if isinstance(x, datetime):
        return x if x.tzinfo else x.replace(tzinfo=timezone.utc)
    try:
        d = datetime.fromisoformat(str(x).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def num(x):
    try:
        if x is None:
            return None
        f = float(x)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def r1(x, n=1):
    return None if x is None else round(x, n)


def norm_type(x):
    return str(x or 'unknown').strip().lower().replace(' ', '_').replace('-', '_')


def is_run_type(kind):
    t = norm_type(kind)
    return t in RUN_TYPES or 'trail' in t or 'treadmill' in t or 'run' in t or 'course' in t


def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def haversine(lat1, lon1, lat2, lon2):
    la1, lo1, la2, lo2 = map(math.radians, (lat1, lon1, lat2, lon2))
    z = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371000 * 2 * math.atan2(math.sqrt(z), math.sqrt(1 - z))


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def median_filter(xs, w=7):
    if len(xs) < w:
        return list(xs)
    h = w // 2
    out = []
    for i in range(len(xs)):
        a = max(0, i - h); b = min(len(xs), i + h + 1)
        out.append(statistics.median(xs[a:b]))
    return out


def moving_avg(xs, w=7):
    if len(xs) < w:
        return list(xs)
    h = w // 2
    out = []
    acc = 0.0; q = []
    for i in range(len(xs)):
        a = max(0, i - h); b = min(len(xs), i + h + 1)
        out.append(sum(xs[a:b]) / (b - a))
    return out


def minetti_factor(grade):
    """Coût énergétique relatif de la course en pente (Minetti et al. 2002), 1.0 sur le plat."""
    i = max(-0.30, min(0.30, grade))
    c = 155.4 * i ** 5 - 30.4 * i ** 4 - 43.3 * i ** 3 + 46.3 * i ** 2 + 19.5 * i + 3.6
    return max(0.5, c / 3.6)


# ----------------------------------------------------------------------------- lecture des formats
def new_rec(t=None, d=None, lat=None, lon=None, ele=None, hr=None, cad=None, spd=None, pwr=None, temp=None):
    return {'t': t, 'd': d, 'lat': lat, 'lon': lon, 'ele': ele, 'hr': hr, 'cad': cad, 'spd': spd, 'pwr': pwr, 'temp': temp}


def fit_read(p):
    f = FitFile(str(p)); f.parse()
    sess = next(iter(f.get_messages('session')), None)
    if sess is None:
        raise ValueError('FIT sans session')
    sv = {x.name: x.value for x in sess}
    fid = next(iter(f.get_messages('file_id')), None)
    fv = {x.name: x.value for x in fid} if fid is not None else {}
    sport = norm_type(sv.get('sport')); sub = norm_type(sv.get('sub_sport'))
    kind = sport if sport not in ('unknown', 'generic', 'none') else sub
    if sport in ('running', 'run') and sub in ('trail', 'trail_running'):
        kind = 'trail_running'
    elif sport in ('running', 'run') and sub in ('treadmill', 'treadmill_running', 'indoor_running'):
        kind = 'treadmill_running'
    meta = {
        'sport': kind, 'sport_brut': f'{sport}/{sub}', 'start': parse_dt(sv.get('start_time')),
        'elapsed': num(sv.get('total_elapsed_time')), 'timer': num(sv.get('total_timer_time')),
        'distance': num(sv.get('total_distance')), 'calories': num(sv.get('total_calories')),
        'avg_speed': num(sv.get('enhanced_avg_speed') or sv.get('avg_speed')),
        'max_speed': num(sv.get('enhanced_max_speed') or sv.get('max_speed')),
        'avg_hr': num(sv.get('avg_heart_rate')), 'max_hr': num(sv.get('max_heart_rate')),
        'avg_cad': num(sv.get('avg_running_cadence') or sv.get('avg_cadence')),
        'max_cad': num(sv.get('max_running_cadence') or sv.get('max_cadence')),
        'ascent': num(sv.get('total_ascent')), 'descent': num(sv.get('total_descent')),
        'avg_temp': num(sv.get('avg_temperature')),
        'device': ' '.join(str(fv[k]) for k in ('manufacturer', 'product_name', 'garmin_product') if fv.get(k)) or None,
        'training_effect': num(sv.get('total_training_effect')),
        'avg_power': num(sv.get('avg_power')), 'stride': num(sv.get('avg_step_length')),
        'vertical_oscillation': num(sv.get('avg_vertical_oscillation')), 'stance_time': num(sv.get('avg_stance_time')),
    }
    if meta['stride'] and meta['stride'] > 10:  # mm -> m
        meta['stride'] /= 1000.0
    recs = []
    for m in f.get_messages('record'):
        d = {x.name: x.value for x in m}
        lat = d.get('position_lat'); lon = d.get('position_long')
        recs.append(new_rec(
            t=parse_dt(d.get('timestamp')), d=num(d.get('distance')),
            lat=lat * SEMI if isinstance(lat, (int, float)) else None, lon=lon * SEMI if isinstance(lon, (int, float)) else None,
            ele=num(d.get('enhanced_altitude') if d.get('enhanced_altitude') is not None else d.get('altitude')),
            hr=num(d.get('heart_rate')), cad=num(d.get('cadence')),
            spd=num(d.get('enhanced_speed') if d.get('enhanced_speed') is not None else d.get('speed')),
            pwr=num(d.get('power')), temp=num(d.get('temperature'))))
        if recs[-1]['cad'] is not None and d.get('fractional_cadence'):
            recs[-1]['cad'] += num(d.get('fractional_cadence')) or 0
    laps = []
    for i, m in enumerate(f.get_messages('lap')):
        d = {x.name: x.value for x in m}
        laps.append({'index': i + 1, 'start': parse_dt(d.get('start_time')), 'duration': num(d.get('total_timer_time') or d.get('total_elapsed_time')),
                     'distance': num(d.get('total_distance')), 'avg_hr': num(d.get('avg_heart_rate')), 'max_hr': num(d.get('max_heart_rate')),
                     'avg_cad': num(d.get('avg_running_cadence') or d.get('avg_cadence')), 'trigger': norm_type(d.get('lap_trigger')) if d.get('lap_trigger') else None,
                     'avg_speed': num(d.get('enhanced_avg_speed') or d.get('avg_speed'))})
    return {'fmt': 'fit', 'meta': meta, 'recs': recs, 'laps': laps}


def _local(tag):
    return tag.split('}', 1)[-1].lower()


def _find_ext(elem, name):
    """Cherche récursivement une valeur d'extension par nom local (speed, runcadence, hr, cad…)."""
    for e in elem.iter():
        if _local(e.tag) == name and (e.text or '').strip():
            return num(e.text)
    return None


def tcx_read(p):
    root = ET.parse(p).getroot(); ns = {'t': 'http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2'}
    acts = root.findall('.//t:Activity', ns)
    if not acts:
        raise ValueError('TCX sans activité')
    a = acts[0]
    kind = norm_type(a.get('Sport', 'unknown'))
    recs = []; laps = []; total_time = 0.0; total_dist = 0.0; calories = 0.0; has_cal = False
    hr_avgs = []; hr_max = None
    for li, lap in enumerate(a.findall('t:Lap', ns)):
        dur = num(lap.findtext('t:TotalTimeSeconds', namespaces=ns)); dist = num(lap.findtext('t:DistanceMeters', namespaces=ns))
        cal = num(lap.findtext('t:Calories', namespaces=ns))
        if cal is not None:
            calories += cal; has_cal = True
        avg = num(lap.findtext('t:AverageHeartRateBpm/t:Value', namespaces=ns)); mx = num(lap.findtext('t:MaximumHeartRateBpm/t:Value', namespaces=ns))
        if avg is not None:
            hr_avgs.append((avg, dur or 0))
        if mx is not None:
            hr_max = max(hr_max or 0, mx)
        total_time += dur or 0; total_dist += dist or 0
        laps.append({'index': li + 1, 'start': parse_dt(lap.get('StartTime')), 'duration': dur, 'distance': dist, 'avg_hr': avg, 'max_hr': mx,
                     'avg_cad': num(lap.findtext('t:Cadence', namespaces=ns)), 'trigger': norm_type(lap.findtext('t:TriggerMethod', namespaces=ns) or '') or None, 'avg_speed': None})
        for tp in lap.findall('.//t:Trackpoint', ns):
            pos = tp.find('t:Position', ns)
            lat = num(pos.findtext('t:LatitudeDegrees', namespaces=ns)) if pos is not None else None
            lon = num(pos.findtext('t:LongitudeDegrees', namespaces=ns)) if pos is not None else None
            ext = tp.find('t:Extensions', ns)
            recs.append(new_rec(t=parse_dt(tp.findtext('t:Time', namespaces=ns)), d=num(tp.findtext('t:DistanceMeters', namespaces=ns)),
                                lat=lat, lon=lon, ele=num(tp.findtext('t:AltitudeMeters', namespaces=ns)),
                                hr=num(tp.findtext('t:HeartRateBpm/t:Value', namespaces=ns)),
                                cad=num(tp.findtext('t:Cadence', namespaces=ns)) or (_find_ext(ext, 'runcadence') if ext is not None else None),
                                spd=_find_ext(ext, 'speed') if ext is not None else None))
    meta = {'sport': kind, 'sport_brut': a.get('Sport'), 'start': parse_dt(a.findtext('t:Id', namespaces=ns)), 'elapsed': None,
            'timer': total_time or None, 'distance': total_dist or None, 'calories': calories if has_cal else None,
            'avg_speed': None, 'max_speed': None,
            'avg_hr': (sum(v * w for v, w in hr_avgs) / sum(w for _, w in hr_avgs)) if hr_avgs and sum(w for _, w in hr_avgs) else (mean([v for v, _ in hr_avgs]) if hr_avgs else None),
            'max_hr': hr_max, 'avg_cad': None, 'max_cad': None, 'ascent': None, 'descent': None, 'avg_temp': None,
            'device': (a.findtext('t:Creator/t:Name', namespaces=ns) or '').strip() or None}
    return {'fmt': 'tcx', 'meta': meta, 'recs': recs, 'laps': laps}


def gpx_read(p):
    with p.open(encoding='utf-8', errors='replace') as fh:
        g = gpxpy.parse(fh)
    recs = []; kind = 'unknown'; raw_kind = None; name = None
    for tr in g.tracks:
        if tr.type:
            raw_kind = norm_type(tr.type)
            kind = GPX_NUMERIC_TYPES.get(raw_kind, 'unknown') if raw_kind.isdecimal() else raw_kind
        name = name or tr.name
        for seg in tr.segments:
            for x in seg.points:
                hr = cad = None
                for ext in (x.extensions or []):
                    hr = hr if hr is not None else _find_ext(ext, 'hr')
                    cad = cad if cad is not None else _find_ext(ext, 'cad')
                recs.append(new_rec(t=parse_dt(x.time), lat=x.latitude, lon=x.longitude, ele=num(x.elevation), hr=hr, cad=cad))
    for rte in g.routes:
        for x in rte.points:
            recs.append(new_rec(t=parse_dt(x.time), lat=x.latitude, lon=x.longitude, ele=num(x.elevation)))
    meta = {'sport': kind, 'sport_brut': raw_kind or kind, 'start': None, 'elapsed': None, 'timer': None, 'distance': None, 'calories': None,
            'avg_speed': None, 'max_speed': None, 'avg_hr': None, 'max_hr': None, 'avg_cad': None, 'max_cad': None,
            'ascent': None, 'descent': None, 'avg_temp': None, 'device': g.creator or None, 'name': name}
    return {'fmt': 'gpx', 'meta': meta, 'recs': recs, 'laps': []}


def kml_read(p):
    root = ET.parse(p).getroot(); ns = {'k': 'http://www.opengis.net/kml/2.2'}
    recs = []
    for c in root.findall('.//k:coordinates', ns):
        for v in (c.text or '').split():
            bits = v.split(',')
            if len(bits) >= 2:
                recs.append(new_rec(lat=float(bits[1]), lon=float(bits[0]), ele=float(bits[2]) if len(bits) > 2 else None))
    meta = {'sport': 'unknown', 'sport_brut': None, 'start': None, 'elapsed': None, 'timer': None, 'distance': None, 'calories': None,
            'avg_speed': None, 'max_speed': None, 'avg_hr': None, 'max_hr': None, 'avg_cad': None, 'max_cad': None,
            'ascent': None, 'descent': None, 'avg_temp': None, 'device': None}
    return {'fmt': 'kml', 'meta': meta, 'recs': recs, 'laps': []}


def csv_read(p):
    with p.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError('CSV vide/non reconnu')

    def get(d, *ks):
        low = {str(k).lower().replace(' ', '_'): v for k, v in d.items()}
        return next((low[k] for k in ks if k in low and low[k] not in (None, '')), None)
    r = rows[0]
    start = parse_dt(get(r, 'start_time', 'start_date', 'date', 'timestamp'))
    kind = norm_type(get(r, 'activity_type', 'type', 'sport') or 'unknown')
    distance = num(get(r, 'distance_m', 'distance_meters', 'distance'))
    if distance and distance < 300:
        distance *= 1000
    duration = num(get(r, 'duration_seconds', 'moving_time_seconds', 'duration'))
    if duration and duration > 36000:
        duration /= 1000
    hrs = [num(get(x, 'heart_rate', 'hr', 'heartrate')) for x in rows]; hrs = [x for x in hrs if x is not None]
    cad = [num(get(x, 'cadence', 'running_cadence')) for x in rows]; cad = [x for x in cad if x is not None]
    meta = {'sport': kind, 'sport_brut': kind, 'start': start, 'elapsed': None, 'timer': duration, 'distance': distance,
            'calories': num(get(r, 'calories', 'calorie', 'kcal')), 'avg_speed': None, 'max_speed': None,
            'avg_hr': mean(hrs), 'max_hr': max(hrs) if hrs else None, 'avg_cad': mean(cad), 'max_cad': None,
            'ascent': num(get(r, 'altitude_gain', 'elevation_gain', 'ascent')), 'descent': num(get(r, 'altitude_loss', 'elevation_loss', 'descent')),
            'avg_temp': None, 'device': None}
    return {'fmt': 'csv', 'meta': meta, 'recs': [], 'laps': []}


READERS = {'.fit': fit_read, '.tcx': tcx_read, '.gpx': gpx_read, '.kml': kml_read, '.csv': csv_read}


def garmin_type(p, raw):
    """Exports TCX de garmin_sync.py : le type réel (walking, hiking…) est dans garmin-<id>.json, le TCX dit juste « Other ».
    Appliqué hors cache (après lecture ou chargement), pour qu'un fichier de type ajouté après coup soit pris en compte."""
    side = p.with_suffix('.json')
    if raw.get('fmt') == 'tcx' and raw['meta'].get('sport') in ('other', 'unknown', 'generic') and side.is_file():
        try:
            key = norm_type(json.loads(side.read_text(encoding='utf-8')).get('typeKey') or '')
        except (OSError, ValueError, AttributeError):
            key = ''
        if key:
            raw['meta']['sport'] = key
    return raw


def read_cached(p, h):
    """READERS[...] avec cache disque. Renvoie toujours un objet neuf : analyse() modifie les enregistrements."""
    c = READ_CACHE / f'{h}-{CODE_FP}.pkl'
    try:
        with c.open('rb') as f:
            return garmin_type(p, pickle.load(f))
    except FileNotFoundError:
        pass
    except Exception:  # noqa: BLE001 - cache illisible : on relit le fichier source
        c.unlink(missing_ok=True)
    raw = READERS[p.suffix.lower()](p)
    try:
        READ_CACHE.mkdir(parents=True, exist_ok=True)
        tmp = c.with_suffix('.tmp')
        with tmp.open('wb') as f:
            pickle.dump(raw, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, c)
    except Exception:  # noqa: BLE001 - cache non inscriptible : sans conséquence
        pass
    return garmin_type(p, raw)


# ----------------------------------------------------------------------------- analyse
def load_athlete():
    out = {}
    for path in (ATHLETE_FILE, USER_DIR / 'profil.json'):
        try:
            d = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(d, dict):
                out.update({k: v for k, v in d.items() if v is not None or k not in out})
        except (OSError, ValueError):
            pass
    return out


def hr_zone_bounds(athlete):
    """Bornes basses des zones 2 à 5 (bpm) selon la méthode configurée ; None si impossible.

    Même convention que le dashboard : Z1 = tout ce qui est sous la borne de Z2.
    """
    hmax = num(athlete.get('fc_max')); hrest = num(athlete.get('fc_repos')); lthr = num(athlete.get('fc_seuil'))
    method = (athlete.get('methode_zones') or 'fc_max').lower()
    if method == 'seuil' and lthr:
        return [lthr * f for f in (0.85, 0.90, 0.95, 1.00)]
    if method == 'karvonen' and hmax and hrest:
        return [hrest + (hmax - hrest) * f for f in (0.60, 0.70, 0.80, 0.90)]
    if hmax:
        return [hmax * f for f in (0.60, 0.70, 0.80, 0.90)]
    return None


def analyse(raw, path):
    meta = raw['meta']; fmt = raw['fmt']
    recs = [r for r in raw['recs'] if r['t'] is not None] if any(r['t'] for r in raw['recs']) else list(raw['recs'])
    recs.sort(key=lambda r: r['t'] or datetime.min.replace(tzinfo=timezone.utc))
    start = meta.get('start') or (recs[0]['t'] if recs and recs[0]['t'] else None)
    notes = []

    # --- distance cumulée : source, sinon GPS
    has_dist = sum(1 for r in recs if r['d'] is not None) > len(recs) * 0.5 if recs else False
    has_gps = sum(1 for r in recs if r['lat'] is not None and r['lon'] is not None) > len(recs) * 0.5 if recs else False
    if recs and not has_dist and has_gps:
        total = 0.0; prev = None
        for r in recs:
            if r['lat'] is None:
                r['d'] = total; continue
            if prev:
                total += haversine(prev[0], prev[1], r['lat'], r['lon'])
            r['d'] = total; prev = (r['lat'], r['lon'])
        has_dist = True; notes.append('distance reconstituée depuis le GPS')
    # distance monotone
    last = 0.0
    for r in recs:
        if r['d'] is None or r['d'] < last:
            r['d'] = last
        last = r['d']

    # --- temps relatif
    t0 = start if start else (recs[0]['t'] if recs and recs[0]['t'] else None)
    for r in recs:
        r['s'] = (r['t'] - t0).total_seconds() if (r['t'] and t0) else None
    recs_t = [r for r in recs if r['s'] is not None]

    distance = meta.get('distance')
    if distance is None and recs:
        distance = recs[-1]['d'] or None
    elapsed = meta.get('elapsed')
    if elapsed is None and len(recs_t) > 1:
        elapsed = recs_t[-1]['s'] - recs_t[0]['s']
    timer = meta.get('timer') or elapsed

    # --- vitesse : source, sinon dérivée de la distance (lissée ~15 s)
    if recs_t and sum(1 for r in recs_t if r['spd'] is not None) < len(recs_t) * 0.5:
        for i, r in enumerate(recs_t):
            j = i
            while j > 0 and r['s'] - recs_t[j]['s'] < 15:
                j -= 1
            dt = r['s'] - recs_t[j]['s']; dd = (r['d'] or 0) - (recs_t[j]['d'] or 0)
            r['spd'] = dd / dt if dt > 0 else None
    moving = 0.0
    for a, b in zip(recs_t, recs_t[1:]):
        dt = b['s'] - a['s']
        if 0 < dt <= 60 and ((b['d'] or 0) - (a['d'] or 0)) / dt > 0.5:
            moving += dt
    moving = moving or None

    # --- cadence : normalisation en pas/min (les montres FIT donnent souvent des foulées/min)
    cads = [r['cad'] for r in recs if r['cad'] is not None and r['cad'] > 0]
    cad_doubled = False
    if cads and statistics.median(cads) < 120:
        cad_doubled = True
        for r in recs:
            if r['cad'] is not None:
                r['cad'] *= 2
    avg_cad = meta.get('avg_cad'); max_cad = meta.get('max_cad')
    if avg_cad is not None and avg_cad < 120 and (cad_doubled or not cads):
        avg_cad *= 2; max_cad = max_cad * 2 if max_cad else None
        cad_doubled = True
    if avg_cad is None and cads:
        avg_cad = mean([r['cad'] for r in recs if r['cad']])
    if max_cad is None and cads:
        max_cad = max(r['cad'] for r in recs if r['cad'])

    # --- marche : cadence basse ET vitesse basse pendant au moins 20 s (un footing lent garde une cadence de course)
    walk_s = None; walk_segments = None
    if cads and len(recs_t) > 30:
        flags = [1 if (r['cad'] is not None and 0 < r['cad'] < WALK_CAD and r['spd'] is not None and 0.5 < r['spd'] < WALK_SPD) else 0 for r in recs_t]
        flags = [int(round(x)) for x in median_filter(flags, 9)]
        walk_s = 0.0; walk_segments = 0; cur = 0.0
        for i in range(1, len(recs_t)):
            dt = recs_t[i]['s'] - recs_t[i - 1]['s']
            if flags[i] and 0 <= dt <= 30:  # dt nul : montres à 2 Hz horodatées à la seconde
                cur += dt
            else:
                if cur >= 20:
                    walk_s += cur; walk_segments += 1
                cur = 0.0
        if cur >= 20:
            walk_s += cur; walk_segments += 1

    # --- altitude lissée, dénivelé
    eles = [r['ele'] for r in recs]
    ele_vals = [e for e in eles if e is not None]
    smooth = None; up = down = None; ele_source = None
    if len(ele_vals) >= 5:
        filled = []; lastv = ele_vals[0]
        for e in eles:
            lastv = e if e is not None else lastv
            filled.append(lastv)
        smooth = moving_avg(median_filter(filled, 7), 7)
        for r, e in zip(recs, smooth):
            r['ele_s'] = e
        ref = smooth[0]; up = down = 0.0
        for e in smooth[1:]:
            if e - ref >= ELEV_THRESHOLD_M:
                up += e - ref; ref = e
            elif ref - e >= ELEV_THRESHOLD_M:
                down += ref - e; ref = e
        ele_source = 'calculé'
    if meta.get('ascent') is not None:
        up = meta['ascent']; down = meta.get('descent') if meta.get('descent') is not None else down; ele_source = 'fichier'

    # --- pente et allure ajustée (GAP)
    if smooth and has_dist and len(recs_t) > 10:
        n = len(recs_t); j = 0
        for i, r in enumerate(recs_t):
            # fenêtre ~GRADE_WINDOW_M centrée
            a = i; b = i
            while a > 0 and (r['d'] - recs_t[a]['d']) < GRADE_WINDOW_M / 2:
                a -= 1
            while b < n - 1 and (recs_t[b]['d'] - r['d']) < GRADE_WINDOW_M / 2:
                b += 1
            dd = recs_t[b]['d'] - recs_t[a]['d']
            r['grade'] = (recs_t[b].get('ele_s', 0) - recs_t[a].get('ele_s', 0)) / dd if dd >= 10 else 0.0
    eq_dist = 0.0  # distance "équivalent plat"
    for a, b in zip(recs_t, recs_t[1:]):
        seg = (b['d'] or 0) - (a['d'] or 0)
        eq_dist += seg * minetti_factor(b.get('grade', 0.0))

    # --- fréquence cardiaque
    hrs = [(r['s'], r['hr']) for r in recs_t if r['hr'] is not None]
    avg_hr = meta.get('avg_hr'); max_hr = meta.get('max_hr')
    hist = defaultdict(float)
    if hrs:
        for (s1, h1), (s2, h2) in zip(hrs, hrs[1:]):
            dt = s2 - s1
            if 0 < dt <= 30:
                hist[int(round(h1))] += dt
        if avg_hr is None:
            tot = sum(hist.values())
            avg_hr = sum(b * s for b, s in hist.items()) / tot if tot else mean([h for _, h in hrs])
        if max_hr is None:
            max_hr = max(h for _, h in hrs)

    # --- splits au kilomètre (temps, FC, cadence, D+, GAP)
    splits = []
    if has_dist and len(recs_t) > 1:
        next_km = 1000.0; seg_start_i = 0; seg_start_s = recs_t[0]['s']; seg_start_d = recs_t[0]['d'] or 0
        i = 1
        while i < len(recs_t):
            cur = recs_t[i]; prev = recs_t[i - 1]
            if cur['d'] >= next_km and cur['d'] > prev['d']:
                frac = (next_km - prev['d']) / (cur['d'] - prev['d'])
                crossing = prev['s'] + (cur['s'] - prev['s']) * frac
                splits.append(_split_stats(recs_t, seg_start_i, i, seg_start_s, crossing, seg_start_d, next_km, len(splits) + 1, False))
                seg_start_i = i; seg_start_s = crossing; seg_start_d = next_km; next_km += 1000.0
                continue
            i += 1
        lastr = recs_t[-1]
        if lastr['d'] - seg_start_d >= 100 and lastr['s'] > seg_start_s:
            splits.append(_split_stats(recs_t, seg_start_i, len(recs_t) - 1, seg_start_s, lastr['s'], seg_start_d, lastr['d'], len(splits) + 1, True))

    # --- tours (laps) fournis par la montre
    laps = []
    for lp in raw['laps']:
        dur = lp.get('duration'); dist = lp.get('distance')
        laps.append({'index': lp['index'], 'duree_secondes': r1(dur), 'distance_metres': r1(dist),
                     'allure_sec_km': r1(dur / (dist / 1000)) if dur and dist and dist > 50 else None,
                     'fc_moyenne_bpm': r1(lp.get('avg_hr')), 'fc_max_bpm': lp.get('max_hr'),
                     'cadence_pas_min': r1(lp['avg_cad'] * 2 if lp.get('avg_cad') and lp['avg_cad'] < 120 and cad_doubled else lp.get('avg_cad')),
                     'declencheur': lp.get('trigger')})
    if len(laps) == 1 and laps[0]['distance_metres'] and distance and abs(laps[0]['distance_metres'] - distance) < 50:
        laps = []  # un seul tour = l'activité entière, sans intérêt

    # --- meilleurs efforts
    best = []
    if has_dist and len(recs_t) > 2:
        ds = [r['d'] for r in recs_t]; ss = [r['s'] for r in recs_t]
        for target, label in BEST_EFFORTS:
            if ds[-1] - ds[0] < target:
                continue
            bt = None; bstart = None; j = 0; n = len(ds)
            for i in range(n):
                while j < n and ds[j] - ds[i] < target:
                    j += 1
                if j >= n:
                    break
                dd = ds[j] - ds[j - 1]
                tcross = ss[j - 1] + (ss[j] - ss[j - 1]) * ((target - (ds[j - 1] - ds[i])) / dd) if dd > 0 else ss[j]
                t = tcross - ss[i]
                if t > 0 and (bt is None or t < bt):
                    bt = t; bstart = ds[i]
            if bt:
                best.append({'nom': label, 'distance_metres': target, 'duree_secondes': r1(bt), 'allure_sec_km': r1(bt / (target / 1000)), 'debut_metres': r1(bstart, 0)})

    # --- dérive cardiaque et efficacité (1ère vs 2e moitié du temps en mouvement)
    drift = None; ef = None
    if hrs and has_dist and moving and moving >= 20 * 60:
        half_s = recs_t[0]['s'] + (recs_t[-1]['s'] - recs_t[0]['s']) / 2
        h1 = [r for r in recs_t if r['s'] <= half_s and r['hr'] and (r['spd'] or 0) > 0.5]
        h2 = [r for r in recs_t if r['s'] > half_s and r['hr'] and (r['spd'] or 0) > 0.5]
        if len(h1) > 30 and len(h2) > 30:
            ef1 = mean([r['spd'] for r in h1]) * 60 / mean([r['hr'] for r in h1])
            ef2 = mean([r['spd'] for r in h2]) * 60 / mean([r['hr'] for r in h2])
            drift = (ef1 - ef2) / ef1 * 100 if ef1 else None
    if avg_hr and distance and timer:
        ef = (distance / timer) * 60 / avg_hr  # mètres/min par bpm

    # --- variabilité et split négatif
    full = [s for s in splits if not s['partiel']]
    pace_var = None; neg_split = None
    if len(full) >= 3:
        paces = [s['allure_sec_km'] for s in full]
        pace_var = statistics.pstdev(paces) / statistics.mean(paces) * 100
        h = len(full) // 2
        p1 = sum(s['duree_secondes'] for s in full[:h]) / h; p2 = sum(s['duree_secondes'] for s in full[-h:]) / h
        neg_split = p2 < p1

    # --- flux sous-échantillonnés
    streams = None; bbox = None
    if len(recs_t) >= 2:
        n = len(recs_t); step = max(1, n / STREAM_POINTS)
        idx = sorted(set([int(i * step) for i in range(int(n / step))] + [n - 1]))
        spds = [r['spd'] for r in recs_t]
        spd_s = moving_avg([x if x is not None else 0.0 for x in spds], 15)
        pick = [recs_t[i] for i in idx]
        streams = {
            'n': len(pick),
            's': [r1(r['s'], 0) for r in pick],
            'd': [r1(r['d'], 0) for r in pick],
            'alt': [r1(r.get('ele_s', r['ele']), 1) if (r.get('ele_s') is not None or r['ele'] is not None) else None for r in pick],
            'fc': [r1(r['hr'], 0) for r in pick],
            'cad': [r1(r['cad'], 0) for r in pick],
            'allure': [r1(1000 / spd_s[i], 0) if spd_s[i] > 0.4 else None for i in idx],
            'pente': [r1(r.get('grade', 0.0) * 100, 1) if 'grade' in r else None for r in pick],
        }
        if has_gps:
            streams['lat'] = [r1(r['lat'], 6) for r in pick]; streams['lon'] = [r1(r['lon'], 6) for r in pick]
            lats = [r['lat'] for r in recs_t if r['lat'] is not None]; lons = [r['lon'] for r in recs_t if r['lon'] is not None]
            bbox = [r1(min(lats), 6), r1(min(lons), 6), r1(max(lats), 6), r1(max(lons), 6)]
        for k in ('alt', 'fc', 'cad', 'allure', 'pente'):
            if all(v is None for v in streams[k]):
                streams.pop(k)

    pace = timer / (distance / 1000) if timer and distance else None
    pace_moving = moving / (distance / 1000) if moving and distance else None
    gap = timer / (eq_dist / 1000) if timer and eq_dist and smooth else None
    stride = (distance / timer) / (avg_cad / 60) if distance and timer and avg_cad else None

    zones = None
    bounds = hr_zone_bounds(load_athlete())
    if bounds and hist:
        zones = [0.0] * 5
        for bpm, sec in hist.items():
            zones[sum(1 for b in bounds if bpm >= b)] += sec
        zones = [round(z) for z in zones]

    out = {
        'id': None, 'date_debut': iso(start), 'type': meta.get('sport') or 'unknown', 'type_brut': meta.get('sport_brut'),
        'nom': meta.get('name'), 'format_source': fmt, 'appareil': meta.get('device'),
        'duree_secondes': r1(timer), 'duree_ecoulee_secondes': r1(elapsed), 'duree_mouvement_secondes': r1(moving),
        'distance_metres': r1(distance), 'allure_moyenne_sec_km': r1(pace), 'allure_mouvement_sec_km': r1(pace_moving),
        'allure_ajustee_sec_km': r1(gap), 'vitesse_max_m_s': r1(meta.get('max_speed'), 2), 'calories_kcal': r1(meta.get('calories'), 0),
        'splits_km': splits, 'tours': laps, 'meilleurs_efforts': best,
        'denivele_positif_metres': r1(up), 'denivele_negatif_metres': r1(down), 'denivele_source': ele_source,
        'altitude_min_m': r1(min(ele_vals)) if ele_vals else None, 'altitude_max_m': r1(max(ele_vals)) if ele_vals else None,
        'fc_moyenne_bpm': r1(avg_hr), 'fc_max_bpm': r1(max_hr, 0), 'fc_histogramme': sorted([[b, round(s)] for b, s in hist.items()]) or None,
        'temps_zones_fc_secondes': zones, 'derive_cardiaque_pct': r1(drift), 'facteur_efficacite': r1(ef, 3),
        'cadence_moyenne_pas_min': r1(avg_cad), 'cadence_max_pas_min': r1(max_cad, 0), 'cadence_doublee': cad_doubled,
        'longueur_foulee_m': r1(meta.get('stride') or stride, 2),
        'variabilite_allure_pct': r1(pace_var), 'split_negatif': neg_split,
        'marche_secondes': r1(walk_s, 0), 'marche_segments': walk_segments,
        'temperature_moyenne_c': r1(meta.get('avg_temp')), 'puissance_moyenne_w': r1(meta.get('avg_power'), 0),
        'oscillation_verticale_mm': r1(meta.get('vertical_oscillation')), 'temps_contact_ms': r1(meta.get('stance_time'), 0),
        'gps': bool(has_gps), 'bbox': bbox, 'flux': streams, 'notes_parseur': notes or None,
        '_source': str(path),
    }
    if fmt == 'fit' and meta.get('avg_speed') and distance and timer:
        out['_speed_consistency'] = abs(distance - meta['avg_speed'] * timer) / distance
    return out


def _split_stats(recs_t, i0, i1, s0, s1, d0, d1, km, partial):
    seg = recs_t[i0:i1 + 1]
    dur = s1 - s0; dist = d1 - d0
    hr = mean([r['hr'] for r in seg]); cad = mean([r['cad'] for r in seg if r['cad']])
    up = down = None
    if seg and seg[0].get('ele_s') is not None:
        up = down = 0.0; ref = seg[0]['ele_s']
        for r in seg[1:]:
            e = r.get('ele_s')
            if e is None:
                continue
            if e - ref >= ELEV_THRESHOLD_M:
                up += e - ref; ref = e
            elif ref - e >= ELEV_THRESHOLD_M:
                down += ref - e; ref = e
    eq = 0.0
    for a, b in zip(seg, seg[1:]):
        eq += ((b['d'] or 0) - (a['d'] or 0)) * minetti_factor(b.get('grade', 0.0))
    pace = dur / (dist / 1000) if dist > 0 else None
    gap = dur / (eq / 1000) if eq > 0 and seg and 'grade' in seg[-1] else None
    return {'km': km, 'distance_metres': r1(dist, 0), 'duree_secondes': r1(dur), 'allure_sec_km': r1(pace),
            'allure_min_km': r1(pace / 60, 2) if pace else None, 'allure_ajustee_sec_km': r1(gap),
            'fc_moyenne_bpm': r1(hr, 0), 'cadence_pas_min': r1(cad, 0), 'd_plus_m': r1(up, 0), 'd_moins_m': r1(down, 0), 'partiel': partial}


# ----------------------------------------------------------------------------- pipeline
def is_health_csv(p):
    """CSV de mesures de santé (pas, sommeil, FC…) ou résumé d'activité Health Sync : pas une activité à analyser."""
    try:
        with p.open(encoding='utf-8-sig', errors='replace') as f:
            cols = [c.strip().strip('"').lower() for c in f.readline().split(',')]
    except OSError:
        return False
    return cols[:2] == ['date', 'heure'] or 'application source' in cols


def gps_track(raw):
    return [(r['t'].timestamp(), r['lat'], r['lon'], r['ele']) for r in raw['recs']
            if r['t'] is not None and r['lat'] is not None and r['lon'] is not None]


def inject_gps(raw, track, tolerance=15.0):
    """Reporte lat/lon (et l'altitude si absente) d'un autre export de la même sortie, par interpolation temporelle."""
    ts = [p[0] for p in track]; n = 0
    for r in raw['recs']:
        if r['t'] is None:
            continue
        t = r['t'].timestamp(); i = bisect.bisect_left(ts, t)
        a, b = (track[0], track[0]) if i == 0 else (track[-1], track[-1]) if i >= len(ts) else (track[i - 1], track[i])
        if min(abs(t - a[0]), abs(t - b[0])) > tolerance:
            continue
        f = max(0.0, min(1.0, (t - a[0]) / (b[0] - a[0]))) if b[0] > a[0] else 0.0
        r['lat'] = a[1] + (b[1] - a[1]) * f; r['lon'] = a[2] + (b[2] - a[2]) * f
        if r['ele'] is None and a[3] is not None and b[3] is not None:
            r['ele'] = a[3] + (b[3] - a[3]) * f
        n += 1
    return n


def same_activity(a, x):
    if not (a['date_debut'] and x['date_debut']):
        return False
    dt = abs((parse_dt(a['date_debut']) - parse_dt(x['date_debut'])).total_seconds())
    same_family = is_run_type(a['type']) == is_run_type(x['type']) or a['type'] == 'unknown' or x['type'] == 'unknown'
    da = a.get('distance_metres'); db = x.get('distance_metres')
    close = da is None or db is None or abs(da - db) <= max(150, 0.05 * max(da, db))
    return dt <= 600 and same_family and (dt <= 2 or close)


def main():
    OUT.mkdir(parents=True, exist_ok=True); STATE.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in RAW.rglob('*') if p.is_file() and p.suffix.lower() in SUPPORTED)
    errors = []; parsed = []; hashes = {}; tracks = {}; ignored = []
    for p in files:
        rel = str(p.relative_to(RAW))
        try:
            h = digest(p); hashes[rel] = h
            if p.suffix.lower() == '.csv' and is_health_csv(p):
                ignored.append(rel); continue  # traité par bin/health.py, pas une activité
            raw = read_cached(p, h)
            track = gps_track(raw)
            if len(track) >= 10:
                tracks[rel] = track
            a = analyse(raw, p)
            a['_source_hash'] = h; a['_fichier'] = rel
            parsed.append(a)
        except Exception as e:  # noqa: BLE001 - un fichier corrompu ne doit pas bloquer le reste
            errors.append({'fichier': rel, 'erreur': f'{type(e).__name__}: {e}'})

    # Regroupement des exports d'une même activité. Deux règles : même nom de fichier (RUNNING-….fit/.tcx/.gpx/.kml),
    # ou même famille + départs proches + distances cohérentes avec AU MOINS UN membre du groupe (un export peut
    # porter une distance fausse : il ne doit pas empêcher les autres de se rejoindre).
    def stem_key(a):
        q = Path(a['_fichier']); return (str(q.parent), q.stem.lower())
    groups = []
    for a in sorted(parsed, key=lambda x: (x['date_debut'] or '', PRIORITY.get(x['format_source'], 9))):
        hits = [g for g in groups if any(stem_key(a) == stem_key(x) or same_activity(a, x) for x in g)]
        if not hits:
            groups.append([a]); continue
        hits[0].append(a)
        for g in hits[1:]:
            hits[0].extend(g); groups.remove(g)

    canonical = []
    for g in groups:
        dated = [x for x in g if x['date_debut']]
        if not dated:  # tracé sans horodatage (KML) qu'on ne peut rattacher à rien
            ignored.extend(x['_fichier'] for x in g); continue
        a = sorted(dated, key=lambda x: (PRIORITY.get(x['format_source'], 9), x.get('_speed_consistency', 0)))[0]
        used_sources = {a['_fichier']}
        # Le format prioritaire n'a pas de GPS mais un autre export de la sortie en a : on reporte le tracé puis on
        # ré-analyse (carte, pente, allure ajustée). Le fichier est relu car analyse() modifie les enregistrements.
        if not a.get('gps'):
            donors = sorted((x for x in g if x is not a and x['_fichier'] in tracks), key=lambda x: -len(tracks[x['_fichier']]))
            if donors:
                try:
                    src = RAW / a['_fichier']; raw = read_cached(src, hashes[a['_fichier']])
                    if inject_gps(raw, tracks[donors[0]['_fichier']]) > len(raw['recs']) * 0.5:
                        b = analyse(raw, src)
                        if b.get('gps'):
                            for k in ('_source_hash', '_fichier', '_speed_consistency'):
                                if k in a:
                                    b[k] = a[k]
                            b['notes_parseur'] = (b.get('notes_parseur') or []) + [f"tracé GPS repris de l'export {donors[0]['format_source'].upper()}"]
                            g[g.index(a)] = b; a = b
                            used_sources.add(donors[0]['_fichier'])
                except Exception as e:  # noqa: BLE001 - on garde l'analyse sans GPS
                    errors.append({'fichier': a['_fichier'], 'erreur': f'report du GPS impossible : {type(e).__name__}: {e}'})
        # Complète les champs manquants du format prioritaire. Un sidecar est marqué utilisé
        # uniquement s'il a réellement apporté au moins un champ (ou corrigé le type).
        for other in g:
            if other is a:
                continue
            contributed = False
            for k, v in other.items():
                if k.startswith('_') or k in ('format_source', 'id', 'notes_parseur', 'type_brut'):
                    continue
                if a.get(k) in (None, [], {}) and v not in (None, [], {}):
                    a[k] = v
                    contributed = True
            if a['type'] == 'unknown' and other['type'] != 'unknown':
                a['type'] = other['type']
                contributed = True
            if contributed:
                used_sources.add(other['_fichier'])
        identity = '|'.join([a.get('date_debut') or 'no-date', a.get('type') or 'unknown',
                             str(round(a['distance_metres'])) if a.get('distance_metres') is not None else 'no-distance'])
        a['id'] = hashlib.sha256(identity.encode()).hexdigest()[:16]
        a['formats_associes'] = sorted(set(x['format_source'] for x in g))
        a['fichiers_sources'] = sorted(x['_fichier'] for x in g)
        a['fichiers_sources_utilises'] = sorted(used_sources)
        a['course'] = is_run_type(a['type'])
        for k in ('_source', '_source_hash', '_speed_consistency', '_fichier'):
            a.pop(k, None)
        canonical.append(a)
    canonical.sort(key=lambda x: (x['date_debut'] or '', x['id']))

    keep = set(); counts = defaultdict(int)
    for a in canonical:
        day = a['date_debut'][:10] if a['date_debut'] else 'date-inconnue'
        base = f"{day}_{a['id']}.json"; counts[base] += 1
        key = base if counts[base] == 1 else f"{day}_{a['id']}_{counts[base]}.json"
        if counts[base] > 1:
            a['id'] = f"{a['id']}-{counts[base]}"
        keep.add(key)
        with (OUT / key).open('w', encoding='utf-8') as f:
            json.dump(a, f, ensure_ascii=False, separators=(',', ':'))
    for p in OUT.glob('*.json'):
        if p.name not in keep:
            p.unlink()
    json.dump({'files': hashes, 'processed_at': datetime.now(timezone.utc).isoformat(), 'activities': len(canonical), 'ignored': sorted(ignored), 'schema': 3},
              open(STATE / 'processed.json', 'w'), ensure_ascii=False, indent=2)
    json.dump(errors, open(STATE / 'errors.json', 'w'), ensure_ascii=False, indent=2)
    live = {f'{h}-{CODE_FP}.pkl' for h in hashes.values()}
    for c in READ_CACHE.glob('*.pkl') if READ_CACHE.is_dir() else []:
        if c.name not in live:
            c.unlink(missing_ok=True)  # fichier source disparu ou ancienne version du parseur
    print(json.dumps({'fichiers_trouves': len(files), 'activites_normalisees': len(canonical), 'courses': sum(1 for a in canonical if a['course']),
                      'avec_gps': sum(1 for a in canonical if a.get('gps')), 'fichiers_non_activite': len(ignored), 'erreurs': errors}, ensure_ascii=False))
    if errors:
        sys.exit(1)


if __name__ == '__main__':
    main()
