#!/usr/bin/env python3
"""Programme d'entraînement : contexte pour le coach (agent), validation et application d'un plan.

Le programme vit dans state/user/programme.json ; le dashboard le lit via /api/state. L'agent ne
l'écrit jamais directement : il passe par `validate` puis `apply`, qui contrôlent le format, gardent
l'état des séances déjà réalisées et conservent une copie de la version précédente.

  programme.py context            faits utiles pour construire ou ajuster un plan (JSON)
  programme.py show               plan actuel résumé + suivi (JSON)
  programme.py template           exemple de plan au format attendu (JSON)
  programme.py validate <fichier> contrôle un plan (fichier JSON, ou - pour l'entrée standard)
  programme.py apply <fichier>    contrôle puis enregistre le plan (le cadre et l'historique des bilans sont conservés)
  programme.py propose <fichier>  enregistre une proposition de semaine (state/user/proposition.json), sans toucher au plan
  programme.py accept [id]        intègre la proposition en attente au plan (bouton « Appliquer » du dashboard)
  programme.py pending            demande de semaine suivante envoyée depuis le dashboard et pas encore traitée (JSON ou rien)

Mode hebdomadaire : le plan porte un `cadre` (profil, règles, phases, sécurité…) qui fait foi pour l'agent. Le
coureur envoie son bilan depuis le dashboard (state/user/demande.json) ; l'agent répond par une proposition
de la semaine suivante ; le coureur l'applique depuis le dashboard ou en la validant auprès de l'agent.
"""
import json
import statistics
import sys
from datetime import date, datetime, timedelta

from common import USER, load_activities, load_athlete, load_health, load_user, local_dt, read_json, write_json

TYPES = {'facile': 'Footing facile', 'longue': 'Sortie longue', 'fractionne': 'Fractionné', 'tempo': 'Tempo / seuil',
         'recup': 'Récupération', 'course': 'Compétition', 'renfo': 'Renforcement', 'marche': 'Marche active', 'autre': 'Autre'}
STATUS = ('planned', 'done', 'skipped')
PLAN_FILE = USER / 'programme.json'
PROPOSAL_FILE = USER / 'proposition.json'
REQUEST_FILE = USER / 'demande.json'
DECISIONS = ('PROGRESSER', 'RÉPÉTER', 'ALLÉGER')
STAGE_KEYS = ('niveau', 'semaine', 'bilan_precedent', 'problemes', 'priorite')


def day(s):
    try:
        return date.fromisoformat(str(s))
    except ValueError:
        return None


def monday(d):
    return d - timedelta(days=d.weekday())


def zone_bounds(ath):
    hmax, hrest, lthr = ath.get('fc_max'), ath.get('fc_repos'), ath.get('fc_seuil')
    method = (ath.get('methode_zones') or 'fc_max').lower()
    if method == 'seuil' and lthr:
        b = [lthr * f for f in (0.85, 0.90, 0.95, 1.00)]
    elif method == 'karvonen' and hmax and hrest:
        b = [hrest + (hmax - hrest) * f for f in (0.60, 0.70, 0.80, 0.90)]
    elif hmax:
        b = [hmax * f for f in (0.60, 0.70, 0.80, 0.90)]
    else:
        return None
    b = [round(x) for x in b]
    return {'Z1': f'< {b[0]}', 'Z2': f'{b[0]}–{b[1]}', 'Z3': f'{b[1]}–{b[2]}', 'Z4': f'{b[2]}–{b[3]}', 'Z5': f'≥ {b[3]}', 'unite': 'bpm', 'methode': method}


