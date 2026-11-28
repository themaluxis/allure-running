#!/usr/bin/env python3
"""Push future planned ALLURE sessions to the matching Garmin MCP account."""
from __future__ import annotations

import argparse
import asyncio
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
GARMIN_MCP = Path.home() / ".local" / "bin" / "garmin-mcp"
GARMIN_PYTHON = Path.home() / ".local" / "share" / "uv" / "tools" / "garmin-mcp" / "bin" / "python"
PROFILES: dict[str, dict[str, Any]] = {
    "maxence": {
        "program": ROOT / "state/user/programme.json",
        "raw": ROOT / "data/raw",
        "token_env": "GARMIN_TOKEN_STORE_MAXENCE",
        "token_dir": Path.home() / ".local/share/garmin-mcp/maxence",
        "tool_profile": "minimal,training,workouts",
        "enabled_tools": None,
    },
    "anais": {
        "program": ROOT / "profiles/anais/state/user/programme.json",
        "raw": ROOT / "profiles/anais/data/raw",
        "token_env": "GARMIN_TOKEN_STORE_ANAIS",
        "token_dir": Path.home() / ".local/share/garmin-mcp/wife",
        "tool_profile": "minimal",
        "enabled_tools": "upload_workout,schedule_workouts,get_scheduled_workouts",
    },
}
REQUIRED_TOOLS = {"upload_workout", "schedule_workouts", "get_scheduled_workouts"}
SPORTS = {
    "facile": (1, "running"), "longue": (1, "running"), "fractionne": (1, "running"),
    "tempo": (1, "running"), "recup": (1, "running"), "course": (1, "running"),
    "autre": (1, "running"), "marche": (12, "walking"), "renfo": (5, "strength_training"),
}
WORD_NUMBERS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5}


def _safe_int(value: Any) -> int | None:
    try:
        n = int(value)
        return n if n > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _fingerprint(session: dict[str, Any]) -> str:
    fields = {k: session.get(k) for k in ("date", "type", "title", "minutes", "minutes_course", "cible", "etapes", "notes", "pourquoi")}
    raw = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _marker(profile: str, session_id: str) -> str:
    key = hashlib.sha256(f"{profile}:{session_id}".encode("utf-8")).hexdigest()[:12]
    return f"ALLURE-{profile}-{key}"


