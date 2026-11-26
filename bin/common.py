#!/usr/bin/env python3
"""Chargement partagé : activités normalisées, profil, réglages saisis dans le dashboard, santé, météo.

parse.py reste déterministe sur les fichiers bruts ; tout ce qui change sans nouveau fichier (ressenti,
type de séance, météo récupérée après coup, nuit précédente) est rattaché ici, à la lecture.
"""
import json
import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACT = Path(os.environ.get('ACTIVITIES_DIR') or ROOT / 'data/activities')
STATE = Path(os.environ.get('STATE_DIR') or ROOT / 'state')
ATHLETE = Path(os.environ.get('ATHLETE_FILE') or ROOT / 'athlete.json')
HEALTH = Path(os.environ.get('HEALTH_DIR') or ROOT / 'data/health')
WEATHER = Path(os.environ.get('WEATHER_DIR') or ROOT / 'data/weather')
RAW_DIR_DEFAULT = Path(os.environ.get('RAW_DIR') or ROOT / 'data/raw')
USER = STATE / 'user'


def profiles():
    """(identifiant par défaut, {identifiant: {nom, source, dossier}}) d'après profiles.json ; un seul profil sinon."""
    d = read_json(ROOT / 'profiles.json', {}) if (ROOT / 'profiles.json').exists() else {}
    default = d.get('defaut') or 'defaut'
    out = {}
    for pid, meta in (d.get('profils') or {default: {}}).items():
        out[pid] = {'nom': (meta or {}).get('nom') or pid.capitalize(), 'source': (meta or {}).get('source'),
                    'dossier': ROOT if pid == default else ROOT / 'profiles' / pid}
    return default, out


def current_profile():
    default, all_ = profiles()
    pid = os.environ.get('ALLURE_PROFILE') or default
    return pid, pid == default, all_
USER_KEYS = ('profil', 'programme', 'annotations', 'demande', 'proposition')


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def write_json(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(path)


def load_user():
    out = {}
    for k in USER_KEYS:
        v = read_json(USER / f'{k}.json', None)
        out[k] = v if isinstance(v, dict) else None
    return out


def load_athlete():
    """athlete.json, surchargé par le profil enregistré depuis le dashboard."""
    out = read_json(ATHLETE, {})
    out = out if isinstance(out, dict) else {}
    out.pop('_commentaire', None)
    prof = read_json(USER / 'profil.json', None)
    if isinstance(prof, dict):
        out.update(prof)
    return out


def load_health():
    d = read_json(HEALTH / 'daily.json', {})
    return d.get('jours', {}) if isinstance(d, dict) else {}


def local_dt(iso):
    try:
        return datetime.fromisoformat(str(iso).replace('Z', '+00:00')).astimezone()
    except ValueError:
        return None


def load_activities(enrich=True):
    acts = [read_json(p, None) for p in sorted(ACT.glob('*.json'))]
    acts = sorted((a for a in acts if isinstance(a, dict)), key=lambda x: x.get('date_debut') or '')
    if not enrich:
        return acts
    health = load_health(); notes = (load_user().get('annotations') or {}).get('sorties') or {}
    for a in acts:
        d = local_dt(a.get('date_debut'))
        day = health.get(d.strftime('%Y-%m-%d')) if d else None
        if day:
            ctx = {}
            night = day.get('sommeil')
            if night and night.get('fin', '') <= d.strftime('%Y-%m-%dT%H:%M'):
                ctx['sommeil_nuit_precedente'] = night
            for k in ('fc_repos_nuit_bpm', 'pas', 'vo2max_montre', 'spo2_pct'):
                if day.get(k) is not None:
                    ctx[k if k != 'pas' else 'pas_du_jour'] = day[k]
            if ctx:
                a['contexte'] = ctx
        meteo = read_json(WEATHER / f"{a.get('id')}.json", None)
        if isinstance(meteo, dict) and meteo.get('temperature_c') is not None:
            a['meteo'] = meteo
        if isinstance(notes.get(a.get('id')), dict):
            a['ressenti'] = notes[a['id']]
    return acts
