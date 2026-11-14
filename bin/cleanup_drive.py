#!/usr/bin/env python3
"""Purge only verified, unused sidecars for successfully imported FIT activities.

Normal mode is deliberately a dry run. `run --apply` is used by running.sh only after
rclone copy and a clean parse. Google Drive files are permanently removed only after
matching local parser hashes, remote MD5 and size; the local raw cache is retained.
`history` is preview-only and never deletes.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent

def env_config():
    values = {}
    path = ROOT / 'running.env'
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    raw = Path(os.environ.get('RAW_DIR') or values.get('RAW_DIR') or ROOT / 'data/raw')
    activities = Path(os.environ.get('ACTIVITIES_DIR') or values.get('ACTIVITIES_DIR') or ROOT / 'data/activities')
    state = Path(os.environ.get('STATE_DIR') or values.get('STATE_DIR') or ROOT / 'state')
    remote = os.environ.get('RCLONE_REMOTE') or values.get('RCLONE_REMOTE') or 'gdrive'
    folder = os.environ.get('DRIVE_FOLDER') or values.get('DRIVE_FOLDER') or 'Health Sync'
    return raw, activities, state, remote, folder

RAW, ACTIVITIES, STATE, REMOTE, FOLDER = env_config()
PROCESSED = STATE / 'processed.json'
ERRORS = STATE / 'errors.json'
BASELINE = STATE / 'drive-cleanup-baseline.json'
RCLONE = os.environ.get('RCLONE_BIN') or shutil.which('rclone') or 'rclone'
SIDECAR_EXTENSIONS = {'.tcx', '.gpx', '.kml', '.csv'}


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def safe_source(rel: str) -> Path | None:
    p = PurePosixPath(str(rel))
    if p.is_absolute() or not p.parts or '..' in p.parts:
        return None
    target = RAW.joinpath(*p.parts).resolve()
    try:
        target.relative_to(RAW.resolve())
    except ValueError:
        return None
    return target


def remote_path(rel: str) -> str:
    root = f'{REMOTE}:{FOLDER.strip("/")}'
    return f'{root}/{PurePosixPath(rel).as_posix()}'


def remote_parent(parent: str) -> str:
    root = f'{REMOTE}:{FOLDER.strip("/")}'
    return root if parent in ('', '.') else f'{root}/{PurePosixPath(parent).as_posix()}'


def run_rclone(args: list[str], timeout: int = 120):
    try:
        return subprocess.run([RCLONE, *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def remote_index(rels: set[str]):
    """List each relevant parent once with Drive MD5s; never emits file names."""
    grouped: dict[str, list[str]] = {}
    for rel in rels:
        parent = PurePosixPath(rel).parent.as_posix()
        grouped.setdefault(parent, []).append(rel)
    index = {}; unresolved = set(); absent = set()
    for parent, wanted in grouped.items():
        result = run_rclone(['lsjson', remote_parent(parent), '--files-only', '--hash', '--hash-type', 'md5'])
        if result is None or result.returncode:
            unresolved.update(wanted); continue
        try:
            items = json.loads(result.stdout)
            by_name = {}
            ambiguous = set()
            for item in items:
                if not isinstance(item, dict) or item.get('IsDir'):
                    continue
                name = item.get('Name')
                if name in by_name:
                    ambiguous.add(name)
                else:
                    by_name[name] = item
            for rel in wanted:
                name = PurePosixPath(rel).name
                item = by_name.get(name)
                if name in ambiguous:
                    unresolved.add(rel)
                elif item is None:
                    absent.add(rel)
                else:
                    index[rel] = item
        except (ValueError, TypeError):
            unresolved.update(wanted)
    return index, unresolved, absent


def verified_local(rel: str, processed_files: dict):
    path = safe_source(rel)
    if path is None or not path.is_file():
        return None
    expected = processed_files.get(rel)
    if not expected or sha256_file(path) != expected:
        return None
    return path


def verified_remote(rel: str, local: Path, remote_info: dict | None):
    if not isinstance(remote_info, dict) or remote_info.get('IsDir'):
        return False
    hashes = remote_info.get('Hashes') or {}
    remote_md5 = (hashes.get('md5') or hashes.get('MD5') or '').lower()
    return bool(remote_md5) and remote_info.get('Size') == local.stat().st_size and remote_md5 == md5_file(local)


def valid_group_activities(processed_files: dict, require_use_metadata: bool = True):
    activities = []
    used_anywhere = set()
    for p in ACTIVITIES.glob('*.json'):
        a = read_json(p, None)
        if not isinstance(a, dict):
            continue
        sources = a.get('fichiers_sources')
        used = a.get('fichiers_sources_utilises')
        if isinstance(sources, list) and isinstance(used, list):
            used_anywhere.update(str(x) for x in used)
            activities.append(a)
        elif require_use_metadata and isinstance(sources, list) and any(PurePosixPath(str(x)).suffix.lower() == '.fit' for x in sources):
            return None, None
    return activities, used_anywhere


def candidates_for(processed_files: dict, fit_filter: set[str] | None):
    activities, used_anywhere = valid_group_activities(processed_files)
    if activities is None:
        return None
    found: dict[str, set[str]] = {}
    for a in activities:
        sources = [str(x) for x in a.get('fichiers_sources', [])]
        fits = [x for x in sources if PurePosixPath(x).suffix.lower() == '.fit']
        if not fits or (fit_filter is not None and not any(x in fit_filter for x in fits)):
            continue
        if not all(x in processed_files for x in fits):
            continue
        for rel in sources:
            if PurePosixPath(rel).suffix.lower() not in SIDECAR_EXTENSIONS:
                continue
            if rel not in a.get('fichiers_sources_utilises', []) and rel not in used_anywhere:
                found.setdefault(rel, set()).update(fits)
    return [(rel, sorted(fits)) for rel, fits in sorted(found.items())]


def verify_candidate(rel: str, processed_files: dict):
    local = verified_local(rel, processed_files)
    if local is None:
        return 'local_copy_not_verified', 0
    status, info = stat_remote(rel)
    if status != 'ok':
        return status, 0
    remote_md5 = ((info.get('Hashes') or {}).get('md5') or (info.get('Hashes') or {}).get('MD5') or '').lower()
    if info.get('Size') != local.stat().st_size or remote_md5 != md5_file(local):
        return 'remote_does_not_match_local', 0
    return 'verified', local.stat().st_size


def load_errors():
    errors = read_json(ERRORS, None)
    return errors if isinstance(errors, list) else [{'error': 'invalid parser error state'}]


def save_baseline():
    current = read_json(PROCESSED, {})
    files = current.get('files') if isinstance(current, dict) else None
    if not isinstance(files, dict):
        print('Cleanup baseline not created: no processed manifest.')
        return 1
    if BASELINE.exists():
        print('Cleanup baseline already pending; preserving it.')
        return 0
    fits = {str(k): str(v) for k, v in files.items() if PurePosixPath(str(k)).suffix.lower() == '.fit'}
    tmp = BASELINE.with_suffix('.tmp')
    tmp.write_text(json.dumps({'fit_hashes': fits, 'created_at': datetime.now(timezone.utc).isoformat()}, indent=2), encoding='utf-8')
    os.chmod(tmp, 0o600)
    os.replace(tmp, BASELINE)
    print('Cleanup baseline saved for the next sync/parse.')
    return 0


def list_source_fit_hashes(processed_files):
    return {str(k): str(v) for k, v in processed_files.items() if PurePosixPath(str(k)).suffix.lower() == '.fit'}


def verify_fit_group(sources: list[str], processed_files: dict, remote_infos: dict):
    """Confirm every FIT anchor was parsed locally and its remote bytes still match."""
    for rel in sources:
        if PurePosixPath(rel).suffix.lower() != '.fit':
            continue
        local = verified_local(rel, processed_files)
        if local is None or not verified_remote(rel, local, remote_infos.get(rel)):
            return False
    return True


def verify_deleted(rel: str) -> bool:
    path = remote_path(rel)
    parent = path.rsplit('/', 1)[0]
    name = PurePosixPath(rel).name
    result = run_rclone(['lsjson', parent, '--files-only'])
    if result is None or result.returncode:
        return False
    try:
        items = json.loads(result.stdout)
        return not any(x.get('Name') == name for x in items if isinstance(x, dict))
    except (ValueError, TypeError):
        return False


def perform(mode: str, apply: bool = False) -> int:
    if load_errors():
        print('Drive cleanup skipped: parser reported errors; nothing was deleted.')
        return 0
    processed = read_json(PROCESSED, {})
    files = processed.get('files') if isinstance(processed, dict) else None
    if not isinstance(files, dict):
        print('Drive cleanup skipped: processed-file manifest unavailable.')
        return 0

    if mode == 'run':
        baseline = read_json(BASELINE, None)
        if not isinstance(baseline, dict) or not isinstance(baseline.get('fit_hashes'), dict):
            print('Drive cleanup skipped: no pending import baseline.')
            return 0
        old_fits = baseline['fit_hashes']
        now_fits = list_source_fit_hashes(files)
        new_fits = {rel for rel, digest in now_fits.items() if old_fits.get(rel) != digest}
        if not new_fits:
            if apply:
                BASELINE.unlink(missing_ok=True)
            print('Drive cleanup: no new or changed FIT imports.')
            return 0
        candidates = candidates_for(files, new_fits)
    else:
        candidates = candidates_for(files, None)

    if candidates is None:
        print('Drive cleanup skipped: parser source-use metadata is missing; nothing was deleted.')
        return 0
    if not candidates:
        if mode == 'run' and apply:
            BASELINE.unlink(missing_ok=True)
        print('Drive cleanup: no unused sidecars associated with eligible FIT files.')
        return 0

    verify_paths = {rel for rel, fits in candidates for rel in [*fits, rel]}
    remote_infos, remote_unresolved, remote_absent = remote_index(verify_paths)
    verified = []; unresolved = 0; total_bytes = 0; fit_check_cache = {}
    for rel, fit_sources in candidates:
        if mode == 'run' and not any(x in new_fits for x in fit_sources):
            continue
        if rel in remote_absent:
            continue
        if rel in remote_unresolved or any(x in remote_absent or x in remote_unresolved for x in fit_sources):
            unresolved += 1
            continue
        fit_key = tuple(fit_sources)
        if fit_key not in fit_check_cache:
            fit_check_cache[fit_key] = verify_fit_group(fit_sources, files, remote_infos)
        if not fit_check_cache[fit_key]:
            unresolved += 1
            continue
        local = verified_local(rel, files)
        info = remote_infos.get(rel)
        if local is None or not verified_remote(rel, local, info):
            unresolved += 1
            continue
        size = local.stat().st_size
        verified.append((rel, size)); total_bytes += size

    if mode == 'history' and not apply:
        print(f'Historical preview only: {len(verified)} permanently removable sidecar(s), {total_bytes} bytes; {unresolved} candidate(s) could not be safely verified. No files deleted.')
        return 0
    if mode == 'run' and not apply:
        print(f'Dry run: {len(verified)} sidecar(s) would be permanently deleted for newly imported FIT(s), {total_bytes} bytes; {unresolved} could not be safely verified. No files deleted.')
        return 0

    attempted = []
    deleted = 0; failed = unresolved
    for position, (rel, _size) in enumerate(verified):
        local = verified_local(rel, files)
        if local is None:
            failed += 1
            continue
        # Backend-specific Drive flags belong after the rclone subcommand.
        result = run_rclone(['deletefile', '--drive-use-trash=false', remote_path(rel)])
        if result is None or result.returncode != 0:
            if result is not None and ('ACCESS_TOKEN_SCOPE_INSUFFICIENT' in result.stderr or 'insufficient authentication scopes' in result.stderr.lower()):
                print('Drive deletion blocked: Google OAuth lacks delete permission; stopping without retrying remaining candidates.')
                failed += len(verified) - position
                break
            failed += 1
        else:
            attempted.append(rel)

    # Verify the complete batch with one listing per parent directory.
    if attempted:
        _, verify_unresolved, verify_absent = remote_index(set(attempted))
        deleted += sum(rel in verify_absent for rel in attempted)
        failed += sum(rel in verify_unresolved or rel not in verify_absent for rel in attempted)
    if mode == 'run' and failed == 0:
        BASELINE.unlink(missing_ok=True)
    label = 'historical ' if mode == 'history' else ''
    print(f'Permanent Drive cleanup: {deleted} {label}sidecar(s) deleted and verified; {failed} item(s) unresolved; local raw copies retained.')
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('snapshot', 'run', 'history'))
    parser.add_argument('--apply', action='store_true', help='permanently delete only verified sidecars for newly imported FIT files')
    args = parser.parse_args()
    if args.mode == 'snapshot':
        if args.apply:
            parser.error('--apply is not valid with snapshot')
        return save_baseline()
    if args.mode == 'history' and args.apply and os.environ.get('ALLOW_PERMANENT_HISTORY_CLEANUP') != 'YES':
        parser.error('history --apply requires ALLOW_PERMANENT_HISTORY_CLEANUP=YES')
    return perform(args.mode, apply=args.apply)


if __name__ == '__main__':
    sys.exit(main())
