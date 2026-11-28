import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import bin.garmin_sync_service as worker


class Input:
    def __init__(self, data): self.buffer = io.BytesIO(data)


class GarminSyncServiceActionTests(unittest.TestCase):
    def test_program_push_action_uses_selected_profile_and_propagates_json(self):
        result = json.dumps({"ok": True, "profile": "anais", "sent": 2, "already": 0})
        completed = SimpleNamespace(returncode=0, stdout=result, stderr="")
        output = io.StringIO()
        with patch.object(sys, "stdin", Input(b"anais\npush-program\n")), \
             patch.object(worker.subprocess, "run", return_value=completed) as run, \
             redirect_stdout(output):
            rc = worker.main()
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(output.getvalue()), json.loads(result))
        argv = run.call_args.args[0]
        self.assertEqual(argv[0], worker.GARMIN_PYTHON)
        self.assertTrue(argv[1].endswith("/bin/garmin_program_push.py"))
        self.assertEqual(argv[2], "anais")

    def test_unknown_operation_is_rejected_without_launching_worker(self):
        with patch.object(sys, "stdin", Input(b"maxence\nother\n")), \
             patch.object(worker.subprocess, "run") as run, redirect_stdout(io.StringIO()):
            rc = worker.main()
        self.assertEqual(rc, 2)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
