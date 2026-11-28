#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
source "$ROOT/running.env"
export RCLONE_REMOTE DRIVE_FOLDER RAW_DIR ACTIVITIES_DIR STATE_DIR
[ -n "${PUBLIC_URL:-}" ] && export PUBLIC_URL
PY="$ROOT/.venv/bin/python"

# ---- profils : `running.sh -p <profil> <verbe>` (ou ALLURE_PROFILE). Sans option : le profil par défaut de
# profiles.json, dont les données restent à la racine. Les autres vivent dans profiles/<profil>/ et n'ont pas de
# synchro Google Drive : leurs fichiers arrivent par `import`.
DEFAULT_PROFILE="$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1])).get("defaut",""))' "$ROOT/profiles.json" 2>/dev/null || true)"
PROFILE="${ALLURE_PROFILE:-$DEFAULT_PROFILE}"
if [ "${1:-}" = "-p" ]; then PROFILE="${2:-}"; shift 2; fi
GARMIN_UPDATE=0
if [ "${1:-}" = "socket-update" ]; then
  # Déclenché par le bouton « Mettre à jour » : le serveur écrit le nom du profil sur la socket.
  IFS= read -r -t 5 PROFILE || PROFILE="$DEFAULT_PROFILE"
  [ -n "$PROFILE" ] || PROFILE="$DEFAULT_PROFILE"
  GARMIN_UPDATE=1
  set -- dashboard
fi
case "$PROFILE" in ''|*[!a-z0-9]*) echo "Profil invalide : $PROFILE" >&2; exit 2;; esac
IMPORT_ONLY=0
if [ -n "$DEFAULT_PROFILE" ] && [ "$PROFILE" != "$DEFAULT_PROFILE" ]; then
  PDIR="$ROOT/profiles/$PROFILE"
  [ -d "$PDIR" ] || { echo "Profil inconnu : $PROFILE" >&2; exit 2; }
  IMPORT_ONLY=1
  export ALLURE_PROFILE="$PROFILE" RAW_DIR="$PDIR/data/raw" ACTIVITIES_DIR="$PDIR/data/activities" STATE_DIR="$PDIR/state" \
         HEALTH_DIR="$PDIR/data/health" WEATHER_DIR="$PDIR/data/weather" ATHLETE_FILE="$PDIR/athlete.json" DASHBOARD_OUT="$PDIR/dashboard.html"
  mkdir -p "$RAW_DIR" "$ACTIVITIES_DIR" "$STATE_DIR/user"
fi
sync_files() { if [ "$IMPORT_ONLY" = 1 ]; then return 0; fi; "$ROOT/bin/sync.sh"; }

# Analyse complète des fichiers déjà reçus : activités, santé, météo (la météo n'est jamais bloquante).
analyse() {
  "$PY" "$ROOT/bin/parse.py" || true
  if [ "$GARMIN_UPDATE" = 1 ]; then
    # A Garmin-triggered refresh must not claim success with stale sleep data.
    "$PY" "$ROOT/bin/health.py"
  else
    "$PY" "$ROOT/bin/health.py" || true
  fi
  "$PY" "$ROOT/bin/weather.py" || true
}

# Une seule synchro / analyse à la fois (bouton du dashboard, minuterie, agent).
case "${1:-}" in
  sync|parse|build|today|week|month|dashboard|import)
    mkdir -p "$STATE_DIR"
    exec 9>"$STATE_DIR/.running.lock"
    flock -w 900 9 || { echo "Une autre mise à jour est en cours depuis trop longtemps." >&2; exit 75; }
    ;;
esac

# Le bouton du dashboard déclenche une synchronisation Garmin dédiée avant le
# parsing ALLURE. La synchro planifiée continue de traiter les autres sources.
if [ "$GARMIN_UPDATE" = 1 ]; then
  "$PY" "$ROOT/bin/garmin_sync_trigger.py" "$PROFILE"
fi

case "${1:-}" in
  sync)
    mkdir -p "$RAW_DIR"
    sync_files
    analyse
    ;;
  import)
    # running.sh [-p profil] import <fichier>... : .fit/.tcx/.gpx, éventuellement .gz ou .zip (export Strava).
    [ $# -ge 2 ] || { echo "Usage: $0 [-p profil] import <fichier>..." >&2; exit 2; }
    shift
    "$PY" "$ROOT/bin/import_file.py" snapshot
    "$PY" "$ROOT/bin/import_file.py" add "$@"
    analyse >/dev/null
    "$PY" "$ROOT/bin/build_dashboard.py" >/dev/null
    "$PY" "$ROOT/bin/import_file.py" report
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
    if [ "$GARMIN_UPDATE" != 1 ]; then sync_files; fi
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
  programme-validate|programme-apply|programme-propose|programme-check-proposal)
    [ -n "${2:-}" ] || { echo "Usage: $0 $1 <fichier.json | ->" >&2; exit 2; }
    "$PY" "$ROOT/bin/programme.py" "${1#programme-}" "$2"
    ;;
  programme-accept)
    # Intègre la proposition de semaine en attente (équivalent du bouton « Appliquer » du dashboard).
    "$PY" "$ROOT/bin/programme.py" accept ${2:+"$2"}
    ;;
  programme-proposal-template)
    "$PY" "$ROOT/bin/programme.py" proposal-template
    ;;
  coach-pending)
    # Bilan envoyé depuis le dashboard sans proposition en retour : JSON, ou rien.
    "$PY" "$ROOT/bin/programme.py" pending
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
    printf 'Usage: %s [-p profil] {import|sync|parse|build|today|week|month|last|status|health|notify|coach-context|coach-pending|programme-show|programme-template|programme-validate|programme-apply|programme-proposal-template|programme-check-proposal|programme-propose|programme-accept|check|dashboard|cleanup|cleanup-history}\n' "$0" >&2
    exit 2
    ;;
esac