def eligible_sessions(program: dict[str, Any], profile: str, today: date) -> list[dict[str, Any]]:
    """Only explicit, recorded, planned sessions on today or a future date."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for session in program.get("sessions", []):
        if not isinstance(session, dict) or session.get("status", "planned") != "planned":
            continue
        try:
            d = date.fromisoformat(str(session.get("date", "")))
        except ValueError:
            continue
        if d < today:
            continue
        sid = session.get("id")
        if not isinstance(sid, str) or not sid.strip() or sid in seen:
            continue
        if session.get("type") not in SPORTS:
            continue
        if not _safe_int(session.get("minutes")) and not session.get("etapes"):
            continue
        seen.add(sid)
        out.append(dict(session))
    return sorted(out, key=lambda s: (s["date"], s["id"]))


def _hr_target(target: Any) -> dict[str, Any]:
    if not isinstance(target, dict):
        return {"targetType": {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target"}}
    low, high = _safe_int(target.get("fc_min")), _safe_int(target.get("fc_max"))
    if low is not None and high is not None and low < high:
        return {
            "targetType": {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone"},
            "targetValueOne": float(low), "targetValueTwo": float(high),
        }
    zone = str(target.get("zone") or "").strip().upper()
    match = re.fullmatch(r"Z([1-5])", zone)
    if match:
        return {
            "targetType": {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone"},
            "zoneNumber": int(match.group(1)),
        }
    return {"targetType": {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target"}}


def _description(session: dict[str, Any]) -> str:
    target = session.get("cible") if isinstance(session.get("cible"), dict) else {}
    parts = [str(x).strip() for x in (target.get("texte"), target.get("zone"), session.get("pourquoi"), session.get("notes")) if isinstance(x, str) and x.strip()]
    return " · ".join(parts)[:1000]


def _run_steps(session: dict[str, Any]) -> list[dict[str, Any]]:
    source = session.get("etapes") if isinstance(session.get("etapes"), list) else []
    if not source:
        minutes = _safe_int(session.get("minutes"))
        if not minutes:
            raise ValueError("durée absente")
        source = [{"label": session.get("title") or "Course", "minutes": minutes}]
    steps = []
    for item in source:
        if not isinstance(item, dict):
            continue
        minutes = _safe_int(item.get("minutes"))
        if not minutes:
            continue
        label = str(item.get("label") or "Course")
        desc = " ".join(x for x in (label, str(item.get("detail") or "").strip()) if x)
        low = label.lower()
        if any(x in low for x in ("échauff", "echauff", "mise en route", "warmup", "marche active")):
            step_id, step_key = 1, "warmup"
        elif any(x in low for x in ("retour au calme", "cooldown")):
            step_id, step_key = 2, "cooldown"
        elif "marche" in low:
            step_id, step_key = 4, "recovery"
        else:
            step_id, step_key = 3, "interval"
        target_fields = _hr_target(session.get("cible")) if step_key == "interval" else {"targetType": {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target"}}
        steps.append({
            "type": "ExecutableStepDTO", "stepOrder": len(steps) + 1,
            "stepType": {"stepTypeId": step_id, "stepTypeKey": step_key},
            "description": desc[:200],
            "endCondition": {"conditionTypeId": 2, "conditionTypeKey": "time"},
            "endConditionValue": float(minutes * 60), **target_fields,
        })
    if not steps:
        raise ValueError("structure de séance sans étape Garmin exploitable")
    return steps


def _strength_steps(session: dict[str, Any]) -> list[dict[str, Any]]:
    source = session.get("etapes") if isinstance(session.get("etapes"), list) else []
    if not source:
        minutes = _safe_int(session.get("minutes"))
        if not minutes:
            raise ValueError("durée absente")
        source = [{"label": session.get("title") or "Renforcement", "minutes": minutes}]
    exercise_steps = []
    for item in source:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "Exercice")
        detail = str(item.get("detail") or "").strip()
        desc = " ".join(x for x in (label, detail) if x)
        rep = re.search(r"(\d+)\s*(?:rép(?:étitions?)?|reps?)\b", detail, re.I)
        secs = _safe_int(item.get("minutes"))
        duration_match = re.search(r"(\d+)\s*(?:s|sec(?:ondes?)?)\b", detail, re.I)
        if rep:
            condition, value = {"conditionTypeId": 10, "conditionTypeKey": "reps"}, float(int(rep.group(1)))
        elif secs:
            condition, value = {"conditionTypeId": 2, "conditionTypeKey": "time"}, float(secs * 60)
        elif duration_match:
            condition, value = {"conditionTypeId": 2, "conditionTypeKey": "time"}, float(int(duration_match.group(1)))
        else:
            continue
        exercise_steps.append({
            "type": "ExecutableStepDTO", "stepOrder": 0,
            "stepType": {"stepTypeId": 3, "stepTypeKey": "interval"},
            "description": desc[:200], "endCondition": condition,
            "endConditionValue": value,
            "targetType": {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target"},
        })
    if not exercise_steps:
        raise ValueError("aucune étape de renforcement exploitable")
    target = session.get("cible") if isinstance(session.get("cible"), dict) else {}
    text = str(target.get("texte") or "")
    rounds = 1
    round_match = re.search(r"(\d+)\s*tours?", text, re.I)
    word_match = re.search(r"\b(un|une|deux|trois|quatre|cinq)\s+tours?", text, re.I)
    if round_match:
        rounds = max(1, min(10, int(round_match.group(1))))
    elif word_match:
        rounds = WORD_NUMBERS[word_match.group(1).lower()]
    rest_match = re.search(r"(\d+)\s*[–-]\s*(\d+)\s*s(?:ec(?:ondes?)?)?", text, re.I)
    rest_seconds = int((int(rest_match.group(1)) + int(rest_match.group(2))) / 2) if rest_match else 0
    if rounds <= 1:
        return [{**step, "stepOrder": i} for i, step in enumerate(exercise_steps, 1)]
    children = []
    order = 2
    for index, step in enumerate(exercise_steps):
        children.append({**step, "stepOrder": order}); order += 1
        if rest_seconds and index != len(exercise_steps) - 1:
            children.append({
                "type": "ExecutableStepDTO", "stepOrder": order,
                "stepType": {"stepTypeId": 4, "stepTypeKey": "recovery"},
                "description": f"Repos {rest_seconds} s",
                "endCondition": {"conditionTypeId": 2, "conditionTypeKey": "time"},
                "endConditionValue": float(rest_seconds),
                "targetType": {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target"},
            }); order += 1
    return [{
        "type": "RepeatGroupDTO", "stepOrder": 1,
        "stepType": {"stepTypeId": 6, "stepTypeKey": "repeat"},
        "numberOfIterations": rounds, "smartRepeat": False,
        "endCondition": {"conditionTypeId": 7, "conditionTypeKey": "iterations"},
        "endConditionValue": float(rounds), "workoutSteps": children,
    }]


def build_workout(profile: str, session: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if profile not in PROFILES:
        raise ValueError("profil non autorisé")
    sid = session.get("id")
    if not isinstance(sid, str) or not sid:
        raise ValueError("identifiant de séance absent")
    fingerprint = _fingerprint(session)
    marker = _marker(profile, sid)
    name = f"{marker}~{fingerprint[:12]} {str(session.get('title') or 'Séance')[:100]}"[:240]
    sport_id, sport_key = SPORTS[str(session.get("type"))]
    steps = _strength_steps(session) if session.get("type") == "renfo" else _run_steps(session)
    workout = {
        "workoutName": name, "description": _description(session),
        "sportType": {"sportTypeId": sport_id, "sportTypeKey": sport_key},
        "workoutSegments": [{"segmentOrder": 1, "sportType": {"sportTypeId": sport_id, "sportTypeKey": sport_key}, "workoutSteps": steps}],
    }
    return fingerprint, workout


def _read_manifest(path: Path, profile: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"version": 1, "profile": profile, "sessions": {}}
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("manifest Garmin illisible; arrêt sans nouvel envoi") from exc
    if data.get("version") != 1 or data.get("profile") != profile or not isinstance(data.get("sessions"), dict):
        raise RuntimeError("manifest Garmin incohérent; arrêt sans nouvel envoi")
    return data


def _atomic_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".allure-garmin-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
            f.write("\n"); f.flush(); os.fsync(f.fileno())
        os.replace(name, path)
        dfd = os.open(path.parent, os.O_DIRECTORY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
    finally:
        try: os.unlink(name)
        except FileNotFoundError: pass


class McpActionError(RuntimeError):
    """An explicit MCP tool error; unlike a dropped connection, retry is safe."""


def _tool_text(result: Any, purpose: str) -> str:
    if getattr(result, "isError", False):
        raise McpActionError(f"MCP Garmin en erreur pendant {purpose}")
    texts = [x.text for x in getattr(result, "content", []) if getattr(x, "text", None)]
    if len(texts) != 1:
        raise RuntimeError(f"Réponse MCP Garmin inattendue pendant {purpose}")
    text = texts[0].strip()
    if text.startswith("Error ") or text.startswith("Invalid "):
        raise McpActionError(f"MCP Garmin a refusé l'opération pendant {purpose}")
    return text


def _json_text(text: str, purpose: str) -> dict[str, Any]:
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Réponse MCP Garmin invalide pendant {purpose}") from exc
    if not isinstance(obj, dict):
        raise RuntimeError(f"Réponse MCP Garmin invalide pendant {purpose}")
    return obj


def _scheduled_rows(text: str) -> list[dict[str, Any]]:
    if text.startswith("No workouts scheduled") or text.startswith("No scheduled workouts"):
        return []
    rows = _json_text(text, "lecture du calendrier").get("scheduled_workouts")
    if not isinstance(rows, list) or any(not isinstance(x, dict) for x in rows):
        raise RuntimeError("Réponse du calendrier Garmin inattendue; aucun envoi effectué")
    return rows


def _mcp_env(profile: str, cfg: dict[str, Any]) -> dict[str, str]:
    token_dir = Path(os.environ.get(cfg["token_env"], str(cfg["token_dir"])))
    if not token_dir.is_dir():
        raise RuntimeError("stockage de jetons MCP indisponible pour le profil sélectionné")
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": str(Path.home()), "GARMINTOKENS": str(token_dir),
        "GARMIN_TOOL_PROFILE": str(cfg["tool_profile"]),
    }
    if cfg["enabled_tools"]:
        env["GARMIN_ENABLED_TOOLS"] = str(cfg["enabled_tools"])
    return env


async def _push(profile: str, *, today: date | None = None) -> dict[str, Any]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    if profile not in PROFILES:
        raise ValueError("profil ALLURE non autorisé")
    cfg = PROFILES[profile]
    try:
        program = json.loads(cfg["program"].read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("programme ALLURE du profil illisible") from exc
    if not isinstance(program, dict) or not isinstance(program.get("sessions"), list):
        raise RuntimeError("programme ALLURE absent ou invalide")
    today = today or datetime.now().astimezone().date()
    eligible = eligible_sessions(program, profile, today)
    if not eligible:
        return {"ok": True, "profile": profile, "sent": 0, "already": 0, "blocked": 0, "message": "Aucune séance prévue à venir."}
    if not GARMIN_MCP.is_file() or not GARMIN_PYTHON.is_file():
        raise RuntimeError("runtime MCP Garmin indisponible")

    raw_dir = Path(cfg["raw"]) / "garmin"
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = raw_dir / "allure-program-workouts.json"
    lock_path = raw_dir / ".allure-program-push.lock"
    with lock_path.open("a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("un envoi Garmin est déjà en cours pour ce profil") from exc
        manifest = _read_manifest(manifest_path, profile)
        records = manifest["sessions"]
        result: dict[str, Any] = {"ok": True, "profile": profile, "sent": 0, "already": 0, "blocked": 0, "failed": 0}
        pending = []
        for planned in eligible:
            sid = planned["id"]
            try:
                fingerprint, workout = build_workout(profile, planned)
            except (TypeError, ValueError):
                result["failed"] += 1
                continue
            old = records.get(sid)
            if old:
                if old.get("fingerprint") != fingerprint or old.get("date") != planned["date"]:
                    result["blocked"] += 1
                    continue
                if old.get("status") == "scheduled":
                    result["already"] += 1
                    continue
                if old.get("status") in ("uploading", "upload_unknown"):
                    result["blocked"] += 1
                    continue
                if old.get("status") == "uploaded" and isinstance(old.get("workout_id"), int):
                    pending.append((planned, fingerprint, workout, old["workout_id"], False))
                    continue
            pending.append((planned, fingerprint, workout, None, True))

        if not pending:
            result["ok"] = result["failed"] == 0 and result["blocked"] == 0
            result["needs_review"] = result["blocked"] > 0
            result["message"] = "Des séances nécessitent une vérification." if result["blocked"] else "Aucune nouvelle séance à envoyer."
            return result

        cfg_env = _mcp_env(profile, cfg)
        server = StdioServerParameters(command=str(GARMIN_MCP), args=[], env=cfg_env)
        with open(os.devnull, "w", encoding="utf-8") as null_log:
            async with stdio_client(server, errlog=null_log) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as mcp_session:
                    await asyncio.wait_for(mcp_session.initialize(), timeout=60)
                    tools = {x.name for x in (await mcp_session.list_tools()).tools}
                    if not REQUIRED_TOOLS.issubset(tools):
                        raise RuntimeError("le MCP Garmin du profil n'expose pas les outils nécessaires")
                    dates = [x[0]["date"] for x in pending]
                    old_dates = [v.get("date") for v in records.values() if isinstance(v, dict) and isinstance(v.get("date"), str)]
                    start_date, end_date = min(dates + old_dates), max(dates + old_dates)
                    response = await asyncio.wait_for(mcp_session.call_tool("get_scheduled_workouts", {"start_date": start_date, "end_date": end_date}), timeout=90)
                    rows = _scheduled_rows(_tool_text(response, "lecture du calendrier"))
                    names = {str(item.get("name") or ""): item for item in rows}

                    for planned, fingerprint, workout, workout_id, needs_upload in pending:
                        sid = planned["id"]
                        marker = _marker(profile, sid)
                        remote = next((item for name, item in names.items() if marker in name), None)
                        if remote:
                            if fingerprint[:12] in str(remote.get("name") or "") and remote.get("date") == planned["date"]:
                                records[sid] = {"fingerprint": fingerprint, "date": planned["date"], "marker": marker, "status": "scheduled", "workout_id": remote.get("workout_id")}
                                result["already"] += 1
                            else:
                                result["blocked"] += 1
                            _atomic_json(manifest_path, manifest)
                            continue

                        record = records.get(sid)
                        if needs_upload:
                            record = {"fingerprint": fingerprint, "date": planned["date"], "marker": marker, "status": "uploading"}
                            records[sid] = record
                            _atomic_json(manifest_path, manifest)
                            try:
                                response = await asyncio.wait_for(mcp_session.call_tool("upload_workout", {"workout_data": workout}), timeout=90)
                                uploaded = _json_text(_tool_text(response, "création de l'entraînement"), "création de l'entraînement")
                                workout_id = uploaded.get("workout_id")
                                if uploaded.get("status") != "success" or not isinstance(workout_id, int) or workout_id < 1:
                                    record["status"] = "upload_unknown"
                                    _atomic_json(manifest_path, manifest)
                                    result["blocked"] += 1
                                    continue
                                record.update(status="uploaded", workout_id=workout_id)
                                _atomic_json(manifest_path, manifest)
                            except McpActionError:
                                record["status"] = "retryable_error"
                                _atomic_json(manifest_path, manifest)
                                result["failed"] += 1
                                continue
                            except Exception:
                                record["status"] = "upload_unknown"
                                _atomic_json(manifest_path, manifest)
                                result["blocked"] += 1
                                continue

                        try:
                            response = await asyncio.wait_for(mcp_session.call_tool("schedule_workouts", {"schedules": [{"workout_id": workout_id, "calendar_date": planned["date"]}]}), timeout=90)
                            scheduled = _json_text(_tool_text(response, "programmation sur le calendrier"), "programmation sur le calendrier")
                            entries = scheduled.get("results")
                            item = entries[0] if isinstance(entries, list) and entries and isinstance(entries[0], dict) else {}
                            if item.get("status") == "success":
                                record.update(status="scheduled", workout_id=workout_id)
                                result["sent"] += 1
                            else:
                                record.update(status="uploaded", workout_id=workout_id)
                                result["failed"] += 1
                            _atomic_json(manifest_path, manifest)
                        except Exception:
                            # Repeating schedule_workouts with the same ID/date is idempotent.
                            record.update(status="uploaded", workout_id=workout_id)
                            _atomic_json(manifest_path, manifest)
                            result["failed"] += 1

        result["ok"] = result["failed"] == 0 and result["blocked"] == 0
        result["needs_review"] = result["blocked"] > 0
        return result


def push_program(profile: str, *, today: date | None = None) -> dict[str, Any]:
    if profile not in PROFILES:
        raise ValueError("profil ALLURE non autorisé")
    return asyncio.run(_push(profile, today=today))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=sorted(PROFILES))
    args = parser.parse_args()
    try:
        print(json.dumps(push_program(args.profile), ensure_ascii=False))
        return 0
    except Exception as exc:
        # Never print MCP/HTTP exception text: it may contain account or workout data.
        print(json.dumps({"ok": False, "profile": args.profile, "error": type(exc).__name__}), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
