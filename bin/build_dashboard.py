#!/usr/bin/env python3
"""Assemble dashboard.html : sources de dashboard/ + activités normalisées + profil + état de synchro.

Le résultat est un fichier unique (HTML, CSS et JS inclus) qui embarque les données :
il ne doit jamais être publié ni versionné.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACT = Path(os.environ.get('ACTIVITIES_DIR') or ROOT / 'data/activities')
STATE = Path(os.environ.get('STATE_DIR') or ROOT / 'state')
ATHLETE = Path(os.environ.get('ATHLETE_FILE') or ROOT / 'athlete.json')
SRC = ROOT / 'dashboard'
OUT = Path(os.environ.get('DASHBOARD_OUT') or ROOT / 'dashboard.html')


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def main():
    activities = [read_json(p, None) for p in sorted(ACT.glob('*.json'))]
    activities = [a for a in activities if isinstance(a, dict)]
    athlete = read_json(ATHLETE, {})
    athlete.pop('_commentaire', None)
    sync = read_json(STATE / 'sync-state.json', {})
    processed = read_json(STATE / 'processed.json', {})
    errors = read_json(STATE / 'errors.json', [])
    payload = {
        'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'activities': activities,
        'athlete': athlete,
        'etat': {
            'derniere_synchro': sync.get('last_sync'),
            'synchro_ok': sync.get('last_sync_ok'),
            'erreur_synchro': sync.get('last_sync_error'),
            'fichiers_sources': len(processed.get('files', {})),
            'traite_le': processed.get('processed_at'),
            'erreurs': errors,
        },
    }
    data = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    html = (SRC / 'index.html').read_text(encoding='utf-8')
    html = html.replace('/*__STYLE__*/', (SRC / 'style.css').read_text(encoding='utf-8'))
    html = html.replace('/*__APP__*/', (SRC / 'app.js').read_text(encoding='utf-8').replace('</script', '<\\/script'))
    html = html.replace('__RUNNING_DATA__', data)
    OUT.write_text(html, encoding='utf-8')
    print(json.dumps({'dashboard': str(OUT), 'activites_incluses': len(activities), 'taille_ko': round(OUT.stat().st_size / 1024),
                      'genere_le': payload['generated_at']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
