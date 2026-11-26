import argparse
import json
import sys

from .repo_setup import derive_key, prepare_repository
from .server import DEFAULT_PORT
from .store import ConflictError, NotFoundError, STATUSES, Store, TYPES, ValidationError


def main(argv=None):
    parser = argparse.ArgumentParser(prog="agent-plan", description="Git-backed phase / epic / feature / task planning")
    parser.add_argument("--root", default=".work", help="Work-item directory (default: .work)")
    commands = parser.add_subparsers(dest="command", required=True)
    initialize = commands.add_parser(
        "init",
        help="Set up Agent Plan in this repository (plan data, Copilot skill and instructions)",
        description="Initialize the plan in --root (default .work) and set up Copilot in the directory "
        "containing it. Safe to re-run: it refreshes the Copilot files and never overwrites work items.",
    )
    initialize.add_argument("--key", help="3-4 uppercase letter project key, e.g. APP (default: derived from the directory name)")
    initialize.add_argument("--demo", action="store_true", help="Mark all work items as simulated demo data")
    initialize.add_argument("--data-only", action="store_true", help="Only initialize plan data; skip Copilot and .gitignore setup")
    commands.add_parser("project", help="Show project key, demo setting and next item number")
    listing = commands.add_parser("list", help="List work items as JSON")
    listing.add_argument("--ready", action="store_true", help="Only pending items with no dependency blockers")
    listing.add_argument("--type", choices=TYPES)
    listing.add_argument("--status", choices=STATUSES)
    show = commands.add_parser("show")
    show.add_argument("id")
    create = commands.add_parser("create")
    create.add_argument("type", choices=TYPES)
    create.add_argument("title")
    create.add_argument("--parent", dest="parent_id")
    create.add_argument("--description", default="")
    create.add_argument("--accept", dest="acceptance_criteria", action="append", default=[])
    create.add_argument("--depends-on", dest="dependencies", action="append", default=[])
    create.add_argument("--actor", default="agent")
    update = commands.add_parser("update")
    update.add_argument("id")
    update.add_argument("--title")
    update.add_argument("--description")
    update.add_argument("--status", choices=STATUSES)
    update.add_argument("--accept", dest="acceptance_criteria", action="append")
    update.add_argument("--depends-on", dest="dependencies", action="append")
    update.add_argument("--clear-dependencies", action="store_true")
    update.add_argument("--clear-acceptance", action="store_true")
    update.add_argument("--actor", default="agent")
    update.add_argument("--revision", type=int)
    comment = commands.add_parser("comment")
    comment.add_argument("id")
    comment.add_argument("body")
    comment.add_argument("--actor", default="agent")
    comment.add_argument("--revision", type=int)
    commands.add_parser("validate", help="Validate every item and the full dependency graph")
    for name, help_text in (
        ("ui", "Open the plan in your browser; keeps running until Ctrl-C"),
        ("serve", "Serve the loopback-only API and dashboard without opening a browser"),
    ):
        serve = commands.add_parser(name, help=help_text)
        serve.add_argument("--port", type=int, help=f"Port (default: first free port from {DEFAULT_PORT})")
        if name == "ui":
            serve.add_argument("--no-browser", action="store_true", help="Print the URL without opening a browser")
    args = parser.parse_args(argv)
    store = Store(args.root)
    try:
        if args.command in ("ui", "serve"):
            from .server import run
            run(store, args.port, open_browser=args.command == "ui" and not args.no_browser)
            return
        if args.command == "init":
            key = args.key
            if key is None:
                key = store.project()["key"] if store.project_path.exists() else derive_key(store.root.parent.name)
            result = {"project": store.initialize(key, args.demo), "root": str(store.root)}
            if not args.data_only and not args.demo:
                result["repository"] = str(store.root.parent)
                result["files"] = prepare_repository(store.root.parent)
                result["next"] = "Ask Copilot to plan your work; run 'agent-plan ui' to view the plan"
        elif args.command == "project":
            result = store.project()
        elif args.command == "validate":
            items = store.list()
            result = {"root": str(store.root), "valid": True, "items": len(items)}
        elif args.command == "list":
            result = [
                item for item in store.list()
                if (not args.ready or item["ready"])
                and (args.type is None or item["type"] == args.type)
                and (args.status is None or item["status"] == args.status)
            ]
        elif args.command == "show":
            result = store.get(args.id)
        elif args.command == "create":
            result = store.create({
                key: value for key, value in vars(args).items()
                if key in ("type", "title", "parent_id", "description", "acceptance_criteria", "dependencies")
            }, args.actor)
        elif args.command == "update":
            if args.clear_dependencies and args.dependencies is not None:
                raise ValidationError("Do not combine --clear-dependencies with --depends-on")
            if args.clear_acceptance and args.acceptance_criteria is not None:
                raise ValidationError("Do not combine --clear-acceptance with --accept")
            changes = {
                key: value for key, value in vars(args).items()
                if key in ("title", "description", "status", "acceptance_criteria", "dependencies") and value is not None
            }
            if args.clear_dependencies:
                changes["dependencies"] = []
            if args.clear_acceptance:
                changes["acceptance_criteria"] = []
            result = store.update(args.id, changes, args.actor, args.revision)
        else:
            result = store.comment(args.id, args.body, args.actor, args.revision)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValidationError, NotFoundError, ConflictError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
