#!/usr/bin/env python3
"""Fetch recent sleep summaries through the configured Garmin MCP server."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

if __package__:
    from .garmin_sleep import normalize_summary
else:
    from garmin_sleep import normalize_summary

ROOT = Path(__file__).resolve().parents[1]
GARMIN_MCP = Path.home() / ".local" / "bin" / "garmin-mcp"
GARMIN_PYTHON = Path.home() / ".local" / "share" / "uv" / "tools" / "garmin-mcp" / "bin" / "python"
PROFILES = {
    "maxence": {
        "token_env": "GARMIN_TOKEN_STORE_MAXENCE",
        "default_token_dir": Path.home() / ".local/share/garmin-mcp/maxence",
        "raw_dir": ROOT / "data/raw",
    },
    "anais": {
        "token_env": "GARMIN_TOKEN_STORE_ANAIS",
        "default_token_dir": Path.home() / ".local/share/garmin-mcp/wife",
        "raw_dir": ROOT / "profiles/anais/data/raw",
    },
}
DAYS_TO_KEEP = 28
REFRESH_DAYS = 2


def _atomic_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".sleep-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_name, path)
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass


def _read_range(result: Any) -> dict[str, dict[str, Any]]:
    if result.isError:
        raise RuntimeError("Garmin MCP sleep-range call failed")
    texts = [item.text for item in result.content if getattr(item, "text", None)]
    if len(texts) != 1:
        raise RuntimeError("Unexpected Garmin MCP sleep-range response")
    text = texts[0].strip()
    if text.startswith("No sleep data found"):
        return {}
    if text.startswith("Error retrieving") or text.startswith("Invalid date") or text.startswith("Date range"):
        raise RuntimeError("Garmin MCP sleep-range call failed")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Invalid Garmin MCP sleep-range response") from exc
    if not isinstance(data, dict) or not isinstance(data.get("nights"), list):
        raise RuntimeError("Invalid Garmin MCP sleep-range response")
    result_by_date: dict[str, dict[str, Any]] = {}
    for item in data["nights"]:
        if not isinstance(item, dict) or not isinstance(item.get("date"), str):
            raise RuntimeError("Invalid Garmin MCP sleep-range entry")
        try:
            date.fromisoformat(item["date"])
        except ValueError as exc:
            raise RuntimeError("Invalid Garmin MCP sleep-range date") from exc
        result_by_date[item["date"]] = item
    return result_by_date


async def sync(profile: str, *, days: int = DAYS_TO_KEEP, today: date | None = None) -> dict[str, int]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    if profile not in PROFILES:
        raise ValueError("ALLURE profile not allowed")
    if not 1 <= days <= 90:
        raise ValueError("days must be between 1 and 90")
    cfg = PROFILES[profile]
    token_dir = Path(os.environ.get(cfg["token_env"], str(cfg["default_token_dir"])))
    if not token_dir.is_dir():
        raise RuntimeError(f"Garmin MCP token directory unavailable for {profile}")
    if not GARMIN_MCP.is_file() or not GARMIN_PYTHON.is_file():
        raise RuntimeError("Configured Garmin MCP runtime is unavailable")

    # Same server executable and account-specific token store as Hermes; token
    # contents never leave the protected Garmin MCP directory.
    child_env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": str(Path.home()),
        "GARMINTOKENS": str(token_dir),
        # Least privilege: the subprocess can expose only this read-only tool.
        "GARMIN_ENABLED_TOOLS": "get_sleep_summary_range",
    }
    server = StdioServerParameters(command=str(GARMIN_MCP), args=[], env=child_env)
    today = today or datetime.now().astimezone().date()
    start = today - timedelta(days=days - 1)
    out = cfg["raw_dir"] / "garmin" / "sleep"
    out.mkdir(parents=True, exist_ok=True)
    to_fetch = []
    day = start
    while day <= today:
        target = out / f"{day.isoformat()}.json"
        if not target.exists() or (today - day).days < REFRESH_DAYS:
            to_fetch.append(day)
        day += timedelta(days=1)
    if not to_fetch:
        return {"refreshed": 0, "no_data": 0, "cached": days}

    async with stdio_client(server) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = {tool.name for tool in (await session.list_tools()).tools}
            if "get_sleep_summary_range" not in tools:
                raise RuntimeError("The configured Garmin MCP profile does not expose get_sleep_summary_range")
            summaries = _read_range(await session.call_tool("get_sleep_summary_range", {
                "start_date": to_fetch[0].isoformat(), "end_date": to_fetch[-1].isoformat(),
            }))

    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    refreshed = no_data = 0
    for day in to_fetch:
        day_text = day.isoformat()
        summary = summaries.get(day_text)
        if summary is not None:
            try:
                normalize_summary(summary, day_text)
            except (OverflowError, OSError, TypeError, ValueError) as exc:
                raise RuntimeError(f"Invalid sleep summary for {day_text}") from exc
        _atomic_json(out / f"{day_text}.json", {
            "requested_date": day_text,
            "retrieved_at": retrieved_at,
            "status": "ok" if summary is not None else "no_data",
            "summary": summary,
        })
        refreshed += 1
        no_data += int(summary is None)
    cached = days - len(to_fetch)
    return {"refreshed": refreshed, "no_data": no_data, "cached": cached}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=sorted(PROFILES))
    parser.add_argument("--days", type=int, default=DAYS_TO_KEEP)
    args = parser.parse_args()
    try:
        counts = asyncio.run(sync(args.profile, days=args.days))
        print(json.dumps({"profile": args.profile, **counts}, ensure_ascii=False))
        return 0
    except Exception as exc:
        # Never echo MCP/HTTP exception text: it can contain private account data.
        print(f"Garmin sleep sync failed ({type(exc).__name__}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
