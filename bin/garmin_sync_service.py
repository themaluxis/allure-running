#!/usr/bin/env python3
"""Systemd socket-activated Garmin sync worker for ALLURE."""
import json
import subprocess
import sys

PROFILES = {"maxence", "anais"}
ROOT = "/home/dietpi/.hermes/running"
GARMIN_PYTHON = "/home/dietpi/.local/share/uv/tools/garmin-mcp/bin/python"


def main() -> int:
    profile = sys.stdin.buffer.readline(32).decode("ascii", "strict").strip()
    action = sys.stdin.buffer.readline(32).decode("ascii", "strict").strip() or "sync"
    if profile not in PROFILES:
        print("ERREUR: profil refusé", flush=True)
        return 2
    if action == "push-program":
        try:
            result = subprocess.run(
                [GARMIN_PYTHON, f"{ROOT}/bin/garmin_program_push.py", profile],
                capture_output=True, text=True, timeout=240,
            )
        except Exception:
            print(json.dumps({"ok": False, "profile": profile, "error": "worker_failed"}), flush=True)
            return 1
        payload = result.stdout.strip()
        if not payload:
            payload = json.dumps({"ok": False, "profile": profile, "error": "empty_worker_result"})
        print(payload, flush=True)
        try:
            return 0 if result.returncode == 0 and json.loads(payload).get("ok") is True else 1
        except (json.JSONDecodeError, AttributeError):
            return 1
    if action != "sync":
        print("ERREUR: opération refusée", flush=True)
        return 2
    result = subprocess.run(
        [sys.executable, f"{ROOT}/bin/garmin_sync.py", profile],
        capture_output=True, text=True, timeout=300,
    )
    if result.returncode == 0:
        sleep_result = subprocess.run(
            [GARMIN_PYTHON, f"{ROOT}/bin/garmin_sleep_sync.py", profile],
            capture_output=True, text=True, timeout=180,
        )
        if sleep_result.returncode == 0:
            if sleep_result.stdout:
                print(sleep_result.stdout.rstrip(), file=sys.stderr, flush=True)
            print("OK: Garmin activités et sommeil synchronisés", flush=True)
            return 0
        print("ERREUR: synchronisation du sommeil Garmin indisponible", flush=True)
        safe_error = next((line for line in reversed((sleep_result.stderr or "").splitlines())
                           if line.startswith("Garmin sleep sync failed (")), None)
        if safe_error:
            print(safe_error, file=sys.stderr, flush=True)
        return sleep_result.returncode or 1
    print("ERREUR: synchronisation Garmin indisponible; consulter journal systemd", flush=True)
    if result.stderr:
        print(result.stderr.rstrip(), file=sys.stderr, flush=True)
    return result.returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print("ERREUR: worker Garmin interrompu", flush=True)
        raise SystemExit(1)
