import argparse
import json
import sys

from .store import ConflictError, NotFoundError, STATUSES, Store, TYPES, ValidationError


def main(argv=None):
    parser = argparse.ArgumentParser(description="Git-backed phase / epic / feature / task planning")
    parser.add_argument("--root", default=".work", help="Work-item directory (default: .work)")
    commands = parser.add_subparsers(dest="command", required=True)
    initialize = commands.add_parser("init", help="Initialize a project with a 3-4 letter key")
    initialize.add_argument("--key", required=True, help="Uppercase project key, e.g. APP or DEMO")
    initialize.add_argument("--demo", action="store_true", help="Mark all work items as simulated demo data")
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
    serve = commands.add_parser("serve", help="Serve the loopback-only API and dashboard")
    serve.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    store = Store(args.root)
    try:
        if args.command == "serve":
            from .server import run
            run(store, args.port)
            return
        if args.command == "init":
            result = store.initialize(args.key, args.demo)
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
