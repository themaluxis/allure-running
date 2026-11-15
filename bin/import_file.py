#!/usr/bin/env python3
"""Import manuel de fichiers de sortie (FIT, TCX, GPX ; .gz et .zip acceptés, dont l'export complet Strava).

  import_file.py snapshot            mémorise les sorties connues avant l'import
  import_file.py add <fichier>...    copie les fichiers reconnus dans RAW_DIR/imports (doublons ignorés)
  import_file.py report              résultat : fichiers pris, doublons, refus, nouvelles sorties

Les fichiers sont renommés d'après leur empreinte : renvoyer deux fois le même export ne crée pas de doublon.
"""
import gzip
import hashlib
import json
import sys
import zipfile
from pathlib import Path

from common import RAW_DIR_DEFAULT as RAW, STATE, load_activities, local_dt, read_json, write_json

OK = {'.fit', '.tcx', '.gpx'}
MAX_BYTES = 60 * 1024 * 1024
DEST = RAW / 'imports'
BEFORE = STATE / '.import-avant.json'
RESULT = STATE / '.import-resultat.json'


def store(name, data, res):
    ext = Path(name).suffix.lower()
    if ext not in OK:
        res['refuses'].append({'fichier': name, 'raison': 'format non reconnu (attendu : .fit, .tcx, .gpx)'}); return
    if not data or len(data) > MAX_BYTES:
        res['refuses'].append({'fichier': name, 'raison': 'fichier vide ou trop volumineux'}); return
    if ext in ('.gpx', '.tcx') and not data.lstrip()[:1] == b'<':
        res['refuses'].append({'fichier': name, 'raison': "ce n'est pas un fichier GPX/TCX lisible"}); return
    if ext == '.gpx' and b'<time>' not in data:
        res['refuses'].append({'fichier': name, 'raison': "tracé sans horodatage : ni date, ni durée, ni allure. Dans Strava, utiliser « Exporter l'original » "
                                                          "(ou l'archive complète du compte) plutôt que l'export d'itinéraire."}); return
    h = hashlib.sha256(data).hexdigest()
    DEST.mkdir(parents=True, exist_ok=True)
    known = {p.name.split('_', 1)[0] for p in DEST.iterdir()}
    if h[:16] in known:
        res['doublons'].append(name); return
    safe = ''.join(c if c.isalnum() or c in '-.' else '-' for c in Path(name).stem)[:60] or 'sortie'
    (DEST / f'{h[:16]}_{safe}{ext}').write_bytes(data)
    res['importes'].append(name)


def add(paths):
    res = {'importes': [], 'doublons': [], 'refuses': []}
    for raw in paths:
        p = Path(raw).expanduser()
        try:
            if not p.is_file():
                res['refuses'].append({'fichier': raw, 'raison': 'fichier introuvable'}); continue
            low = p.name.lower()
            if p.name.startswith('._'):
                continue
            if low.endswith('.zip'):
                with zipfile.ZipFile(p) as z:
                    for info in z.infolist():
                        n = Path(info.filename).name; ln = n.lower()
                        if n.startswith('._') or '__MACOSX' in info.filename:
                            continue  # métadonnées ajoutées par macOS quand on compresse un dossier
                        if info.is_dir() or info.file_size > MAX_BYTES or not (Path(ln).suffix in OK or (ln.endswith('.gz') and Path(ln[:-3]).suffix in OK)):
                            continue  # un export Strava contient aussi photos, CSV… : ignorés sans bruit
                        data = z.read(info)
                        store(n[:-3] if ln.endswith('.gz') else n, gzip.decompress(data) if ln.endswith('.gz') else data, res)
            elif low.endswith('.gz'):
                store(p.name[:-3], gzip.decompress(p.read_bytes()), res)
            else:
                store(p.name, p.read_bytes(), res)
        except (OSError, zipfile.BadZipFile, EOFError) as e:
            res['refuses'].append({'fichier': raw, 'raison': f'lecture impossible : {e}'})
    write_json(RESULT, res)


def ids():
    return [a['id'] for a in load_activities(enrich=False)]


def report():
    res = read_json(RESULT, {'importes': [], 'doublons': [], 'refuses': []})
    before = set(read_json(BEFORE, []))
    new = [a for a in load_activities() if a['id'] not in before]
    out = {'fichiers_importes': len(res['importes']), 'doublons_ignores': len(res['doublons']), 'refuses': res['refuses'],
           'nouvelles_activites': [{
               'id': a['id'], 'date': local_dt(a['date_debut']).strftime('%Y-%m-%d %H:%M') if a.get('date_debut') else None, 'type': a.get('type'),
               'course': a.get('course'), 'km': round((a.get('distance_metres') or 0) / 1000, 2), 'minutes': round((a.get('duree_secondes') or 0) / 60, 1),
               'allure_sec_km': a.get('allure_moyenne_sec_km'), 'fc_moyenne_bpm': a.get('fc_moyenne_bpm'), 'gps': a.get('gps')} for a in new],
           'erreurs_analyse': read_json(STATE / 'errors.json', [])}
    if len(out['nouvelles_activites']) > 15:
        out['nouvelles_activites_total'] = len(out['nouvelles_activites']); out['nouvelles_activites'] = out['nouvelles_activites'][-15:]
    print(json.dumps(out, ensure_ascii=False, indent=2))
    for f in (BEFORE, RESULT):
        f.unlink(missing_ok=True)


def main():
    verb = sys.argv[1] if len(sys.argv) > 1 else ''
    if verb == 'snapshot':
        write_json(BEFORE, ids())
    elif verb == 'add' and len(sys.argv) > 2:
        add(sys.argv[2:])
    elif verb == 'report':
        report()
    else:
        print(__doc__); sys.exit(2)


if __name__ == '__main__':
    main()
