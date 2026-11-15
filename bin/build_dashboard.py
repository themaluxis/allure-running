#!/usr/bin/env python3
"""Assemble dashboard.html : sources de dashboard/ + activités normalisées + profil + état de synchro.

Le résultat est un fichier unique (HTML, CSS et JS inclus) qui embarque les données :
il ne doit jamais être publié ni versionné.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from common import ROOT, STATE, current_profile, load_activities, load_athlete, load_health, load_user, read_json

SRC = ROOT / 'dashboard'
OUT = Path(os.environ.get('DASHBOARD_OUT') or ROOT / 'dashboard.html')


def main():
    pid, is_default, everyone = current_profile()
    activities = load_activities()
    athlete = load_athlete()
    sync = read_json(STATE / 'sync-state.json', {})
    processed = read_json(STATE / 'processed.json', {})
    errors = read_json(STATE / 'errors.json', [])
    payload = {
        'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'activities': activities,
        'athlete': athlete,
        'utilisateur': load_user(),
        'profil': {'id': pid, 'nom': everyone[pid]['nom'], 'defaut': is_default, 'source': everyone[pid]['source'],
                   'autres': [{'id': k, 'nom': v['nom']} for k, v in everyone.items() if k != pid]},
        'sante': load_health(),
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
