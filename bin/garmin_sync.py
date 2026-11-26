#!/usr/bin/env python3
"""Fetch recent Garmin activities as TCX exports for an ALLURE profile.

Garmin credentials stay in garminconnect's token store; this module never stores
passwords or token contents. The download is idempotent by Garmin activity ID.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = Path.home() / ".local/share/uv/tools/garmin-mcp/bin/python"
PROFILES = {"maxence": ROOT, "anais": ROOT / "profiles" / "anais"}


def run(profile: str, limit: int = 20) -> int:
    if profile not in PROFILES:
        raise ValueError("Profil ALLURE non autorisé")
    if not 1 <= limit <= 100:
        raise ValueError("limit doit être entre 1 et 100")
    default_store = Path.home() / (".garminconnect_base64" if profile == "maxence" else ".garminconnect-anais_base64")
    fallback_dir = Path.home() / (".garminconnect" if profile == "maxence" else ".garminconnect-anais")
    token_store = Path(os.environ.get(f"GARMIN_TOKEN_STORE_{profile.upper()}",
                                      str(default_store if default_store.is_file() else fallback_dir)))
    if not token_store.exists():
        print(f"Garmin indisponible pour {profile}: jetons absents dans le stockage configuré.", file=sys.stderr)
        return 3
    if token_store.is_file() and token_store.stat().st_size < 512:
        print(f"Garmin indisponible pour {profile}: stockage de jetons invalide.", file=sys.stderr)
        return 3
    out_dir = PROFILES[profile] / "data" / "raw" / "garmin"
    out_dir.mkdir(parents=True, exist_ok=True)
    # Run inside the exact, isolated Garmin MCP environment where garminconnect
    # is already installed. No token is passed on argv or copied to ALLURE.
    code = r'''import base64, json, os, sys, tempfile
from pathlib import Path
from garminconnect import Garmin
profile, out_dir, limit = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
token_store = Path(os.environ["GARMIN_TOKEN_STORE"])
client = Garmin()
# Garmin MCP's private base64 export wraps the garmin_tokens.json payload.
raw_store = token_store.read_text(encoding="utf-8").strip() if token_store.is_file() else None
store_arg = base64.b64decode(raw_store, validate=True).decode("utf-8") if raw_store is not None and token_store.name.endswith("_base64") else raw_store or str(token_store)
print("stage=login", file=sys.stderr)
client.login(tokenstore=store_arg)
rows = []
start = 0
while len(rows) < limit and start < 500:
    print("stage=list", file=sys.stderr)
    page = client.get_activities(start, 100)
    if isinstance(page, dict): page = page.get("activities", [])
    if not isinstance(page, list): raise RuntimeError("Réponse Garmin inattendue")
    if not page: break
    for row in page:
        kind = row.get("activityType", {})
        sport = str(kind.get("typeKey", "") if isinstance(kind, dict) else kind).lower()
        if sport and any(s in sport for s in ("running", "walking", "hiking")):  # course + marche/rando (avant : course uniquement)
            rows.append(row)
            if len(rows) >= limit: break
    start += len(page)
    if len(page) < 100: break
count = 0
for row in rows:
    activity_id = str(row.get("activityId") or row.get("activity_id") or "")
    if not activity_id.isdigit(): continue
    dest = out_dir / f"garmin-{activity_id}.tcx"
    # Le TCX ne connaît que Running/Biking/Other : on garde le type Garmin (walking, hiking…) à côté pour parse.py.
    meta = out_dir / f"garmin-{activity_id}.json"
    kind = row.get("activityType", {})
    type_key = str(kind.get("typeKey", "") if isinstance(kind, dict) else kind).lower()
    if type_key and not meta.exists():
        meta.write_text(json.dumps({"activityId": activity_id, "typeKey": type_key}), encoding="utf-8")
    if dest.exists() and dest.stat().st_size > 100: continue
    print("stage=download", file=sys.stderr)
    data = client.download_activity(activity_id, dl_fmt=Garmin.ActivityDownloadFormat.TCX)
    if not isinstance(data, bytes) or not data.lstrip().startswith(b"<?xml") and b"TrainingCenterDatabase" not in data[:1000]:
        raise RuntimeError(f"Export TCX invalide pour {activity_id}")
    fd, name = tempfile.mkstemp(prefix=".garmin-", suffix=".tmp", dir=out_dir)
    try:
        with os.fdopen(fd, "wb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(name, dest)
    finally:
        try: os.unlink(name)
        except FileNotFoundError: pass
    count += 1
print(f"Garmin {profile}: {count} nouvelle(s) sortie(s) téléchargée(s).")
'''
    env = os.environ.copy()
    env["GARMIN_TOKEN_STORE"] = str(token_store)
    # Keep credentials in their private file; child receives only its path.
    env = {k: env[k] for k in ("PATH", "HOME", "GARMIN_TOKEN_STORE", "GARMIN_IS_CN") if k in env}
    p = subprocess.run([str(PYTHON), "-c", code, profile, str(out_dir), str(limit)],
                       env=env, text=True, capture_output=True, timeout=240)
    if p.stdout:
        print(p.stdout, end="")
    if p.returncode:
        # Never echo exception messages: they can contain account or activity data.
        match = next((re.match(r"^([A-Za-z_][A-Za-z0-9]*Error):", line)
                      for line in reversed(p.stderr.splitlines())
                      if re.match(r"^[A-Za-z_][A-Za-z0-9]*Error:", line)), None)
        stage = next((line.split("=", 1)[1] for line in reversed(p.stderr.splitlines())
                      if line.startswith("stage=")), "startup")
        kind = f" ({match.group(1)})" if match else f" (étape {stage}, code {p.returncode})"
        print(f"Échec de la synchronisation Garmin{kind}.", file=sys.stderr)
        return p.returncode or 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=sorted(PROFILES))
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()
    try:
        return run(args.profile, args.limit)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"Synchronisation Garmin impossible: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
