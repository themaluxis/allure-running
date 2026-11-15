#!/usr/bin/env python3
"""Résumés JSON déterministes (today/week/month/last/status/health) pour l'agent et la ligne de commande,
et message prêt à envoyer quand une nouvelle sortie arrive (notify).

Les flux détaillés et histogrammes sont retirés des activités retournées : ils servent au
dashboard, pas aux résumés.
"""
import json
import os
import sys
from datetime import datetime, timedelta

from common import RAW_DIR_DEFAULT, STATE, current_profile, load_activities, load_athlete, load_health, load_user, local_dt, read_json, write_json

RAW = RAW_DIR_DEFAULT
HEAVY = ('flux', 'fc_histogramme', 'bbox')
JOURS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre']
TYPES_SEANCE = {'facile': 'Footing facile', 'longue': 'Sortie longue', 'fractionne': 'Fractionné', 'tempo': 'Tempo / seuil',
                'recup': 'Récupération', 'course': 'Compétition', 'autre': 'Autre'}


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


def goal_info(athlete, now):
    g = athlete.get('objectif_course')
    if not isinstance(g, dict) or not g.get('date'):
        return None
    out = dict(g)
    try:
        out['jours_restants'] = (datetime.fromisoformat(g['date']).date() - now.date()).days
    except ValueError:
        pass
    if g.get('distance_metres') and g.get('temps_vise_secondes'):
        out['allure_visee_sec_km'] = round(g['temps_vise_secondes'] / (g['distance_metres'] / 1000), 1)
    return out


def upcoming_sessions(now, n=3):
    prog = load_user().get('programme') or {}
    today = now.strftime('%Y-%m-%d')
    nxt = sorted((s for s in prog.get('sessions', []) if s.get('status') == 'planned' and s.get('date', '') >= today), key=lambda s: s['date'])
    return [{k: s.get(k) for k in ('date', 'title', 'minutes', 'notes')} for s in nxt[:n]]


def week_runs(ra, now):
    start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return [a for a in ra if a.get('date_debut') and start <= local_dt(a['date_debut']) <= now]


# ----------------------------------------------------------------------------- message « nouvelle sortie »
def f_dur(s):
    s = round(s); h, m, ss = s // 3600, s % 3600 // 60, s % 60
    return f'{h} h {m:02d}' if h else f'{m} min {ss:02d}'


def f_pace(s):
    m, ss = divmod(round(s), 60)
    return f'{m}:{ss:02d}'


def f_num(x, d=0):
    return f'{x:.{d}f}'.replace('.', ',')


def message(a, ra, athlete, now):
    d = local_dt(a['date_debut']); km = (a.get('distance_metres') or 0) / 1000
    kind = TYPES_SEANCE.get((a.get('ressenti') or {}).get('type_seance')) or ('Trail' if 'trail' in (a.get('type') or '') else 'Sortie')
    lines = [f"🏃 **{kind} du {JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]}** — **{f_num(km, 2)} km** en {f_dur(a['duree_secondes'])}"
             + (f" · {f_pace(a['allure_moyenne_sec_km'])} /km" if a.get('allure_moyenne_sec_km') else '')]
    bits = []
    if a.get('fc_moyenne_bpm'):
        bits.append(f"❤️ {round(a['fc_moyenne_bpm'])} bpm moy." + (f" (max {round(a['fc_max_bpm'])})" if a.get('fc_max_bpm') else ''))
    if a.get('denivele_positif_metres') is not None:
        bits.append(f"⛰️ D+ {round(a['denivele_positif_metres'])} m")
    if a.get('cadence_moyenne_pas_min'):
        bits.append(f"👟 {round(a['cadence_moyenne_pas_min'])} pas/min")
    if bits:
        lines.append(' · '.join(bits))
    obs = []
    z = a.get('temps_zones_fc_secondes')
    if z and sum(z):
        easy = (z[0] + z[1]) / sum(z) * 100
        obs.append(f"{round(easy)} % du temps en zones 1–2 (facile), {round((z[3] + z[4]) / sum(z) * 100)} % en zones 4–5.")
    if a.get('derive_cardiaque_pct') is not None:
        dr = a['derive_cardiaque_pct']
        obs.append(f"Dérive cardiaque {f_num(dr, 1)} % : " + ('effort bien tenu.' if dr < 5 else 'la FC a grimpé à allure égale (allure un peu ambitieuse, chaleur ou hydratation).'))
    if a.get('marche_secondes') and a['marche_secondes'] >= 60:
        obs.append(f"{f_dur(a['marche_secondes'])} de marche en {a.get('marche_segments')} passage(s).")
    if a.get('split_negatif'):
        obs.append('Split négatif : seconde moitié plus rapide.')
    best = {}
    for b in ra:
        for e in b.get('meilleurs_efforts') or []:
            if e['nom'] not in best or e['duree_secondes'] < best[e['nom']][0]:
                best[e['nom']] = (e['duree_secondes'], b['id'])
    prs = [f"{n} en {f_pace(t)}" for n, (t, i) in best.items() if i == a['id'] and len([b for b in ra if any(e['nom'] == n for e in b.get('meilleurs_efforts') or [])]) > 1]
    if prs:
        obs.append('★ Record personnel : ' + ', '.join(prs) + '.')
    longest_before = max((b.get('distance_metres') or 0 for b in ra if b['date_debut'] < a['date_debut']), default=0)
    if longest_before and (a.get('distance_metres') or 0) > longest_before:
        obs.append(f"C'est ta plus longue sortie (précédent maximum : {f_num(longest_before / 1000, 1)} km).")
    m = a.get('meteo')
    if m:
        obs.append(f"Météo : {f_num(m['temperature_c'])} °C" + (f" (ressenti {f_num(m['ressenti_c'])} °C)" if m.get('ressenti_c') is not None else '')
                   + (f", vent {f_num(m['vent_kmh'])} km/h" if m.get('vent_kmh') is not None else '') + (f", {f_num(m['precipitations_mm'], 1)} mm de pluie" if m.get('precipitations_mm') else '') + '.')
    night = (a.get('contexte') or {}).get('sommeil_nuit_precedente')
    if night:
        obs.append(f"Nuit précédente : {f_dur(night['sommeil_secondes'])} de sommeil.")
    lines += [f'• {o}' for o in obs[:6]]
    wk = week_runs(ra, now); wkm = sum(x.get('distance_metres') or 0 for x in wk) / 1000; goal = athlete.get('objectif_km_semaine')
    lines.append(f"📅 Semaine : {f_num(wkm, 1)}" + (f" / {f_num(goal)} km" if goal else ' km') + f" · {len(wk)} sortie{'s' if len(wk) > 1 else ''}")
    g = goal_info(athlete, now)
    if g and g.get('jours_restants') is not None and g['jours_restants'] >= 0:
        lines.append(f"🎯 {g.get('nom') or 'Objectif'} : J−{g['jours_restants']}")
    url = os.environ.get('PUBLIC_URL')
    if url:
        pid, is_default, _ = current_profile()
        lines.append(f"{url.rstrip('/')}/{'' if is_default else '?p=' + pid}#sortie/{a['id']}")
    return '\n'.join(lines)