# ----------------------------------------------------------------------------- validation
def validate(plan):
    """Retourne (erreurs, avertissements). Les erreurs bloquent l'enregistrement, pas les avertissements."""
    err, warn = [], []
    if not isinstance(plan, dict):
        return ['le plan doit être un objet JSON'], warn
    if plan.get('version') not in (1, 2):
        err.append('version : 2 attendu')
    for k in ('titre', 'objectif'):
        if not isinstance(plan.get(k), str) or not plan[k].strip():
            err.append(f'{k} : texte obligatoire')
    start = day(plan.get('startDate'))
    if not start:
        err.append('startDate : date AAAA-MM-JJ obligatoire')
    elif start.weekday() != 0:
        err.append('startDate : doit être un lundi')
    sessions = plan.get('sessions')
    if not isinstance(sessions, list) or not sessions:
        return err + ['sessions : liste non vide obligatoire'], warn
    if len(sessions) > 400:
        err.append('sessions : 400 séances au maximum')
    ids = set(); per_week = {}; per_day = {}
    for i, s in enumerate(sessions):
        tag = f"séance {i + 1} ({s.get('date', '?') if isinstance(s, dict) else '?'})"
        if not isinstance(s, dict):
            err.append(f'{tag} : objet attendu'); continue
        d = day(s.get('date'))
        if not d:
            err.append(f'{tag} : date AAAA-MM-JJ obligatoire'); continue
        if not isinstance(s.get('id'), str) or not s['id'] or len(s['id']) > 80:
            err.append(f'{tag} : id (texte, 80 caractères max) obligatoire')
        elif s['id'] in ids:
            err.append(f"{tag} : id en double ({s['id']})")
        ids.add(s.get('id'))
        if s.get('type') not in TYPES:
            err.append(f"{tag} : type inconnu ({s.get('type')}) — attendus : {', '.join(TYPES)}")
        if not isinstance(s.get('title'), str) or not s['title'].strip() or len(s['title']) > 80:
            err.append(f'{tag} : title obligatoire (80 caractères max)')
        m = s.get('minutes')
        if not isinstance(m, (int, float)) or not 5 <= m <= 300:
            err.append(f'{tag} : minutes entre 5 et 300'); m = 0
        mc = s.get('minutes_course')
        if mc is not None and (not isinstance(mc, (int, float)) or not 0 <= mc <= (m or 300)):
            err.append(f'{tag} : minutes_course (minutes de course effective) entre 0 et la durée totale')
        if s.get('status', 'planned') not in STATUS:
            err.append(f"{tag} : status inconnu ({s.get('status')})")
        for k, limit in (('notes', 800), ('pourquoi', 500)):
            if s.get(k) is not None and (not isinstance(s[k], str) or len(s[k]) > limit):
                err.append(f'{tag} : {k} doit être un texte de {limit} caractères max')
        steps = s.get('etapes')
        if steps is not None:
            if not isinstance(steps, list) or len(steps) > 12 or not all(isinstance(x, dict) and isinstance(x.get('label'), str) for x in steps):
                err.append(f'{tag} : etapes = liste (12 max) d\'objets {{label, minutes, detail}}')
            elif sum(x.get('minutes') or 0 for x in steps) and abs(sum(x.get('minutes') or 0 for x in steps) - m) > 5:
                warn.append(f'{tag} : la somme des étapes ne correspond pas à la durée ({m} min)')
        if s.get('cible') is not None and not isinstance(s['cible'], dict):
            err.append(f'{tag} : cible doit être un objet')
        running = s.get('type') not in ('renfo', 'marche')
        if running:  # charge = minutes de course effective quand elles sont précisées (hors marche et renforcement)
            eff = mc if isinstance(mc, (int, float)) and 0 <= mc <= (m or 300) else m
            per_week.setdefault(monday(d), []).append((d, eff, s.get('type')))
        per_day.setdefault(d, []).append(s)
    # garde-fous d'entraînement (avertissements)
    for d, lst in per_day.items():
        if len(lst) > 1:
            warn.append(f'{d} : {len(lst)} séances le même jour')
    weeks = sorted(per_week); prev = None
    hard = {'fractionne', 'tempo', 'course'}
    for w in weeks:
        lst = sorted(per_week[w]); total = sum(m for _, m, _ in lst)
        if len(lst) > 5:
            warn.append(f'semaine du {w} : {len(lst)} séances de course, beaucoup pour un débutant')
        longest = max(m for _, m, _ in lst)
        if len(lst) >= 3 and longest > total * 0.5:
            warn.append(f'semaine du {w} : la plus longue séance pèse plus de la moitié du volume')
        if prev and prev[1] >= 40 and total > prev[1] * 1.1 and (w - prev[0]).days == 7:
            warn.append(f'semaine du {w} : +{round((total / prev[1] - 1) * 100)} % de minutes de course par rapport à la précédente (plafond +10 % environ)')
        hd = [d for d, _, t in lst if t in hard]
        if len(hd) > 2:
            warn.append(f'semaine du {w} : {len(hd)} séances intenses')
        for a, b in zip(hd, hd[1:]):
            if (b - a).days == 1:
                warn.append(f'{a} et {b} : deux séances intenses deux jours de suite')
        prev = (w, total)
    if plan.get('cadre') is not None and not isinstance(plan['cadre'], dict):
        err.append('cadre : objet attendu')
    if plan.get('bilans') is not None and not isinstance(plan['bilans'], list):
        err.append('bilans : liste attendue')
    if plan.get('point_etape') is not None and not isinstance(plan['point_etape'], dict):
        err.append('point_etape : objet attendu')
    for wk in plan.get('semaines') or []:
        if not isinstance(wk, dict) or not day(wk.get('debut')) or day(wk['debut']).weekday() != 0:
            err.append('semaines : chaque entrée doit avoir un champ debut (lundi, AAAA-MM-JJ)')
    return err, warn


