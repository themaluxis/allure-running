#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
source "$ROOT/running.env"
export RCLONE_REMOTE DRIVE_FOLDER RAW_DIR ACTIVITIES_DIR STATE_DIR
[ -n "${PUBLIC_URL:-}" ] && export PUBLIC_URL
PY="$ROOT/.venv/bin/python"

# Analyse complète des fichiers déjà reçus : activités, santé, météo (la météo n'est jamais bloquante).
analyse() {
  "$PY" "$ROOT/bin/parse.py" || true
  "$PY" "$ROOT/bin/health.py" || true
  "$PY" "$ROOT/bin/weather.py" || true
}

# Une seule synchro / analyse à la fois (bouton du dashboard, minuterie, agent).
case "${1:-}" in
  sync|parse|build|today|week|month|dashboard)
    mkdir -p "$STATE_DIR"
    exec 9>"$STATE_DIR/.running.lock"
    flock -w 900 9 || { echo "Une autre mise à jour est en cours depuis trop longtemps." >&2; exit 75; }
    ;;
esac

case "${1:-}" in
  sync)
    mkdir -p "$RAW_DIR"
    "$ROOT/bin/sync.sh"
    analyse
    ;;
  parse)
    analyse
    ;;
  build)
    # Reconstruit depuis les fichiers déjà reçus, sans synchroniser.
    analyse
    "$PY" "$ROOT/bin/build_dashboard.py"
    ;;
  today|week|month|dashboard)
    "$ROOT/bin/sync.sh"
    analyse
    if [ "$1" = dashboard ]; then
      "$PY" "$ROOT/bin/build_dashboard.py"
    else
      "$PY" "$ROOT/bin/report.py" "$1"
    fi
    ;;
  last|status|health|notify)
    "$PY" "$ROOT/bin/report.py" "$1"
    ;;
  coach-context)
    # Tout ce qu'il faut à l'agent pour construire ou ajuster un programme.
    "$PY" "$ROOT/bin/programme.py" context
    ;;
  programme-show|programme-template)
    "$PY" "$ROOT/bin/programme.py" "${1#programme-}"
    ;;
  programme-validate|programme-apply)
    [ -n "${2:-}" ] || { echo "Usage: $0 $1 <fichier.json | ->" >&2; exit 2; }
    "$PY" "$ROOT/bin/programme.py" "${1#programme-}" "$2"
    ;;
  check)
    "$PY" "$ROOT/bin/check.py"
    ;;
  cleanup)
    # Purge Google Drive : simulation uniquement. La suppression automatique (--apply) est suspendue.
    "$PY" "$ROOT/bin/cleanup_drive.py" run
    ;;
  cleanup-history)
    "$PY" "$ROOT/bin/cleanup_drive.py" history
    ;;
  *)
    printf 'Usage: %s {sync|parse|build|today|week|month|last|status|health|notify|coach-context|programme-show|programme-template|programme-validate|programme-apply|check|dashboard|cleanup|cleanup-history}\n' "$0" >&2
    exit 2
    ;;
esac