def notify(ra, athlete, now):
    path = STATE / 'notified.json'
    st = read_json(path, None)
    fresh = lambda a: (now - local_dt(a['date_debut'])) < timedelta(days=3)  # noqa: E731
    if not isinstance(st, dict):  # première exécution : on ne rejoue pas tout l'historique
        st = {'ids': [a['id'] for a in ra if (now - local_dt(a['date_debut'])) > timedelta(hours=36)]}
    todo = [a for a in ra if a['id'] not in st['ids'] and a.get('duree_secondes')]
    out = [message(a, ra, athlete, now) for a in todo if fresh(a)]
    st['ids'] = sorted(set(st['ids']) | {a['id'] for a in todo})
    write_json(path, st)
    if out:
        print('\n\n'.join(out))


def main():
    verb = sys.argv[1] if len(sys.argv) > 1 else 'status'
    acts = load_activities()
    ra = [a for a in acts if running(a) and a.get('date_debut')]
    athlete = load_athlete()
    now = datetime.now().astimezone()
    sync = read_json(STATE / 'sync-state.json', {})
    errors = read_json(STATE / 'errors.json', [])
    dump = lambda o: print(json.dumps(o, ensure_ascii=False, indent=2))  # noqa: E731
    if verb == 'notify':
        return notify(ra, athlete, now)
    if verb == 'status':
        recent = max((x.get('date_debut') for x in acts if x.get('date_debut')), default=None)
        return dump({'nombre_activites': len(acts), 'nombre_sorties_course': len(ra), 'date_derniere_activite': recent,
                     'date_dernier_sync': sync.get('last_sync'), 'erreurs': errors})
    if verb == 'health':
        days = load_health(); keys = sorted(days)[-14:]
        return dump({'jours': {k: days[k] for k in keys}, 'note': 'fc_repos_nuit_bpm = FC moyenne pendant le sommeil ; une nuit est rattachée au jour du réveil.'})
    extra = {'objectif_course': goal_info(athlete, now), 'objectif_km_semaine': athlete.get('objectif_km_semaine'),
             'prochaines_seances_programme': upcoming_sessions(now)}
    if verb == 'last':
        if not ra:
            return dump({'activite': None, 'date_dernier_fichier_recu': latest_file()})
        return dump({'activite': light(ra[-1]), **extra})
    if verb == 'today':
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif verb == 'week':
        start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    elif verb == 'month':
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        print(json.dumps({'erreur': f'période inconnue : {verb}'}, ensure_ascii=False))
        sys.exit(2)
    selected = [a for a in ra if start <= local_dt(a['date_debut']) <= now]
    total_d = sum(x.get('distance_metres') or 0 for x in selected)
    total_t = sum(x.get('duree_secondes') or 0 for x in selected)
    dump({
        'periode': verb, 'debut_periode': start.isoformat(), 'fin_periode': now.isoformat(), 'nombre_activites': len(selected),
        'totaux': {'distance_metres': round(total_d, 1), 'duree_secondes': round(total_t, 1),
                   'denivele_positif_metres': round(sum(x.get('denivele_positif_metres') or 0 for x in selected), 1),
                   'denivele_negatif_metres': round(sum(x.get('denivele_negatif_metres') or 0 for x in selected), 1),
                   'allure_moyenne_sec_km': round(total_t / (total_d / 1000), 1) if total_d and total_t else None},
        'activites': [light(a) for a in selected], 'date_dernier_fichier_recu': latest_file(), **extra})


if __name__ == '__main__':
    main()
