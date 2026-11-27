import copy
import fcntl
import json
import os
import re
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


TYPES = ("phase", "epic", "feature", "task")
STATUSES = ("pending", "in_progress", "blocked", "done")
PARENTS = {"phase": None, "epic": "phase", "feature": "epic", "task": "feature"}
EDITABLE = {"title", "description", "acceptance_criteria", "dependencies", "status"}
CREATE_FIELDS = EDITABLE | {"id", "type", "parent_id"}
ID_PATTERN = re.compile(r"[A-Z]{3,4}-[1-9][0-9]*\Z")
KEY_PATTERN = re.compile(r"[A-Z]{3,4}\Z")
NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


class ValidationError(Exception):
    pass


class StorageError(ValidationError):
    pass


class NotFoundError(Exception):
    pass


class ConflictError(Exception):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def text(value, field, allow_empty=False):
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ValidationError(f"{field} must be a non-empty string")
    if len(value) > 20000:
        raise ValidationError(f"{field} exceeds 20,000 characters")
    return value


def identifier(value):
    if not isinstance(value, str) or len(value) > 80 or not ID_PATTERN.fullmatch(value):
        raise ValidationError("IDs must use a 3-4 uppercase letter project key and positive number, e.g. APP-1")
    return value


def project_key(value):
    if not isinstance(value, str) or not KEY_PATTERN.fullmatch(value):
        raise ValidationError("Project key must be 3 or 4 uppercase letters, e.g. APP or DEMO")
    return value


def string_list(value, field):
    if not isinstance(value, list):
        raise ValidationError(f"{field} must be an array of strings")
    for entry in value:
        text(entry, field)
    if len(set(value)) != len(value):
        raise ValidationError(f"{field} must not contain duplicates")


