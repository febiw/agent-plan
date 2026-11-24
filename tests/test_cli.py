import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]


class CLITests(unittest.TestCase):
    def test_cli_persistence_filters_revisions_and_explicit_errors(self):
        with tempfile.TemporaryDirectory() as root:
            def command(*arguments, succeeds=True):
                result = subprocess.run(
                    [sys.executable, "-m", "agent_plan", "--root", root, *arguments],
                    cwd=PROJECT, capture_output=True, text=True, check=False,
                )
                self.assertEqual(result.returncode, 0 if succeeds else 1, result.stderr)
                if succeeds:
                    return json.loads(result.stdout)
                self.assertFalse(result.stdout)
                return result.stderr

            command("init", "--key", "TEST")
            for kind, title, parent in (
                ("phase", "MVP", None), ("epic", "Tracking", "TEST-1"),
                ("feature", "Storage", "TEST-2"), ("task", "Writer", "TEST-3"),
            ):
                arguments = ["create", kind, title]
                if parent:
                    arguments += ["--parent", parent]
                command(*arguments)
            created = command("create", "task", "Read files", "--parent", "TEST-3", "--depends-on", "TEST-4")
            self.assertEqual(created["id"], "TEST-5")
            self.assertEqual(command("project")["next_number"], 6)
            self.assertEqual([item["id"] for item in command("list", "--ready", "--type", "task")], ["TEST-4"])
            command("update", "TEST-4", "--status", "in_progress", "--revision", "1")
            error = command("comment", "TEST-4", "Stale note", "--revision", "1", succeeds=False)
            self.assertIn("Stale revision", error)
            command("comment", "TEST-4", "Focused checks passed", "--actor", "builder", "--revision", "2")
            command("update", "TEST-4", "--status", "done", "--revision", "3")
            self.assertEqual(command("show", "TEST-4")["revision"], 4)
            self.assertEqual([item["id"] for item in command("list", "--ready", "--type", "task")], ["TEST-5"])
            command("update", "TEST-5", "--clear-dependencies", "--revision", "1")
            self.assertEqual(command("show", "TEST-5")["dependencies"], [])
            error = command("update", "TEST-5", "--clear-dependencies", "--depends-on", "TEST-4", succeeds=False)
            self.assertIn("Do not combine", error)
            self.assertEqual(command("validate")["items"], 5)


if __name__ == "__main__":
    unittest.main()
