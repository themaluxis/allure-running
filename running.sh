#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
source "$ROOT/running.env"
export RCLONE_REMOTE DRIVE_FOLDER RAW_DIR ACTIVITIES_DIR STATE_DIR
PY="$ROOT/.venv/bin/python"
case "${1:-}" in
  sync)
    mkdir -p "$RAW_DIR" "$STATE_DIR"
    "$ROOT/bin/sync.sh"
    ;;
  parse)
    "$PY" "$ROOT/bin/parse.py"
    ;;
  build)
    # Reconstruit le dashboard à partir des fichiers déjà reçus, sans synchronisation.
    "$PY" "$ROOT/bin/parse.py" || true
    "$PY" "$ROOT/bin/build_dashboard.py"
    ;;
  today|week|month|dashboard)
    "$ROOT/bin/sync.sh"
    "$PY" "$ROOT/bin/parse.py" || true
    if [ "$1" = dashboard ]; then
      "$PY" "$ROOT/bin/build_dashboard.py"
    else
      "$PY" "$ROOT/bin/report.py" "$1"
    fi
    ;;
  last)
    "$PY" "$ROOT/bin/report.py" last
    ;;
  status)
    "$PY" "$ROOT/bin/report.py" status
    ;;
  check)
    "$PY" "$ROOT/bin/check.py"
    ;;
  *)
    printf 'Usage: %s {sync|parse|build|today|week|month|last|status|check|dashboard}\n' "$0" >&2
    exit 2
    ;;
esac