def apply(plan, keep_context=True):
    old = read_json(PLAN_FILE, None)
    if keep_context and isinstance(old, dict):  # le cadre, les bilans et le point d'étape survivent à un nouveau plan
        for k in ('cadre', 'bilans', 'point_etape', 'mode'):
            if k not in plan and old.get(k) is not None:
                plan[k] = old[k]
    if isinstance(old, dict) and old.get('sessions'):
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        write_json(USER / 'backups' / f'programme-{stamp}.json', old)
        done = {s.get('id'): s for s in old['sessions'] if isinstance(s, dict)}
        for s in plan['sessions']:  # une séance déjà faite ou passée garde son état si le plan la reprend telle quelle
            o = done.get(s.get('id'))
            if o and o.get('date') == s.get('date') and o.get('status') in ('done', 'skipped') and s.get('status', 'planned') == 'planned':
                s['status'] = o['status']; s['activityId'] = o.get('activityId')
    now = datetime.now().astimezone().isoformat(timespec='seconds')
    plan.setdefault('createdAt', now); plan['maj'] = now; plan['version'] = 2
    for s in plan['sessions']:
        s.setdefault('status', 'planned'); s.setdefault('activityId', None)
    plan['sessions'].sort(key=lambda s: s['date'])
    write_json(PLAN_FILE, plan)


# ----------------------------------------------------------------------------- proposition hebdomadaire
def merge_week(plan, prop, today):
    """Plan + semaine proposée : les séances prévues de la semaine sont remplacées, les séances faites,
    passées ou déjà échues restent telles quelles."""
    start = day(prop['semaine']['debut']); end = start + timedelta(days=6)
    keep = [s for s in plan.get('sessions') or [] if not (start <= (day(s.get('date')) or date.min) <= end
            and s.get('status', 'planned') == 'planned' and s.get('date', '') >= today.isoformat())]
    taken = {s.get('id') for s in keep}
    new = [dict(s) for s in prop['sessions'] if s.get('id') not in taken]
    merged = {**plan, 'sessions': keep + new}
    weeks = [w for w in plan.get('semaines') or [] if isinstance(w, dict) and w.get('debut') != prop['semaine']['debut']]
    merged['semaines'] = sorted(weeks + [prop['semaine']], key=lambda w: w.get('debut', ''))
    return merged


