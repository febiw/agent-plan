import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agent_plan.store import ConflictError, Store
from examples.create_demo import populate


class DemoTests(unittest.TestCase):
    def test_cli_defaults_to_separate_demo_directory_without_touching_real_plan(self):
        with tempfile.TemporaryDirectory() as directory:
            real = Store(Path(directory) / ".work")
            real.initialize("PLAN")
            real.create({"type": "phase", "title": "Improve Agent Plan"})
            before = {path.name: path.read_bytes() for path in real.root.rglob("*.json")}
            result = subprocess.run(
                [sys.executable, "-m", "examples.create_demo"], cwd=directory,
                env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
                capture_output=True, text=True, check=True,
            )
            generated = json.loads(result.stdout)
            demo = Store(Path(directory) / ".demo-work")
            self.assertEqual(generated["root"], str(demo.root))
            self.assertEqual(generated["items"], 120)
            self.assertTrue(demo.project()["is_demo"])
            self.assertEqual(len(demo.list()), 120)
            self.assertEqual(before, {path.name: path.read_bytes() for path in real.root.rglob("*.json")})
            self.assertFalse(real.project()["is_demo"])

    def test_large_demo_is_valid_varied_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            items = populate(store)
            self.assertEqual(len(items), 120)
            self.assertEqual(sum(item["type"] == "task" for item in items), 81)
            self.assertEqual([item["id"] for item in items], [f"DEMO-{number}" for number in range(1, 121)])
            self.assertEqual([item["id"] for item in items if item["type"] == "phase"], ["DEMO-1", "DEMO-5", "DEMO-9"])
            self.assertTrue(store.project()["is_demo"])
            self.assertEqual(store.project()["next_number"], 121)
            self.assertEqual({item["status"] for item in items}, {"pending", "in_progress", "blocked", "done"})
            by_title = {item["title"]: item for item in items}
            self.assertEqual(by_title["Customer and platform foundation"]["status"], "done")
            checkout = by_title["Implement delivery selection and order placement"]
            blockers = {
                by_title[title]["id"] for title in (
                    "Persistent shopping cart", "Stock availability and reservation",
                    "Define delivery selection and order placement contract and edge cases",
                )
            }
            self.assertEqual(set(checkout["blocked_by"]), blockers)
            self.assertIn("DEMO-1", by_title["Define staff roles and permissions contract and edge cases"]["blocked_by"])
            self.assertIn("DEMO-5", by_title["Define hosted payment integration contract and edge cases"]["blocked_by"])
            self.assertTrue(any(item["type"] == "task" and item["ready"] for item in items))
            self.assertTrue(any(len(item["history"]) > 3 for item in items))
            before = store.get("DEMO-1")
            with self.assertRaises(ConflictError):
                populate(store)
            self.assertEqual(before, store.get("DEMO-1"))


if __name__ == "__main__":
    unittest.main()
