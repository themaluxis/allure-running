"""Normalize Garmin MCP sleep summaries into ALLURE's existing daily schema."""
from __future__ import annotations

from datetime import date as Date, datetime
from typing import Any


def _seconds(value: Any) -> int:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    return max(0, round(number))


def normalize_summary(summary: dict[str, Any], requested_date: str) -> tuple[str, dict[str, Any]] | None:
    """Return (local wake date, ALLURE sleep record); None means no recorded sleep."""
    seconds = _seconds(summary.get("sleep_seconds"))
    start_ms = summary.get("sleep_start")
    end_ms = summary.get("sleep_end")
    if seconds <= 0 or not isinstance(start_ms, (int, float)) or not isinstance(end_ms, (int, float)):
        return None
    start = datetime.fromtimestamp(start_ms / 1000).astimezone()
    end = datetime.fromtimestamp(end_ms / 1000).astimezone()
    if end <= start:
        raise ValueError("Garmin MCP returned an invalid sleep interval")
    expected_date = Date.fromisoformat(requested_date)
    if end.date() != expected_date:
        raise ValueError("Garmin MCP sleep date does not match its local wake date")
    date = end.date().isoformat()
    record = {
        "debut": start.strftime("%Y-%m-%dT%H:%M"),
        "fin": end.strftime("%Y-%m-%dT%H:%M"),
        "sommeil_secondes": seconds,
        "eveil_secondes": _seconds(summary.get("awake_seconds")),
        "leger_secondes": _seconds(summary.get("light_sleep_seconds")),
        "profond_secondes": _seconds(summary.get("deep_sleep_seconds")),
        "paradoxal_secondes": _seconds(summary.get("rem_sleep_seconds")),
        "fc_moyenne_bpm": None,
        "source": "garmin_mcp",
    }
    return date, record
