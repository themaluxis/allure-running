#!/usr/bin/env python3
"""Agrège les mesures de santé exportées par Health Sync (CSV) en un résumé par jour.

Sources reconnues par leur en-tête, quel que soit le dossier : fréquence cardiaque, sommeil, pas,
énergie brûlée, VO2max, saturation en oxygène, poids. Les exports se recouvrent (Samsung Health et
Health Connect, fichiers jour / semaine / mois) : les mesures sont dédoublonnées par horodatage.
Les heures des CSV sont locales (sans fuseau) ; un jour = une date locale, une nuit est rattachée
à la date du réveil. Rien n'est inventé : une mesure absente reste absente.
"""
import csv
import json
import os
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from garmin_sleep import normalize_summary

ROOT = Path(__file__).resolve().parent.parent
RAW = Path(os.environ.get('RAW_DIR') or ROOT / 'data/raw')
OUT = Path(os.environ.get('HEALTH_DIR') or ROOT / 'data/health')

KINDS = [  # (début de l'intitulé de la 3e colonne, clé)
    ('fréquence cardiaque', 'hr'), ('durée en secondes', 'sleep'), ('pas', 'steps'), ('calories actives', 'cal'),
    ('vo2max', 'vo2'), ("saturation d'oxygène", 'spo2'), ('saturation en oxygène', 'spo2'), ('poids', 'weight'),
]
ASLEEP = {'light', 'deep', 'rem', 'sleeping', 'asleep', 'unknown'}


def num(x):
    try:
        return float(str(x).replace(',', '.'))
    except (TypeError, ValueError):
        return None


def when(x):
    try:
        return datetime.strptime(x.strip(), '%Y.%m.%d %H:%M:%S')
    except (ValueError, AttributeError):
        return None


def read_all():
    data = defaultdict(list)
    for p in sorted(RAW.rglob('*.csv')):
        try:
            with p.open(encoding='utf-8-sig', errors='replace', newline='') as f:
                rows = csv.reader(f)
                head = [c.strip().lower() for c in next(rows, [])]
                if head[:2] != ['date', 'heure'] or len(head) < 3:
                    continue
                kind = next((k for prefix, k in KINDS if head[2].startswith(prefix)), None)
                if not kind:
                    continue
                for r in rows:
                    t = when(r[0]) if r else None
                    if t is not None and len(r) >= 3:
                        data[kind].append((t, r[2:], p.name))
        except (OSError, csv.Error, StopIteration):
            continue
    return data


def rolling_min_mean(samples, window=600, min_n=5):
    """Plus basse moyenne de FC sur une fenêtre glissante (10 min par défaut)."""
    best = None; j = 0; acc = 0.0
    for i, (t, v) in enumerate(samples):
        acc += v
        while (t - samples[j][0]).total_seconds() > window:
            acc -= samples[j][1]; j += 1
        n = i - j + 1
        if n >= min_n and (t - samples[j][0]).total_seconds() >= window * 0.6:
            m = acc / n
            best = m if best is None or m < best else best
    return best


