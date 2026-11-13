#!/usr/bin/env python3
"""Résumés JSON déterministes (today/week/month/last/status) pour l'agent et la ligne de commande.

Les flux détaillés et histogrammes sont retirés des activités retournées : ils servent au
dashboard, pas aux résumés.
"""
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get('ACTIVITIES_DIR') or ROOT / 'data/activities')
STATE = Path(os.environ.get('STATE_DIR') or ROOT / 'state')
RAW = Path(os.environ.get('RAW_DIR') or ROOT / 'data/raw')
HEAVY = ('flux', 'fc_histogramme', 'bbox')


def load():
    acts = []
    for p in OUT.glob('*.json'):
        try:
            acts.append(json.load(open(p, encoding='utf-8')))
        except (OSError, ValueError):
            pass
    return sorted(acts, key=lambda x: x.get('date_debut') or '')


def running(a):
    if 'course' in a:
        return bool(a['course'])
    t = (a.get('type') or '').lower().replace('-', '_').replace(' ', '_')
    return t in {'running', 'run', 'trail', 'trail_running', 'treadmill', 'treadmill_running', 'virtual_run', 'jogging',
                 'course', 'course_à_pied', 'course_sur_tapis'} or 'trail' in t or 'treadmill' in t


def light(a):
    return {k: v for k, v in a.items() if k not in HEAVY}


def latest_file():
    files = [p for p in RAW.rglob('*') if p.is_file()] if RAW.exists() else []
    if not files:
        return None
    return datetime.fromtimestamp(max(p.stat().st_mtime for p in files)).astimezone().isoformat()


def main():
    verb = sys.argv[1] if len(sys.argv) > 1 else 'status'
    acts = load()
    ra = [a for a in acts if running(a)]
    try:
        sync = json.load(open(STATE / 'sync-state.json'))
    except (OSError, ValueError):
        sync = {}
    try:
        errors = json.load(open(STATE / 'errors.json'))
    except (OSError, ValueError):
        errors = []
    if verb == 'status':
        recent = max((x.get('date_debut') for x in acts if x.get('date_debut')), default=None)
        print(json.dumps({'nombre_activites': len(acts), 'nombre_sorties_course': len(ra), 'date_derniere_activite': recent,
                          'date_dernier_sync': sync.get('last_sync'), 'erreurs': errors}, ensure_ascii=False, indent=2))
        return
    if verb == 'last':
        if not ra:
            print(json.dumps({'activite': None, 'date_dernier_fichier_recu': latest_file()}, ensure_ascii=False, indent=2))
            return
        print(json.dumps({'activite': light(ra[-1])}, ensure_ascii=False, indent=2))
        return
    now = datetime.now().astimezone()
    if verb == 'today':
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif verb == 'week':
        start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    elif verb == 'month':
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        print(json.dumps({'erreur': f'période inconnue : {verb}'}, ensure_ascii=False))
        sys.exit(2)
    selected = []
    for a in ra:
        if not a.get('date_debut'):
            continue
        d = datetime.fromisoformat(a['date_debut'].replace('Z', '+00:00')).astimezone(now.tzinfo)
        if start <= d <= now:
            selected.append(a)
    total_d = sum(x.get('distance_metres') or 0 for x in selected)
    total_t = sum(x.get('duree_secondes') or 0 for x in selected)
    print(json.dumps({
        'periode': verb, 'debut_periode': start.isoformat(), 'fin_periode': now.isoformat(), 'nombre_activites': len(selected),
        'totaux': {'distance_metres': round(total_d, 1), 'duree_secondes': round(total_t, 1),
                   'denivele_positif_metres': round(sum(x.get('denivele_positif_metres') or 0 for x in selected), 1),
                   'denivele_negatif_metres': round(sum(x.get('denivele_negatif_metres') or 0 for x in selected), 1),
                   'allure_moyenne_sec_km': round(total_t / (total_d / 1000), 1) if total_d and total_t else None},
        'activites': [light(a) for a in selected], 'date_dernier_fichier_recu': latest_file()}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
