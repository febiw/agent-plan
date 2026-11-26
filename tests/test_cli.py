import json
import os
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

            command("init", "--key", "TEST", "--data-only")
            self.assertFalse((Path(root).parent / ".github").exists())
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

    def test_init_sets_up_repository_idempotently_and_keeps_customizations(self):
        with tempfile.TemporaryDirectory() as parent:
            repo = Path(parent) / "my-shop-app"
            repo.mkdir()
            (repo / ".gitignore").write_text("node_modules/", encoding="utf-8")
            instructions = repo / ".github" / "copilot-instructions.md"
            instructions.parent.mkdir()
            instructions.write_text("# Team rules\n", encoding="utf-8")

            def init(*arguments):
                result = subprocess.run(
                    [sys.executable, "-m", "agent_plan", *arguments, "init"],
                    cwd=repo, capture_output=True, text=True, check=False,
                    env={**os.environ, "PYTHONPATH": str(PROJECT)},
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                return json.loads(result.stdout)

            first = init()
            self.assertEqual(first["project"]["key"], "MSA")
            self.assertEqual(first["files"][".github/copilot-instructions.md"], "appended")
            text = instructions.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# Team rules\n\n<!-- agent-plan:start -->"))
            self.assertIn("work-planning", text)
            self.assertEqual((repo / ".gitignore").read_text(encoding="utf-8").splitlines()[0], "node_modules/")
            self.assertIn(".work/.lock", (repo / ".gitignore").read_text(encoding="utf-8"))
            skill = repo / ".github" / "skills" / "work-planning" / "SKILL.md"
            self.assertIn("agent-plan list", skill.read_text(encoding="utf-8"))

            second = init()
            self.assertEqual(second["project"]["key"], "MSA")
            self.assertEqual(set(second["files"].values()), {"unchanged"})
            self.assertEqual(instructions.read_text(encoding="utf-8"), text)

            skill.write_text("# Our own skill\n", encoding="utf-8")
            self.assertEqual(init()["files"][".github/skills/work-planning/SKILL.md"], "kept (locally customized)")
            self.assertEqual(skill.read_text(encoding="utf-8"), "# Our own skill\n")


if __name__ == "__main__":
    unittest.main()
