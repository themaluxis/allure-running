import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin"

from bin.garmin_sleep import normalize_summary  # noqa: E402
from bin.garmin_sleep_sync import _read_range, PROFILES  # noqa: E402


class GarminSleepTests(unittest.TestCase):
    def summary(self):
        tz = ZoneInfo("Europe/Paris")
        start = datetime(2026, 11, 26, 23, 10, tzinfo=tz)
        end = datetime(2026, 11, 27, 6, 55, tzinfo=tz)
        return {
            "sleep_seconds": 21120,
            "sleep_start": int(start.timestamp() * 1000),
            "sleep_end": int(end.timestamp() * 1000),
            "awake_seconds": 1140,
            "light_sleep_seconds": 13800,
            "deep_sleep_seconds": 3960,
            "rem_sleep_seconds": 3360,
            "resting_heart_rate_bpm": 44,
        }

    def test_normalize_uses_local_wake_date_and_allure_schema(self):
        normalized = normalize_summary(self.summary(), "2026-11-27")
        assert normalized is not None
        d, night = normalized
        self.assertEqual(d, "2026-11-27")
        self.assertEqual(night["sommeil_secondes"], 21120)
        self.assertEqual(night["profond_secondes"], 3960)
        self.assertEqual(night["paradoxal_secondes"], 3360)
        self.assertEqual(night["source"], "garmin_mcp")
        self.assertNotIn("fc_repos_nuit_bpm", night)

    def test_no_sleep_is_not_fabricated(self):
        summary = self.summary()
        summary["sleep_seconds"] = 0
        self.assertIsNone(normalize_summary(summary, "2026-11-27"))

    def test_range_response_parsing(self):
        class Content:
            text = json.dumps({"nights": [{"date": "2026-11-27", **self.summary()}]})

        class Response:
            isError = False
            content = [Content()]

        parsed = _read_range(Response())
        self.assertEqual(parsed["2026-11-27"]["sleep_seconds"], 21120)

    def test_profile_token_directories_are_isolated(self):
        self.assertNotEqual(PROFILES["maxence"]["default_token_dir"], PROFILES["anais"]["default_token_dir"])
        self.assertEqual(PROFILES["maxence"]["raw_dir"], ROOT / "data/raw")
        self.assertEqual(PROFILES["anais"]["raw_dir"], ROOT / "profiles/anais/data/raw")

    def test_health_aggregation_reads_garmin_mcp_sleep_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            cache = raw / "garmin" / "sleep"
            cache.mkdir(parents=True)
            (cache / "2026-11-27.json").write_text(json.dumps({
                "requested_date": "2026-11-27",
                "status": "ok",
                "summary": self.summary(),
            }), encoding="utf-8")
            out = root / "health"
            env = dict(os.environ, RAW_DIR=str(raw), HEALTH_DIR=str(out))
            subprocess.run([sys.executable, str(BIN / "health.py")], env=env, check=True, capture_output=True, text=True)
            daily = json.loads((out / "daily.json").read_text(encoding="utf-8"))
            day = daily["jours"]["2026-11-27"]
            self.assertEqual(day["sommeil"]["sommeil_secondes"], 21120)
            self.assertEqual(day["sommeil_source"], "garmin_mcp")
            self.assertEqual(daily["mesures"]["garmin_sleep_nights"], 1)


if __name__ == "__main__":
    unittest.main()
