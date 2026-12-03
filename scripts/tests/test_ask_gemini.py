"""Offline tests for ask_gemini.py. A fake agy records its arguments; no network.
Run from the repo root: python3 -I scripts/tests/test_ask_gemini.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "ask_gemini.py"
sys.path.insert(0, str(HERE.parent))
import ask_gemini  # noqa: E402

FAKE = """#!/usr/bin/env python3
import json, sys, os
open(os.environ["FAKE_ARGS"], "w").write(json.dumps(sys.argv[1:]))
print("some warning line")
print(json.dumps({"conversation_id": "c1", "status": "SUCCESS", "response": "done", "denied_actions": []}))
"""


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.fake = d / "agy"
        self.fake.write_text(FAKE)
        self.fake.chmod(0o755)
        self.args = d / "args.json"
        self.work = d / "work"
        self.work.mkdir()
        self.env = dict(os.environ, AGY_BIN=str(self.fake), FAKE_ARGS=str(self.args))

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *extra):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "--dir", str(self.work),
                               "--log-dir", str(Path(self.tmp.name) / "logs"), *extra],
                              capture_output=True, text=True, env=self.env)

    def test_read_mode_uses_plan_and_never_skips_permissions(self):
        cmd = ask_gemini.build_command("agy", "read", "high", "-starts with dash", 60)
        self.assertIn("--mode", cmd)
        self.assertEqual(cmd[cmd.index("--mode") + 1], "plan")
        self.assertEqual(cmd[-1], "--print=-starts with dash")
        self.assertNotIn("--dangerously-skip-permissions", cmd)
        self.assertEqual(cmd[cmd.index("--model") + 1], "gemini-4-hydrogen-high")

    def test_build_mode_has_no_plan_flag(self):
        cmd = ask_gemini.build_command("agy", "build", "low", "x", 60)
        self.assertNotIn("--mode", cmd)
        self.assertNotIn("--dangerously-skip-permissions", cmd)

    def test_bad_effort(self):
        with self.assertRaises(ValueError):
            ask_gemini.build_command("agy", "read", "max", "x", 60)

    def test_parse_takes_json_after_warning(self):
        self.assertEqual(ask_gemini.parse_output('warn\n{"status":"SUCCESS"}\n')["status"], "SUCCESS")
        self.assertEqual(ask_gemini.parse_output("nothing"), {})

    def test_help_request(self):
        self.assertIsNone(ask_gemini.help_request("all good\nDONE: x"))
        self.assertEqual(ask_gemini.help_request("tried a\nNEEDS_HELP: which db?"), "which db?")
        self.assertEqual(ask_gemini.help_request("NEEDS_HELP:"), "(no details given)")

    def test_quoted_marker_with_done_is_not_help(self):
        r = "The code checks for `NEEDS_HELP:` in replies.\nNEEDS_HELP: appears in the docs too\nmore\nDONE: reviewed"
        self.assertIsNone(ask_gemini.help_request(r))
        self.assertIsNone(ask_gemini.help_request("see NEEDS_HELP: x in text\nnothing else"))

    def test_final_marker_extracted(self):
        r = "tried a\nand b\nNEEDS_HELP: which db?\nit matters"
        self.assertEqual(ask_gemini.help_request(r), "which db?\nit matters")

    def test_end_to_end_with_fake(self):
        p = self.run_script("--mode", "read", "--prompt", "hello")
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertTrue(out["ok"])
        self.assertEqual(out["response"], "done")
        self.assertFalse(out["needs_help"])
        self.assertTrue(Path(out["log"]).exists())
        args = json.loads(self.args.read_text())
        self.assertIn("plan", args)

    def test_build_in_home_refused(self):
        p = subprocess.run([sys.executable, "-I", str(SCRIPT), "--dir", str(Path.home()), "--mode", "build",
                            "--prompt", "x", "--log-dir", str(Path(self.tmp.name) / "logs")],
                           capture_output=True, text=True, env=self.env)
        self.assertEqual(p.returncode, 1)
        self.assertIn("refused", p.stderr)


if __name__ == "__main__":
    unittest.main()