def validate_proposal(prop, plan, today):
    err, warn = [], []
    if not isinstance(prop, dict):
        return ['la proposition doit être un objet JSON'], warn
    wk = prop.get('semaine')
    if not isinstance(wk, dict) or not day(wk.get('debut')) or day(wk['debut']).weekday() != 0:
        return ['semaine : objet {debut (lundi AAAA-MM-JJ), theme, note} obligatoire'], warn
    if not isinstance(wk.get('theme'), str) or not wk['theme'].strip():
        err.append('semaine.theme : texte obligatoire')
    if prop.get('decision') not in DECISIONS:
        err.append(f"decision : {' | '.join(DECISIONS)}")
    for k, limit in (('justification', 1200), ('bilan', 2000)):
        if not isinstance(prop.get(k), str) or not prop[k].strip() or len(prop[k]) > limit:
            err.append(f'{k} : texte obligatoire ({limit} caractères max)')
    pe = prop.get('point_etape')
    if not isinstance(pe, dict) or any(not isinstance(pe.get(k), str) or not pe[k].strip() for k in STAGE_KEYS):
        err.append(f"point_etape : objet avec les cinq lignes {', '.join(STAGE_KEYS)}")
    ss = prop.get('sessions')
    if not isinstance(ss, list) or not ss:
        return err + ['sessions : liste non vide obligatoire'], warn
    start = day(wk['debut'])
    for s in ss:
        d = day(s.get('date')) if isinstance(s, dict) else None
        if d and not start <= d <= start + timedelta(days=6):
            err.append(f"séance {s.get('id')} ({s.get('date')}) : hors de la semaine du {wk['debut']}")
        if d and d < today:
            err.append(f"séance {s.get('id')} ({s.get('date')}) : date passée")
    if not isinstance(plan, dict) or not plan.get('sessions'):
        return err + ['aucun programme enregistré : utiliser programme-apply pour créer le plan'], warn
    if err:
        return err, warn
    e2, w2 = validate(merge_week(plan, prop, today))
    return err + e2, warn + w2


def pending_request(today=None):
    """Demande envoyée depuis le dashboard qui n'a pas encore reçu de proposition."""
    dem = read_json(REQUEST_FILE, None)
    if not isinstance(dem, dict) or not dem.get('id'):
        return None
    prop = read_json(PROPOSAL_FILE, None)
    if isinstance(prop, dict) and prop.get('demandeId') == dem['id']:
        return None
    return dem


def propose(prop):
    today = datetime.now().astimezone().date()
    dem = pending_request(today)
    now = datetime.now().astimezone()
    for s in prop['sessions']:
        s['status'] = 'planned'; s['activityId'] = None
    prop.update({'id': 'p-' + now.strftime('%Y%m%d-%H%M%S'), 'creeLe': now.isoformat(timespec='seconds'), 'statut': 'proposee',
                 'demandeId': dem['id'] if dem else None, 'version': 1})
    old = read_json(PROPOSAL_FILE, None)
    if isinstance(old, dict) and old.get('statut') == 'proposee':
        write_json(USER / 'backups' / f"proposition-{old.get('id', 'ancienne')}.json", old)
    write_json(PROPOSAL_FILE, prop)
    return prop


def accept(prop_id=None):
    prop = read_json(PROPOSAL_FILE, None)
    if not isinstance(prop, dict) or prop.get('statut') != 'proposee':
        return ['aucune proposition en attente'], []
    if prop_id and prop_id != prop.get('id'):
        return [f"la proposition en attente est {prop.get('id')}, pas {prop_id}"], []
    today = datetime.now().astimezone().date()
    plan = read_json(PLAN_FILE, None)
    err, warn = validate_proposal(prop, plan, today)
    if err:
        return err, warn
    merged = merge_week(plan, prop, today)
    now = datetime.now().astimezone().isoformat(timespec='seconds')
    entry = {k: prop.get(k) for k in ('decision', 'justification', 'bilan', 'point_etape')}
    entry.update({'semaine': prop['semaine']['debut'], 'propositionId': prop['id'], 'demandeId': prop.get('demandeId'), 'appliqueLe': now})
    merged['bilans'] = [b for b in merged.get('bilans') or [] if b.get('semaine') != entry['semaine']] + [entry]
    merged['point_etape'] = prop['point_etape']
    apply(merged)
    prop.update({'statut': 'appliquee', 'appliqueeLe': now})
    write_json(PROPOSAL_FILE, prop)
    return [], warn