class Store:
    def __init__(self, root):
        root = Path(os.path.abspath(root))
        # Resolve only the parents so a symlinked work directory is refused rather than followed.
        self.root = root.parent.resolve() / root.name if root.name else root
        self.items_dir = self.root / "items"
        self.project_path = self.root / "project.json"

    def initialize(self, key, is_demo=False):
        project_key(key)
        if type(is_demo) is not bool:
            raise ValidationError("is_demo must be a boolean")
        with self._locked():
            if self.project_path.exists():
                project = self._project()
                if project["key"] != key or project["is_demo"] != is_demo:
                    raise ConflictError("Project is already initialized with a different key or demo setting")
                self._read()
                return project
            if any(self.items_dir.glob("*.json")):
                raise ConflictError("Existing work items need migration; initialization will not overwrite them")
            project = {"schema_version": 1, "key": key, "next_number": 1, "is_demo": is_demo}
            self._write_json(self.project_path, project)
            return project

    def _project(self):
        try:
            project = json.loads(self._read_text(self.project_path))
        except FileNotFoundError as exc:
            raise StorageError("Project is not initialized; run 'agent-plan init' in your repository") from exc
        except (OSError, ValueError) as exc:
            raise StorageError(f"Invalid project file {self.project_path}: {exc}") from exc
        if not isinstance(project, dict) or set(project) != {"schema_version", "key", "next_number", "is_demo"}:
            raise StorageError("Invalid project metadata fields")
        try:
            project_key(project["key"])
        except ValidationError as exc:
            raise StorageError(f"Invalid project key: {exc}") from exc
        if type(project["schema_version"]) is not int or project["schema_version"] != 1 or type(project["is_demo"]) is not bool:
            raise StorageError("Invalid project schema or demo setting")
        if type(project["next_number"]) is not int or project["next_number"] < 1:
            raise StorageError("Project next_number must be a positive integer")
        return project

    def project(self):
        with self._locked():
            return self._project()

    @staticmethod
    def _refuse_link(path):
        if path.is_symlink():
            raise StorageError(f"Refusing to follow symbolic link {path}; work directories and item files must not be links")

    def _read_text(self, path):
        self._refuse_link(path)
        with os.fdopen(os.open(path, os.O_RDONLY | NOFOLLOW), encoding="utf-8") as source:
            return source.read()

    @contextmanager
    def _locked(self):
        lock_path = self.root / ".lock"
        for path in (self.root, self.items_dir, self.project_path, lock_path):
            self._refuse_link(path)
        self.items_dir.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | NOFOLLOW, 0o644), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def _read(self):
        project = self._project()
        items = {}
        for path in sorted(self.items_dir.glob("*.json")):
            try:
                item = json.loads(self._read_text(path))
                if not isinstance(item, dict) or item.get("id") != path.stem:
                    raise ValidationError("filename and item ID must match")
                self._validate_record(item)
                if not item["id"].startswith(project["key"] + "-"):
                    raise ValidationError("work-item ID belongs to a different project key")
                items[item["id"]] = item
            except (OSError, ValueError, ValidationError) as exc:
                raise StorageError(f"Invalid work-item file {path}: {exc}") from exc
        self._validate_graph(items)
        if any(int(item_id.split("-")[1]) >= project["next_number"] for item_id in items):
            raise StorageError("Project next_number must exceed all existing item numbers; reconcile project.json")
        return items

    def _validate_record(self, item):
        expected = CREATE_FIELDS | {
            "schema_version", "revision", "created_at", "updated_at", "comments", "history"
        }
        if set(item) != expected or item.get("schema_version") != 1:
            raise ValidationError("unsupported schema or unexpected/missing work-item fields")
        identifier(item["id"])
        if item["type"] not in TYPES or item["status"] not in STATUSES:
            raise ValidationError("invalid item type or status")
        text(item["title"], "title")
        text(item["description"], "description", allow_empty=True)
        string_list(item["acceptance_criteria"], "acceptance_criteria")
        string_list(item["dependencies"], "dependencies")
        for dependency in item["dependencies"]:
            identifier(dependency)
        if item["parent_id"] is not None:
            identifier(item["parent_id"])
        if type(item["revision"]) is not int or item["revision"] < 1:
            raise ValidationError("revision must be a positive integer")
        for field in ("created_at", "updated_at"):
            text(item[field], field)
        if not isinstance(item["comments"], list) or not isinstance(item["history"], list):
            raise ValidationError("comments and history must be arrays")
        if len(item["history"]) != item["revision"]:
            raise ValidationError("history length must match revision")
        for revision, event in enumerate(item["history"], 1):
            if not isinstance(event, dict) or set(event) != {"revision", "at", "actor", "action", "changes"}:
                raise ValidationError("invalid history event")
            if event["revision"] != revision or event["action"] not in ("created", "updated", "commented"):
                raise ValidationError("invalid history revision or action")
            text(event["at"], "history timestamp")
            text(event["actor"], "actor")
            if not isinstance(event["changes"], dict):
                raise ValidationError("history changes must be an object")
        for comment in item["comments"]:
            if not isinstance(comment, dict) or set(comment) != {"id", "at", "actor", "body"}:
                raise ValidationError("invalid comment")
            for field in comment:
                text(comment[field], f"comment {field}")

    @staticmethod
    def _children(items, item_id):
        children = [item for item in items.values() if item["parent_id"] == item_id]
        return [item["id"] for item in sorted(children, key=lambda item: (item["created_at"], item["id"]))]

    @staticmethod
    def _dependencies(items, item_id):
        dependencies = set()
        current = items[item_id]
        while True:
            dependencies.update(current["dependencies"])
            if current["parent_id"] is None:
                return sorted(dependencies)
            current = items[current["parent_id"]]

    def _blockers(self, items, item_id):
        return [
            dependency for dependency in self._dependencies(items, item_id)
            if items[dependency]["status"] != "done"
        ]

    def _validate_graph(self, items):
        for item in items.values():
            parent_type = PARENTS[item["type"]]
            parent = items.get(item["parent_id"])
            if parent_type is None:
                if item["parent_id"] is not None:
                    raise ValidationError("phases cannot have parents")
            elif parent is None or parent["type"] != parent_type:
                raise ValidationError(f'{item["id"]} needs a {parent_type} parent')
            for dependency in item["dependencies"]:
                if dependency not in items:
                    raise ValidationError(f'{item["id"]} has unknown dependency {dependency}')

        # Completion requires both children and inherited prerequisites.
        edges = {
            key: set(self._children(items, key)) | set(self._dependencies(items, key))
            for key in items
        }
        visiting, visited = set(), set()

        def visit(key):
            if key in visiting:
                raise ValidationError(f"Dependency/completion cycle involving {key}")
            if key in visited:
                return
            visiting.add(key)
            for dependency in edges[key]:
                visit(dependency)
            visiting.remove(key)
            visited.add(key)

        for key in items:
            visit(key)
        for item in items.values():
            if item["status"] in ("in_progress", "done"):
                blockers = self._blockers(items, item["id"])
                if blockers:
                    raise ValidationError(f'{item["id"]} has unfinished dependencies: {", ".join(blockers)}')
            if item["status"] == "done" and item["type"] != "task":
                children = self._children(items, item["id"])
                if not children or any(items[key]["status"] != "done" for key in children):
                    raise ValidationError(f'{item["id"]} cannot be done until all its children are done')

    def _write(self, item):
        path = self.items_dir / (item["id"] + ".json")
        self._write_json(path, item)

    @staticmethod
    def _write_json(path, data):
        fd, temporary = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                output.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, path)
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def _view(self, items, item_id):
        item = copy.deepcopy(items[item_id])
        item["children"] = self._children(items, item_id)
        item["blocked_by"] = self._blockers(items, item_id)
        item["ready"] = item["status"] == "pending" and not item["blocked_by"]

        def leaves(key):
            children = self._children(items, key)
            return [leaf for child in children for leaf in leaves(child)] if children else [key]

        leaf_ids = leaves(item_id)
        item["progress"] = {
            "done": sum(items[key]["status"] == "done" for key in leaf_ids),
            "total": len(leaf_ids),
        }
        return item

    def list(self):
        with self._locked():
            items = self._read()
            ordered = sorted(items.values(), key=lambda item: (item["created_at"], item["id"]))
            return [self._view(items, item["id"]) for item in ordered]

    def get(self, item_id):
        identifier(item_id)
        with self._locked():
            items = self._read()
            if item_id not in items:
                raise NotFoundError(f"Unknown item: {item_id}")
            return self._view(items, item_id)

    @staticmethod
    def _event(item, actor, action, changes):
        item["history"].append({
            "revision": item["revision"], "at": item["updated_at"],
            "actor": actor, "action": action, "changes": changes,
        })

    def create(self, data, actor="agent"):
        text(actor, "actor")
        if not isinstance(data, dict) or set(data) - (CREATE_FIELDS - {"id"}):
            raise ValidationError("create requires known work-item fields; IDs are allocated automatically")
        for field in ("type", "title"):
            if field not in data:
                raise ValidationError(f"Missing field: {field}")
        with self._locked():
            items = self._read()
            project = self._project()
            item_id = f'{project["key"]}-{project["next_number"]}'
            now = timestamp()
            item = {
                "schema_version": 1, "id": item_id, "type": data["type"],
                "parent_id": data.get("parent_id"), "title": data["title"],
                "description": data.get("description", ""),
                "acceptance_criteria": data.get("acceptance_criteria", []),
                "dependencies": data.get("dependencies", []),
                "status": data.get("status", "pending"),
                "revision": 1, "created_at": now, "updated_at": now,
                "comments": [], "history": [],
            }
            self._event(item, actor, "created", {
                field: {"from": None, "to": item[field]} for field in sorted(CREATE_FIELDS)
            })
            self._validate_record(item)
            items[item["id"]] = item
            self._validate_graph(items)
            # Reserve first: a crash can leave a gap, but never reuse an allocated ID.
            project["next_number"] += 1
            self._write_json(self.project_path, project)
            self._write(item)
            return self._view(items, item["id"])

    def update(self, item_id, changes, actor="agent", revision=None):
        if not isinstance(changes, dict) or not changes or set(changes) - EDITABLE:
            raise ValidationError("update needs at least one editable field; IDs and parents are immutable")
        return self._mutate(item_id, changes, actor, revision)

    def comment(self, item_id, body, actor="agent", revision=None):
        text(body, "comment body")
        return self._mutate(item_id, None, actor, revision, body)

    def _mutate(self, item_id, changes, actor, revision, body=None):
        identifier(item_id)
        text(actor, "actor")
        if revision is not None and (type(revision) is not int or revision < 1):
            raise ValidationError("revision must be a positive integer")
        with self._locked():
            items = self._read()
            if item_id not in items:
                raise NotFoundError(f"Unknown item: {item_id}")
            item = items[item_id]
            if revision is not None and revision != item["revision"]:
                raise ConflictError(f'Stale revision: expected {revision}, current {item["revision"]}; reload and retry')
            now = timestamp()
            if changes is not None:
                delta = {
                    key: {"from": item[key], "to": value}
                    for key, value in changes.items() if item[key] != value
                }
                if not delta:
                    return self._view(items, item_id)
                item.update(changes)
                action = "updated"
            else:
                comment = {"id": str(uuid.uuid4()), "at": now, "actor": actor, "body": body}
                item["comments"].append(comment)
                delta = {"comment": {"from": None, "to": comment}}
                action = "commented"
            item["revision"] += 1
            item["updated_at"] = now
            self._event(item, actor, action, delta)
            self._validate_record(item)
            self._validate_graph(items)
            self._write(item)
            return self._view(items, item_id)
