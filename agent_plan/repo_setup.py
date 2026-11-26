"""Prepare an application repository so Copilot follows Agent Plan."""
import re
from pathlib import Path

from .store import ValidationError


TEMPLATES = Path(__file__).parent / "templates"
SKILL_PATH = Path(".github/skills/work-planning/SKILL.md")
INSTRUCTIONS_PATH = Path(".github/copilot-instructions.md")
SKILL_MARKER = "<!-- Managed by agent-plan init"
BLOCK_START = "<!-- agent-plan:start -->"
BLOCK_END = "<!-- agent-plan:end -->"
GITIGNORE_ENTRIES = (".work/.lock", ".work/.*.tmp", ".work/items/.*.tmp")


def derive_key(name):
    """Suggest a 3-4 letter key from a directory name, e.g. my-shop-app -> MSA."""
    words = [word for word in re.split(r"[^A-Za-z]+", name) if word]
    initials = "".join(word[0] for word in words).upper()
    if 3 <= len(initials) <= 4:
        return initials
    letters = "".join(words).upper()
    if len(letters) < 3:
        raise ValidationError(f"Cannot derive a project key from {name!r}; pass --key with 3-4 uppercase letters")
    return letters[:4]


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _skill(repo):
    path = repo / SKILL_PATH
    content = (TEMPLATES / "SKILL.md").read_text(encoding="utf-8")
    if not path.exists():
        _write(path, content)
        return "created"
    current = path.read_text(encoding="utf-8")
    if current == content:
        return "unchanged"
    if SKILL_MARKER not in current:
        return "kept (locally customized)"
    _write(path, content)
    return "updated"


def _instructions(repo):
    path = repo / INSTRUCTIONS_PATH
    block = f"{BLOCK_START}\n{(TEMPLATES / 'copilot-instructions.md').read_text(encoding='utf-8').strip()}\n{BLOCK_END}\n"
    if not path.exists():
        _write(path, block)
        return "created"
    current = path.read_text(encoding="utf-8")
    start, end = current.find(BLOCK_START), current.find(BLOCK_END)
    if start == -1 or end == -1 or end < start:
        separator = "" if not current or current.endswith("\n\n") else ("\n" if current.endswith("\n") else "\n\n")
        _write(path, current + separator + block)
        return "appended"
    updated = current[:start] + block.rstrip("\n") + current[end + len(BLOCK_END):]
    if updated == current:
        return "unchanged"
    _write(path, updated)
    return "updated"


def _gitignore(repo):
    path = repo / ".gitignore"
    current = path.read_text(encoding="utf-8") if path.exists() else ""
    present = {line.strip() for line in current.splitlines()}
    missing = [entry for entry in GITIGNORE_ENTRIES if entry not in present]
    if not missing:
        return "unchanged"
    prefix = "" if not current or current.endswith("\n") else "\n"
    _write(path, current + prefix + "# Agent Plan local lock/temp files\n" + "\n".join(missing) + "\n")
    return "updated" if current else "created"


def prepare_repository(repo):
    """Install/refresh the skill, Copilot instructions and .gitignore entries. Idempotent."""
    repo = Path(repo).resolve()
    return {
        str(SKILL_PATH): _skill(repo),
        str(INSTRUCTIONS_PATH): _instructions(repo),
        ".gitignore": _gitignore(repo),
    }