# ----------------------------------------------------------------------------- lecture
def light_run(a):
    z = a.get('temps_zones_fc_secondes'); tot = sum(z) if z else 0
    r = a.get('ressenti') or {}
    return {'id': a['id'], 'date': local_dt(a['date_debut']).strftime('%Y-%m-%d'), 'km': round((a.get('distance_metres') or 0) / 1000, 2),
            'minutes': round((a.get('duree_secondes') or 0) / 60), 'allure_sec_km': a.get('allure_moyenne_sec_km'),
            'fc_moyenne_bpm': a.get('fc_moyenne_bpm'), 'part_zones_1_2_pct': round((z[0] + z[1]) / tot * 100) if tot else None,
            'part_zones_4_5_pct': round((z[3] + z[4]) / tot * 100) if tot else None, 'derive_cardiaque_pct': a.get('derive_cardiaque_pct'),
            'marche_minutes': round((a.get('marche_secondes') or 0) / 60, 1), 'type_seance': r.get('type_seance'), 'effort_percu_sur_10': r.get('rpe'),
            'note': r.get('note')}


def plan_summary(plan, runs, today):
    if not isinstance(plan, dict) or not plan.get('sessions'):
        return None
    ss = sorted(plan['sessions'], key=lambda s: s.get('date', ''))
    past = [s for s in ss if s.get('date', '') < today.isoformat()]
    done = [s for s in ss if s.get('status') == 'done']
    by_day = {}
    for a in runs:
        by_day.setdefault(local_dt(a['date_debut']).strftime('%Y-%m-%d'), []).append(a)
    for s in past:  # une sortie le jour prévu compte comme faite même si le dashboard ne l'a pas encore associée
        if s.get('status') == 'planned' and by_day.get(s['date']):
            s['_faite_selon_sorties'] = True
    missed = [s for s in past if s.get('status') == 'planned' and not s.get('_faite_selon_sorties')]
    return {'titre': plan.get('titre'), 'objectif': plan.get('objectif'), 'auteur': plan.get('auteur'), 'resume': plan.get('resume'),
            'debut': plan.get('startDate'), 'fin': ss[-1]['date'], 'mis_a_jour': plan.get('maj'), 'nombre_seances': len(ss),
            'faites': len(done) + sum(1 for s in past if s.get('_faite_selon_sorties')), 'passees_volontairement': sum(1 for s in ss if s.get('status') == 'skipped'),
            'manquees': [{'date': s['date'], 'title': s.get('title')} for s in missed][-10:],
            'semaines': plan.get('semaines'),
            'a_venir': [{k: s.get(k) for k in ('id', 'date', 'type', 'title', 'minutes', 'minutes_course', 'distance_km', 'cible', 'etapes', 'notes', 'pourquoi')} for s in ss if s.get('date', '') >= today.isoformat()]}