def main():
    data = read_all()
    days = defaultdict(dict)
    key = lambda t: t.strftime('%Y-%m-%d')  # noqa: E731

    # --- fréquence cardiaque
    hr = {}
    for t, cols, _ in data['hr']:
        v = num(cols[0])
        if v and 25 <= v <= 230:
            hr[t] = v
    hr_sorted = sorted(hr.items())
    by_day = defaultdict(list)
    for t, v in hr_sorted:
        by_day[key(t)].append((t, v))
    for d, samples in by_day.items():
        vals = [v for _, v in samples]
        days[d]['fc_min_bpm'] = round(min(vals))
        days[d]['fc_mesures'] = len(vals)
        low = rolling_min_mean(samples)
        if low is not None:
            days[d]['fc_basse_10min_bpm'] = round(low, 1)

    # --- sommeil : phases contiguës regroupées en nuits (trou de plus d'une heure = nouvelle session)
    phases = {}
    for t, cols, _ in data['sleep']:
        dur = num(cols[0]); ph = (cols[1].strip().lower() if len(cols) > 1 else '') or 'unknown'
        if dur and dur > 0:
            phases[t] = (dur, ph)
    sessions = []; cur = None
    for t in sorted(phases):
        dur, ph = phases[t]
        end = t.timestamp() + dur
        if cur and t.timestamp() - cur['end'] <= 3600:
            cur['end'] = max(cur['end'], end)
        else:
            cur = {'start': t, 'end': end, 'ph': defaultdict(float)}; sessions.append(cur)
        cur['ph'][ph] += dur
    nights = defaultdict(list)
    for s in sessions:
        asleep = sum(v for k, v in s['ph'].items() if k in ASLEEP)
        if asleep < 1800:
            continue
        end = datetime.fromtimestamp(s['end'])
        sleeping_hr = [v for t, v in hr_sorted if s['start'] <= t <= end]
        nights[key(end)].append({
            'debut': s['start'].strftime('%Y-%m-%dT%H:%M'), 'fin': end.strftime('%Y-%m-%dT%H:%M'),
            'sommeil_secondes': round(asleep), 'eveil_secondes': round(s['ph'].get('awake', 0)),
            'leger_secondes': round(s['ph'].get('light', 0)), 'profond_secondes': round(s['ph'].get('deep', 0)),
            'paradoxal_secondes': round(s['ph'].get('rem', 0)),
            'fc_moyenne_bpm': round(statistics.fmean(sleeping_hr), 1) if len(sleeping_hr) >= 20 else None,
        })
    # Sans nuit enregistrée, les seules mesures du jour viennent souvent d'une séance : la « FC basse » n'a pas de sens.
    for d in by_day:
        if d not in nights:
            days[d].pop('fc_basse_10min_bpm', None)
    for d, lst in nights.items():
        main_night = max(lst, key=lambda n: n['sommeil_secondes'])
        days[d]['sommeil'] = main_night
        if main_night['fc_moyenne_bpm'] is not None:
            days[d]['fc_repos_nuit_bpm'] = main_night['fc_moyenne_bpm']
        naps = sum(n['sommeil_secondes'] for n in lst if n is not main_night)
        if naps:
            days[d]['sieste_secondes'] = naps

    # --- Sleep imported by ALLURE from Garmin MCP. Garmin wins for the sleep
    # record on overlapping dates; other Health Sync measures remain untouched.
    garmin_sleep_nights = 0
    for path in sorted((RAW / 'garmin' / 'sleep').glob('*.json')):
        try:
            payload = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict) or payload.get('status') != 'ok' or not isinstance(payload.get('summary'), dict):
            continue
        try:
            normalized = normalize_summary(payload['summary'], str(payload.get('requested_date') or path.stem))
        except (OverflowError, OSError, TypeError, ValueError):
            continue
        if normalized is None:
            continue
        d, night = normalized
        day = days.setdefault(d, {})
        day['sommeil'] = night
        day['sommeil_source'] = 'garmin_mcp'
        garmin_sleep_nights += 1

    # --- pas : somme par (fichier, origine) et par jour, on garde la source la plus complète
    seen = set(); steps = defaultdict(lambda: defaultdict(float))
    for t, cols, fname in data['steps']:
        v = num(cols[0]); origin = cols[1].strip() if len(cols) > 1 else ''
        if v is None or v < 0 or (t, origin, fname) in seen:
            continue
        seen.add((t, origin, fname)); steps[key(t)][(fname, origin)] += v
    for d, per in steps.items():
        # Les exports « Health Connect » sans colonne d'origine additionnent plusieurs applications (pas comptés
        # deux ou trois fois) : on ne s'en sert que s'il n'existe aucune autre source pour ce jour.
        clean = [v for (fname, origin), v in per.items() if origin or 'health connect' not in fname.lower()]
        if clean:
            days[d]['pas'] = round(max(clean))
        else:
            days[d]['pas'] = round(max(per.values())); days[d]['pas_source_incertaine'] = True

    # --- énergie : un total par jour ; les exports partiels d'une journée sont plus bas, on garde le plus haut
    for t, cols, _ in data['cal']:
        active = num(cols[0]); total = num(cols[2]) if len(cols) > 2 else None
        d = days[key(t)]
        if active is not None and active > d.get('calories_actives_kcal', 0):
            d['calories_actives_kcal'] = round(active)
        if total is not None and total > d.get('calories_totales_kcal', 0):
            d['calories_totales_kcal'] = round(total)

    # --- SpO2, poids, VO2max
    spo = defaultdict(dict)
    for t, cols, _ in data['spo2']:
        v = num(cols[0])
        if v and 50 <= v <= 100:
            spo[key(t)][t] = v
    for d, m in spo.items():
        days[d]['spo2_pct'] = round(statistics.fmean(m.values()), 1)
    for t, cols, _ in sorted(data['weight'], key=lambda x: x[0]):
        v = num(cols[0])
        if v and 25 <= v <= 300:
            days[key(t)]['poids_kg'] = round(v, 1)
    vo2 = {}
    for t, cols, _ in data['vo2']:
        v = num(cols[0])
        if v and 10 <= v <= 100:
            vo2[t] = v
    for t, v in sorted(vo2.items()):
        days[key(t)]['vo2max_montre'] = round(v, 1)

    days = {d: v for d, v in sorted(days.items()) if v}
    OUT.mkdir(parents=True, exist_ok=True)
    out = {'genere_le': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'jours': days,
           'mesures': {**{k: len(v) for k, v in data.items()}, 'garmin_sleep_nights': garmin_sleep_nights}}
    tmp = OUT / 'daily.json.tmp'
    tmp.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    tmp.replace(OUT / 'daily.json')
    print(json.dumps({'jours': len(days), 'premier': next(iter(days), None), 'dernier': next(reversed(days), None) if days else None,
                      'nuits': sum(1 for v in days.values() if 'sommeil' in v), 'mesures': out['mesures']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
