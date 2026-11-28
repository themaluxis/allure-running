import asyncio
import copy
import json
import sys
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bin.garmin_program_push as push


class FakeResult:
    def __init__(self, text, is_error=False):
        self.content = [types.SimpleNamespace(text=text)]
        self.isError = is_error


class FakeMcpSession:
    def __init__(self):
        self.calls = []
        self.next_id = 5000

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def initialize(self):
        return None

    async def list_tools(self):
        return types.SimpleNamespace(tools=[types.SimpleNamespace(name=n) for n in push.REQUIRED_TOOLS])

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        if name == "get_scheduled_workouts":
            return FakeResult("No workouts scheduled in requested range.")
        if name == "upload_workout":
            self.next_id += 1
            return FakeResult(json.dumps({"status": "success", "workout_id": self.next_id}))
        if name == "schedule_workouts":
            items = args["schedules"]
            return FakeResult(json.dumps({"total": len(items), "succeeded": len(items), "failed": 0,
                                          "results": [{"status": "success", "workout_id": x["workout_id"],
                                                       "scheduled_date": x["calendar_date"]} for x in items]}))
        raise AssertionError(f"unexpected tool {name}")


class FakeStdio:
    def __init__(self, _server, **_kwargs):
        self.session = FakeMcpSession()

    async def __aenter__(self):
        return None, None

    async def __aexit__(self, *_):
        return False


