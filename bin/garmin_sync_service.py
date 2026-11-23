#!/usr/bin/env python3
"""Systemd socket-activated Garmin sync worker for ALLURE."""
import subprocess
import sys

PROFILES = {"maxence", "anais"}
ROOT = "/home/dietpi/.hermes/running"


def main() -> int:
    profile = sys.stdin.buffer.readline(32).decode("ascii", "strict").strip()
    if profile not in PROFILES:
        print("ERREUR: profil refusé", flush=True)
        return 2
    result = subprocess.run(
        [sys.executable, f"{ROOT}/bin/garmin_sync.py", profile],
        capture_output=True, text=True, timeout=300,
    )
    if result.returncode == 0:
        print("OK: Garmin synchronisé", flush=True)
        return 0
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