def context():
    today = datetime.now().astimezone().date()
    ath = load_athlete(); acts = load_activities()
    runs = [a for a in acts if a.get('course') and a.get('date_debut') and a.get('duree_secondes')]
    weeks = []
    for i in range(8, -1, -1):
        w = monday(today) - timedelta(days=7 * i)
        lst = [a for a in runs if w <= local_dt(a['date_debut']).date() < w + timedelta(days=7)]
        weeks.append({'lundi': w.isoformat(), 'sorties': len(lst), 'km': round(sum(a.get('distance_metres') or 0 for a in lst) / 1000, 1),
                      'minutes': round(sum(a['duree_secondes'] for a in lst) / 60),
                      'plus_longue_km': round(max((a.get('distance_metres') or 0 for a in lst), default=0) / 1000, 1), 'en_cours': i == 0})
    easy = [a['allure_moyenne_sec_km'] for a in runs[-12:] if a.get('allure_moyenne_sec_km') and a.get('temps_zones_fc_secondes')
            and sum(a['temps_zones_fc_secondes']) and (a['temps_zones_fc_secondes'][0] + a['temps_zones_fc_secondes'][1]) / sum(a['temps_zones_fc_secondes']) >= 0.6]
    best = {}
    for a in runs:
        if (today - local_dt(a['date_debut']).date()).days <= 120:
            for e in a.get('meilleurs_efforts') or []:
                if e['nom'] not in best or e['duree_secondes'] < best[e['nom']]['duree_secondes']:
                    best[e['nom']] = {'duree_secondes': e['duree_secondes'], 'allure_sec_km': e['allure_sec_km'], 'date': local_dt(a['date_debut']).strftime('%Y-%m-%d')}
    health = load_health(); last14 = [health[k] for k in sorted(health)[-14:]]
    sleep = [d['sommeil']['sommeil_secondes'] / 3600 for d in last14 if d.get('sommeil')]
    rhr = [d['fc_repos_nuit_bpm'] for d in last14 if d.get('fc_repos_nuit_bpm')]
    gap = (today - local_dt(runs[-1]['date_debut']).date()).days if runs else None
    plan = load_user().get('programme')
    plan = plan if isinstance(plan, dict) else None
    return {
        'aujourd_hui': today.isoformat(), 'jour': ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'][today.weekday()],
        'profil': {k: ath.get(k) for k in ('prenom', 'annee_naissance', 'poids_kg', 'fc_max', 'fc_repos', 'fc_seuil', 'objectif_km_semaine')},
        'zones_cardiaques': zone_bounds(ath), 'objectif_course': ath.get('objectif_course'),
        'historique': {'premiere_sortie': local_dt(runs[0]['date_debut']).strftime('%Y-%m-%d') if runs else None, 'nombre_sorties': len(runs),
                       'jours_depuis_derniere_sortie': gap, 'semaines': weeks},
        'reperes': {'allure_facile_observee_sec_km': round(statistics.median(easy)) if easy else None,
                    'note_allure_facile': 'médiane des sorties récentes passées à 60 % ou plus en zones 1–2 ; absente si aucune',
                    'meilleurs_efforts_120_jours': best},
        'sorties_recentes': [light_run(a) for a in runs[-8:]],
        'sante_14_jours': {'sommeil_moyen_heures': round(statistics.fmean(sleep), 1) if sleep else None, 'nuits_enregistrees': len(sleep),
                           'fc_repos_nuit_moyenne_bpm': round(statistics.fmean(rhr), 1) if rhr else None},
        'programme_actuel': plan_summary(plan, runs, today),
        'cadre_programme': (plan or {}).get('cadre'),
        'point_etape': (plan or {}).get('point_etape'),
        'bilans_precedents': ((plan or {}).get('bilans') or [])[-6:],
        'demande_en_attente': pending_request(today),
        'proposition': read_json(PROPOSAL_FILE, None),
        'semaine_a_proposer': (monday(today) + timedelta(days=7)).isoformat(),
        'types_de_seance': TYPES,
    }