class GarminProgramPushTests(unittest.TestCase):
    def session(self, sid="run-1", **overrides):
        item = {
            "id": sid, "date": "2026-11-29", "type": "facile", "title": "Footing facile",
            "minutes": 40,
            "cible": {"zone": "Z1-Z2", "texte": "Conversation facile."},
            "etapes": [
                {"label": "Échauffement", "minutes": 5, "detail": "marche active"},
                {"label": "Course facile", "minutes": 30, "detail": "départ progressif"},
                {"label": "Retour au calme", "minutes": 5, "detail": "marche"},
            ],
            "notes": "Ralentir si besoin.", "pourquoi": "Endurance.", "status": "planned",
        }
        item.update(overrides)
        return item

    def test_only_recorded_future_planned_sessions_are_eligible(self):
        program = {"sessions": [
            self.session("future"),
            self.session("past", date="2026-11-27"),
            self.session("done", status="done"),
            self.session("skipped", status="skipped"),
        ]}
        sessions = push.eligible_sessions(program, "anais", date(2026, 11, 28))
        self.assertEqual([x["id"] for x in sessions], ["future"])
        self.assertEqual(program["sessions"][1]["date"], "2026-11-27")
        self.assertEqual(program["sessions"][1]["status"], "planned")

    def test_running_payload_keeps_steps_and_does_not_guess_a_combined_hr_zone(self):
        fingerprint, data = push.build_workout("anais", self.session())
        self.assertEqual(len(fingerprint), 64)
        self.assertEqual(data["sportType"], {"sportTypeId": 1, "sportTypeKey": "running"})
        steps = data["workoutSegments"][0]["workoutSteps"]
        self.assertEqual([x["endConditionValue"] for x in steps], [300.0, 1800.0, 300.0])
        self.assertNotIn("zoneNumber", steps[1])
        self.assertIn("Z1-Z2", data["description"])
        self.assertIn("ALLURE-anais-", data["workoutName"])

    def test_strength_payload_preserves_rounds_reps_duration_and_rest(self):
        item = self.session("strength", type="renfo", title="Circuit", minutes=15,
                            cible={"texte": "Deux tours, 20–30 s de repos entre exercices."},
                            etapes=[{"label": "Pointes", "detail": "15 répétitions"},
                                    {"label": "Gainage", "detail": "30 secondes"}])
        _, data = push.build_workout("maxence", item)
        self.assertEqual(data["sportType"]["sportTypeKey"], "strength_training")
        group = data["workoutSegments"][0]["workoutSteps"][0]
        self.assertEqual(group["numberOfIterations"], 2)
        self.assertEqual(group["endCondition"]["conditionTypeKey"], "iterations")
        children = group["workoutSteps"]
        self.assertEqual(children[0]["endCondition"]["conditionTypeKey"], "reps")
        self.assertEqual(children[1]["endConditionValue"], 25.0)
        self.assertEqual(children[2]["endConditionValue"], 30.0)

    def test_profile_token_stores_are_separate(self):
        self.assertEqual(push.PROFILES["maxence"]["token_dir"], Path.home() / ".local/share/garmin-mcp/maxence")
        self.assertEqual(push.PROFILES["anais"]["token_dir"], Path.home() / ".local/share/garmin-mcp/wife")
        self.assertNotEqual(push.PROFILES["maxence"]["raw"], push.PROFILES["anais"]["raw"])

    def test_schedule_read_error_aborts_before_any_upload(self):
        class FailingSession(FakeMcpSession):
            async def call_tool(self, name, args):
                self.calls.append((name, args))
                if name == "get_scheduled_workouts":
                    return FakeResult("Error retrieving scheduled workouts", is_error=True)
                return await super().call_tool(name, args)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = copy.deepcopy(push.PROFILES["anais"])
            cfg["program"] = root / "state/user/programme.json"
            cfg["raw"] = root / "data/raw"
            cfg["token_dir"] = root / "tokens"
            cfg["program"].parent.mkdir(parents=True); cfg["token_dir"].mkdir()
            cfg["program"].write_text(json.dumps({"sessions": [self.session()]}), encoding="utf-8")
            fake_session = FailingSession()
            class SessionFactory:
                def __init__(self, *_): pass
                async def __aenter__(self): return fake_session
                async def __aexit__(self, *_): return False
            class StdioFactory:
                def __init__(self, *_args, **_kwargs): pass
                async def __aenter__(self): return None, None
                async def __aexit__(self, *_): return False
            fake_mcp = types.ModuleType("mcp"); fake_mcp.ClientSession = SessionFactory
            fake_mcp.StdioServerParameters = lambda **kwargs: kwargs
            fake_client = types.ModuleType("mcp.client")
            fake_stdio = types.ModuleType("mcp.client.stdio"); fake_stdio.stdio_client = lambda *_args, **_kwargs: StdioFactory()
            with patch.dict(push.PROFILES, {"anais": cfg}), patch.object(push, "GARMIN_MCP", Path("/bin/true")), patch.object(push, "GARMIN_PYTHON", Path("/bin/true")), patch.dict(sys.modules, {"mcp": fake_mcp, "mcp.client": fake_client, "mcp.client.stdio": fake_stdio}):
                with self.assertRaisesRegex(RuntimeError, "MCP Garmin en erreur"):
                    push.push_program("anais", today=date(2026, 11, 28))
            self.assertFalse(any(name == "upload_workout" for name, _ in fake_session.calls))
            self.assertFalse((cfg["raw"] / "garmin/allure-program-workouts.json").exists())

    def test_invalid_manifest_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            path.write_text('{bad', encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "manifest Garmin illisible"):
                push._read_manifest(path, "anais")


    def test_profile_sync_uses_mcp_and_manifest_to_dedupe_without_real_garmin_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = copy.deepcopy(push.PROFILES["anais"])
            cfg["program"] = root / "state/user/programme.json"
            cfg["raw"] = root / "data/raw"
            cfg["token_dir"] = root / "tokens"
            cfg["program"].parent.mkdir(parents=True)
            cfg["token_dir"].mkdir()
            cfg["program"].write_text(json.dumps({"sessions": [self.session()]}), encoding="utf-8")
            fake_session = FakeMcpSession()
            class SessionFactory:
                def __init__(self, *_): pass
                async def __aenter__(self): return fake_session
                async def __aexit__(self, *_): return False
            class StdioFactory:
                def __init__(self, *_args, **_kwargs): pass
                async def __aenter__(self): return None, None
                async def __aexit__(self, *_): return False
            fake_mcp = types.ModuleType("mcp"); fake_mcp.ClientSession = SessionFactory
            fake_mcp.StdioServerParameters = lambda **kwargs: kwargs
            fake_client = types.ModuleType("mcp.client")
            fake_stdio = types.ModuleType("mcp.client.stdio"); fake_stdio.stdio_client = lambda *_args, **_kwargs: StdioFactory()
            with patch.dict(push.PROFILES, {"anais": cfg}), \
                 patch.object(push, "GARMIN_MCP", Path("/bin/true")), \
                 patch.object(push, "GARMIN_PYTHON", Path("/bin/true")), \
                 patch.dict(sys.modules, {"mcp": fake_mcp, "mcp.client": fake_client, "mcp.client.stdio": fake_stdio}):
                first = push.push_program("anais", today=date(2026, 11, 28))
                self.assertTrue(first["ok"])
                self.assertEqual(first["sent"], 1)
                self.assertEqual(sum(name == "upload_workout" for name, _ in fake_session.calls), 1)
                second = push.push_program("anais", today=date(2026, 11, 28))
                self.assertTrue(second["ok"])
                self.assertEqual(second["already"], 1)
                self.assertEqual(sum(name == "upload_workout" for name, _ in fake_session.calls), 1)
                cfg["program"].write_text(json.dumps({"sessions": [self.session(title="updated plan")] }), encoding="utf-8")
                changed = push.push_program("anais", today=date(2026, 11, 28))
                self.assertFalse(changed["ok"])
                self.assertEqual(changed["blocked"], 1)
                self.assertEqual(sum(name == "upload_workout" for name, _ in fake_session.calls), 1)
                manifest = json.loads((cfg["raw"] / "garmin/allure-program-workouts.json").read_text())
                self.assertEqual(manifest["profile"], "anais")
                self.assertEqual(manifest["sessions"]["run-1"]["status"], "scheduled")


if __name__ == "__main__":
    unittest.main()
