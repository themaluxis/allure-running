#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "$0")/.." && pwd)"
source "$ROOT/running.env"
mkdir -p "$RAW_DIR" "$STATE_DIR"
LOG="$STATE_DIR/sync.log"
ERR="$STATE_DIR/errors.json"
NOW="$(date --iso-8601=seconds)"
if ! command -v rclone >/dev/null 2>&1; then
  printf '%s\n' "rclone introuvable" >&2
  exit 1
fi
if rclone copy "${RCLONE_REMOTE}:${DRIVE_FOLDER}" "$RAW_DIR" --create-empty-src-dirs --log-level INFO --log-file "$LOG"; then
  python3 - "$STATE_DIR/sync-state.json" "$NOW" <<'PY'
import json,os,sys
p,now=sys.argv[1:]
d={}
if os.path.exists(p):
 try: d=json.load(open(p))
 except Exception: d={}
d.update(last_sync=now,last_sync_ok=True,last_sync_error=None)
t=os.path.join(os.path.dirname(p),'errors.json')
json.dump(d,open(p,'w'),ensure_ascii=False,indent=2)
json.dump([],open(t,'w'),ensure_ascii=False,indent=2)
PY
else
  RC=$?
  python3 - "$STATE_DIR/sync-state.json" "$STATE_DIR/errors.json" "$NOW" "$RC" <<'PY'
import json,sys
state,err,now,rc=sys.argv[1:]
try: d=json.load(open(state))
except Exception: d={}
d.update(last_sync=now,last_sync_ok=False,last_sync_error=f'rclone copy a échoué (code {rc})')
json.dump(d,open(state,'w'),ensure_ascii=False,indent=2)
try: a=json.load(open(err))
except Exception: a=[]
a.append({'date':now,'erreur':d['last_sync_error']})
json.dump(a,open(err,'w'),ensure_ascii=False,indent=2)
PY
  exit "$RC"
fi
