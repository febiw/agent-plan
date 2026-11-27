import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from agent_plan.store import ConflictError, NotFoundError, Store, ValidationError


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = Store(Path(self.directory.name) / ".work")
        self.store.initialize("TEST")
        self.create("phase", "MVP")
        self.create("epic", "Tracking", "TEST-1")
        self.create("feature", "Storage", "TEST-2")
        self.create("task", "Write files", "TEST-3")

    def create(self, kind, title, parent=None, dependencies=None):
        return self.store.create({
            "type": kind, "title": title, "parent_id": parent,
            "dependencies": dependencies or [], "acceptance_criteria": ["Verified outcome"],
        }, "planner")

    def test_initialization_and_sequential_persistent_allocation(self):
        self.assertEqual(self.store.project()["next_number"], 5)
        self.assertEqual(self.store.initialize("TEST"), self.store.project())
        with self.assertRaises(ConflictError):
            self.store.initialize("APP")
        with self.assertRaises(ConflictError):
            self.store.initialize("TEST", is_demo=True)
        fresh = Store(Path(self.directory.name) / "fresh")
        with self.assertRaisesRegex(ValidationError, "not initialized"):
            fresh.create({"type": "phase", "title": "No project yet"})
        for key in ("AB", "ABCDE", "app", "../A", "A12", None):
            with self.subTest(key=key), self.assertRaises(ValidationError):
                fresh.initialize(key)
        fresh.initialize("APP")
        first = fresh.create({"type": "phase", "title": "Same title"})
        second = Store(fresh.root).create({"type": "phase", "title": "Same title"})
        self.assertEqual([first["id"], second["id"]], ["APP-1", "APP-2"])
        self.assertTrue((fresh.items_dir / "APP-2.json").exists())
        fresh.update("APP-1", {"title": "Renamed"})
        self.assertEqual(fresh.project()["next_number"], 3)
        metadata = fresh.project()
        metadata["next_number"] = 1
        fresh.project_path.write_text(json.dumps(metadata))
        with self.assertRaisesRegex(ValidationError, "next_number"):
            fresh.list()

    def test_concurrent_creates_are_unique_and_failed_writes_do_not_reuse_ids(self):
        def create(index):
            return Store(self.store.root).create({"type": "phase", "title": f"Phase {index}"})["id"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(create, range(16)))
        self.assertEqual(set(ids), {f"TEST-{number}" for number in range(5, 21)})
        with patch.object(self.store, "_write", side_effect=OSError("Simulated disk failure")):
            with self.assertRaisesRegex(OSError, "disk failure"):
                self.create("phase", "Interrupted write")
        self.assertEqual(self.create("phase", "After interruption")["id"], "TEST-22")
        self.assertEqual(self.store.project()["next_number"], 23)

    def test_project_metadata_corruption_and_legacy_items_are_not_overwritten(self):
        project = self.store.project()
        for field, value in (
            ("next_number", True), ("next_number", 0), ("next_number", "5"),
            ("key", "INVALID"), ("is_demo", "false"), ("schema_version", True),
        ):
            with self.subTest(field=field, value=value):
                self.store.project_path.write_text(json.dumps({**project, field: value}))
                with self.assertRaises(ValidationError):
                    self.create("phase", "Invalid metadata")
        self.store.project_path.write_text(json.dumps(project))
        path = self.store.items_dir / "TEST-4.json"
        item = json.loads(path.read_text())
        path.unlink()
        item["id"] = "APP-4"
        (self.store.items_dir / "APP-4.json").write_text(json.dumps(item))
        with self.assertRaisesRegex(ValidationError, "different project key"):
            self.store.list()
        legacy = Store(Path(self.directory.name) / "legacy")
        legacy.items_dir.mkdir(parents=True)
        original = legacy.items_dir / "old-slug.json"
        original.write_text('{"id": "old-slug"}')
        with self.assertRaisesRegex(ConflictError, "migration"):
            legacy.initialize("APP")
        self.assertEqual(original.read_text(), '{"id": "old-slug"}')
        self.assertFalse(legacy.project_path.exists())

    def test_hierarchy_and_invalid_inputs_leave_disk_unchanged(self):
        before = self.store.list()
        counter = self.store.project()["next_number"]
        for data in [
            {"id": "../escape", "type": "phase", "title": "Bad"},
            {"id": "TEST-99", "type": "phase", "title": "Caller cannot choose ID"},
            {"type": "task", "title": "Wrong parent", "parent_id": "TEST-1"},
            {"type": "feature", "title": "Missing parent"},
            {"type": "phase", "title": "Unknown dependency", "dependencies": ["TEST-999"]},
            {"type": "phase", "title": "Wrong key", "dependencies": ["APP-1"]},
            {"type": "phase", "title": []},
            {"type": [], "title": "Bad"},
        ]:
            with self.subTest(data=data), self.assertRaises(ValidationError):
                self.store.create(data)
        self.assertEqual(before, self.store.list())
        self.assertEqual(self.store.project()["next_number"], counter)
        with self.assertRaises(NotFoundError):
            self.store.get("TEST-999")
        for invalid_id in ("mvp", "../TEST-1", "TEST-0", "TEST-01", "TEST-1/extra"):
            with self.subTest(item_id=invalid_id), self.assertRaises(ValidationError):
                self.store.get(invalid_id)

    def test_dependency_readiness_status_and_completion(self):
        self.create("task", "Read files", "TEST-3", ["TEST-4"])
        self.assertFalse(self.store.get("TEST-5")["ready"])
        for status in ("in_progress", "done"):
            with self.assertRaises(ValidationError):
                self.store.update("TEST-5", {"status": status})
        self.store.update("TEST-4", {"status": "in_progress"})
        self.store.update("TEST-4", {"status": "done"})
        self.assertTrue(self.store.get("TEST-5")["ready"])
        self.assertEqual(self.store.get("TEST-1")["progress"], {"done": 1, "total": 2})
        with self.assertRaises(ValidationError):
            self.store.update("TEST-3", {"status": "done"})
        self.store.update("TEST-5", {"status": "done"})
        for key in ("TEST-3", "TEST-2", "TEST-1"):
            self.store.update(key, {"status": "done"})
        self.assertEqual(self.store.get("TEST-1")["status"], "done")
        with self.assertRaises(ValidationError):
            self.store.update("TEST-4", {"status": "pending"})
        with self.assertRaises(ValidationError):
            self.create("task", "Late task", "TEST-3")

    def test_inherited_dependencies_and_phase_cycles(self):
        self.create("phase", "Next", dependencies=["TEST-1"])
        self.create("epic", "Next epic", "TEST-5")
        self.create("feature", "Next feature", "TEST-6")
        self.create("task", "Next task", "TEST-7")
        self.assertEqual(self.store.get("TEST-8")["blocked_by"], ["TEST-1"])
        with self.assertRaises(ValidationError):
            self.store.update("TEST-8", {"status": "in_progress"})
        with self.assertRaises(ValidationError):
            self.store.update("TEST-1", {"dependencies": ["TEST-5"]})
        with self.assertRaises(ValidationError):
            self.store.update("TEST-4", {"dependencies": ["TEST-1"]})
        with self.assertRaises(ValidationError):
            self.store.update("TEST-3", {"dependencies": ["TEST-4"]})
        self.create("task", "Other task", "TEST-3", ["TEST-4"])
        with self.assertRaises(ValidationError):
            self.store.update("TEST-4", {"dependencies": ["TEST-9"]})

    def test_history_comments_and_revision_conflicts(self):
        self.store.update("TEST-4", {"status": "in_progress"}, "builder", revision=1)
        with self.assertRaises(ConflictError):
            self.store.comment("TEST-4", "Stale write", revision=1)
        item = self.store.comment("TEST-4", "Evidence: focused tests passed.", "builder", revision=2)
        self.assertEqual(item["revision"], 3)
        self.assertEqual(item["comments"][0]["actor"], "builder")
        self.assertEqual(item["history"][1]["changes"]["status"], {"from": "pending", "to": "in_progress"})
        self.assertEqual(item["history"][2]["action"], "commented")
        path = self.store.items_dir / "TEST-4.json"
        persisted = json.loads(path.read_text())
        self.assertNotIn("ready", persisted)
        self.assertEqual(Store(self.store.root).get("TEST-4"), item)
        self.assertEqual(self.store.update("TEST-4", {"status": "in_progress"})["revision"], 3)
        with self.assertRaises(ValidationError):
            self.store.comment("TEST-4", "   ")
        with self.assertRaises(ValidationError):
            self.store.update("TEST-4", {"parent_id": "TEST-2"})
        with self.assertRaises(ValidationError):
            self.store.update("TEST-4", {"title": "Changed"}, revision=True)

    def test_concurrent_comments_are_not_lost(self):
        def comment(index):
            Store(self.store.root).comment("TEST-4", f"Comment {index}", f"agent-{index}")
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(comment, range(12)))
        item = self.store.get("TEST-4")
        self.assertEqual(len(item["comments"]), 12)
        self.assertEqual(item["revision"], 13)
        self.assertEqual(len(item["history"]), 13)

    def test_symlinked_work_directories_and_item_files_are_refused(self):
        outside = Path(self.directory.name) / "outside"
        outside.mkdir()
        item_path = self.store.items_dir / "TEST-4.json"
        item_target = outside / "TEST-4.json"
        item_path.replace(item_target)
        item_path.symlink_to(item_target)
        before = item_target.read_text()
        for action in (self.store.list, lambda: self.store.comment("TEST-4", "Must not be written")):
            with self.assertRaisesRegex(ValidationError, "symbolic link"):
                action()
        self.assertEqual(item_target.read_text(), before)
        item_path.unlink()
        item_target.replace(item_path)

        items_target = outside / "items"
        self.store.items_dir.replace(items_target)
        self.store.items_dir.symlink_to(items_target, target_is_directory=True)
        for action in (self.store.list, lambda: self.create("phase", "Must not be written")):
            with self.assertRaisesRegex(ValidationError, "symbolic link"):
                action()
        self.assertEqual(len(list(items_target.glob("*.json"))), 4)
        self.store.items_dir.unlink()
        items_target.replace(self.store.items_dir)
        self.assertEqual(len(self.store.list()), 4)

        linked = Store(Path(self.directory.name) / "linked-work")
        linked.root.symlink_to(self.store.root, target_is_directory=True)
        self.assertTrue(linked.root.is_symlink())
        with self.assertRaisesRegex(ValidationError, "symbolic link"):
            linked.list()

    def test_only_the_changed_item_is_rewritten_and_corruption_is_explicit(self):
        parent = self.store.items_dir / "TEST-1.json"
        before = parent.read_bytes()
        self.store.comment("TEST-4", "Small focused Git diff")
        self.assertEqual(parent.read_bytes(), before)
        path = self.store.items_dir / "TEST-4.json"
        path.write_text("{broken", encoding="utf-8")
        with self.assertRaisesRegex(ValidationError, "Invalid work-item file"):
            self.store.list()


if __name__ == "__main__":
    unittest.main()