TEMPLATE = {
    'version': 2, 'mode': 'hebdomadaire', 'titre': 'Endurance puis 10 km', 'objectif': 'Développer l\'endurance ; 10 km sous 60 min ensuite.', 'auteur': 'hermes',
    'resume': 'Une semaine détaillée à la fois, décidée après bilan (PROGRESSER, RÉPÉTER ou ALLÉGER).',
    'startDate': '2026-11-23',
    'semaines': [{'debut': '2026-11-23', 'theme': 'Installer la régularité', 'note': 'Plafond 90 min de course effective.'}],
    'sessions': [
        {'id': 'w01-jeu', 'date': '2026-11-26', 'type': 'facile', 'title': 'Footing facile', 'minutes': 30, 'minutes_course': 20,
         'cible': {'rpe': 3, 'texte': 'Conversation facile, phrases complètes.'},
         'etapes': [{'label': 'Marche active', 'minutes': 5, 'detail': 'échauffement'},
                    {'label': 'Course facile', 'minutes': 20, 'detail': 'départ très progressif'},
                    {'label': 'Marche', 'minutes': 5, 'detail': 'retour au calme'}],
         'notes': 'Ralentir, voire marcher si nécessaire.', 'pourquoi': 'Régularité.'},
    ],
}
PROPOSAL_TEMPLATE = {
    'semaine': {'debut': '2026-11-30', 'theme': 'Consolidation', 'note': 'Plafond : 95 min de course effective.'},
    'decision': 'RÉPÉTER', 'justification': 'Pourquoi cette décision, en s\'appuyant sur le bilan et les règles du cadre.',
    'bilan': 'Ce qui était prévu, ce qui a été fait, sensations, douleurs, sommeil.',
    'point_etape': {'niveau': '…', 'semaine': '2 — 30 novembre au 6 décembre 2026', 'bilan_precedent': '…', 'problemes': '…', 'priorite': '…'},
    'sessions': [TEMPLATE['sessions'][0] | {'id': 'w02-mar', 'date': '2026-12-01'}],
}


def read_plan(arg):
    raw = sys.stdin.read() if arg == '-' else open(arg, encoding='utf-8').read()
    return json.loads(raw)


def main():
    verb = sys.argv[1] if len(sys.argv) > 1 else 'show'
    dump = lambda o: print(json.dumps(o, ensure_ascii=False, indent=2))  # noqa: E731
    if verb == 'context':
        return dump(context())
    if verb == 'template':
        return dump(TEMPLATE)
    if verb == 'proposal-template':
        return dump(PROPOSAL_TEMPLATE)
    if verb == 'pending':
        dem = pending_request()
        if dem:
            dump(dem)
        return
    if verb == 'accept':
        err, warn = accept(sys.argv[2] if len(sys.argv) > 2 else None)
        dump({'ok': not err, 'erreurs': err, 'avertissements': warn}); sys.exit(1 if err else 0)
    if verb in ('propose', 'check-proposal') and len(sys.argv) > 2:
        try:
            prop = read_plan(sys.argv[2])
        except (OSError, ValueError) as e:
            dump({'ok': False, 'erreurs': [f'lecture impossible : {e}']}); sys.exit(1)
        today = datetime.now().astimezone().date()
        err, warn = validate_proposal(prop, read_json(PLAN_FILE, None), today)
        if err:
            dump({'ok': False, 'erreurs': err, 'avertissements': warn}); sys.exit(1)
        if verb == 'propose':
            prop = propose(prop)
        return dump({'ok': True, 'enregistre': verb == 'propose', 'id': prop.get('id'), 'demandeId': prop.get('demandeId'),
                     'semaine': prop['semaine']['debut'], 'seances': len(prop['sessions']), 'avertissements': warn})
    if verb == 'show':
        today = datetime.now().astimezone().date()
        runs = [a for a in load_activities() if a.get('course') and a.get('date_debut')]
        s = plan_summary(load_user().get('programme'), runs, today)
        return dump(s or {'programme': None, 'note': 'Aucun programme enregistré.'})
    if verb in ('validate', 'apply') and len(sys.argv) > 2:
        try:
            plan = read_plan(sys.argv[2])
        except (OSError, ValueError) as e:
            dump({'ok': False, 'erreurs': [f'lecture impossible : {e}']}); sys.exit(1)
        err, warn = validate(plan)
        if err:
            dump({'ok': False, 'erreurs': err, 'avertissements': warn}); sys.exit(1)
        if verb == 'apply':
            apply(plan)
        ss = plan['sessions']
        return dump({'ok': True, 'enregistre': verb == 'apply', 'seances': len(ss), 'du': min(s['date'] for s in ss), 'au': max(s['date'] for s in ss),
                     'avertissements': warn})
    print(__doc__); sys.exit(2)


if __name__ == '__main__':
    main()
