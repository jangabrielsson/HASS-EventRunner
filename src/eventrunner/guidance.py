"""Versioned, non-destructive project-guidance refresh (ADR 0008).

The ``eventrunner-cli guidance`` command family tracks the guidance files that
``setup`` scaffolds (``AGENTS.md``, ``docs/``, ``.github/skills/``,
``hass_server/``) and can refresh them after a CLI upgrade without overwriting
the user's edits.

The "current" side of the manifest is computed from the installed ``_setup``
templates at runtime, so it can never drift from the shipped files; the
"scaffolded" side is a local ``.eventrunner-guidance.json`` record that ``setup``
writes for the files it actually created.
"""

from __future__ import annotations

import hashlib
import json
from difflib import unified_diff
from pathlib import Path
from typing import Any

from . import __version__

_TEMPLATES = Path(__file__).resolve().parent / "_setup"

# Project-relative path -> template-relative path under ``_setup``. Skills are
# written to ``.github/skills/`` but shipped under ``skills/``, hence the split.
# User-owned files (eventrunner.toml, rules.es, .vscode/*, secrets.yaml) are
# deliberately excluded: `setup` writes them once, then they belong to the user.
GUIDANCE_FILES: dict[str, str] = {
    "AGENTS.md": "AGENTS.md",
    "docs/es-reference.md": "docs/es-reference.md",
    "docs/es-tutorial.md": "docs/es-tutorial.md",
    "docs/seed.md": "docs/seed.md",
    "docs/recipes.md": "docs/recipes.md",
    ".github/skills/develop-eventscript-rules/SKILL.md": "skills/develop-eventscript-rules/SKILL.md",
    ".github/skills/run-test-eventscript/SKILL.md": "skills/run-test-eventscript/SKILL.md",
    "hass_server/README.md": "hass_server/README.md",
    "hass_server/hass.sh": "hass_server/hass.sh",
    "hass_server/docker-compose.yml": "hass_server/docker-compose.yml",
    "hass_server/config/configuration.yaml": "hass_server/config/configuration.yaml",
}

RECORD_NAME = ".eventrunner-guidance.json"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _template_path(rel: str) -> Path:
    return _TEMPLATES / GUIDANCE_FILES[rel]


def manifest() -> dict[str, Any]:
    """Return ``{version, files: {project_rel: sha256}}`` for the shipped templates."""
    files: dict[str, str] = {}
    for rel in GUIDANCE_FILES:
        path = _template_path(rel)
        if path.is_file():
            files[rel] = _sha256(path.read_bytes())
    return {"version": __version__, "files": files}


def record_path(target: str | Path) -> Path:
    return Path(target) / RECORD_NAME


def load_record(target: str | Path) -> dict[str, Any] | None:
    path = record_path(target)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _disk_hash(target: Path, rel: str) -> str | None:
    path = target / rel
    if not path.is_file():
        return None
    return _sha256(path.read_bytes())


def classify(target: str | Path) -> dict[str, str]:
    """Map each guidance file to its state.

    ``missing`` / ``unmanaged`` / ``owned`` / ``up-to-date`` / ``stale`` /
    ``modified``. ``owned`` files (adopted via ``init``) are never auto-updated.
    """
    target = Path(target)
    current = manifest()["files"]
    record = load_record(target) or {}
    scaffolded = record.get("files", {}) if isinstance(record.get("files"), dict) else {}
    owned = set(record.get("owned", []) or [])
    states: dict[str, str] = {}
    for rel in GUIDANCE_FILES:
        disk_hash = _disk_hash(target, rel)
        if disk_hash is None:
            states[rel] = "missing"
        elif rel in owned:
            states[rel] = "owned"
        elif rel not in scaffolded:
            states[rel] = "unmanaged"
        elif disk_hash == current.get(rel):
            states[rel] = "up-to-date"
        elif disk_hash == scaffolded[rel]:
            states[rel] = "stale"
        else:
            states[rel] = "modified"
    return states


def write_record(target: str | Path, files: dict[str, str], owned: list[str] | None = None) -> None:
    record: dict[str, Any] = {"version": __version__, "files": files}
    if owned:
        record["owned"] = owned
    record_path(target).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def init(target: str | Path) -> tuple[list[str], list[str]]:
    """Adopt current on-disk files as the baseline (``owned`` when customized).

    Files identical to the shipped template become pristine (auto-updatable);
    files that differ become ``owned`` (never auto-updated). Returns
    ``(pristine, owned)``.
    """
    target = Path(target)
    current = manifest()["files"]
    pristine: dict[str, str] = {}
    owned: list[str] = []
    for rel in GUIDANCE_FILES:
        disk_hash = _disk_hash(target, rel)
        if disk_hash is None:
            continue
        if disk_hash == current.get(rel):
            pristine[rel] = disk_hash
        else:
            owned.append(rel)
    write_record(target, pristine, owned)
    return sorted(pristine), sorted(owned)


def update(target: str | Path) -> list[tuple[str, str]]:
    """Copy current templates into ``missing``/``stale`` files only."""
    target = Path(target)
    current = manifest()["files"]
    states = classify(target)
    record = load_record(target) or {}
    scaffolded = dict(record.get("files", {})) if isinstance(record.get("files"), dict) else {}

    actions: list[tuple[str, str]] = []
    for rel, state in states.items():
        if state in ("missing", "stale"):
            destination = target / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(_template_path(rel).read_bytes())
            scaffolded[rel] = current[rel]
            actions.append((rel, "copied" if state == "missing" else "updated"))
        else:
            actions.append((rel, "skipped (" + state + ")"))
    write_record(target, scaffolded, list(record.get("owned", []) or []))
    return actions


def diff(target: str | Path) -> list[tuple[str, str]]:
    """Return ``(project_rel, unified_diff)`` for stale/modified files."""
    target = Path(target)
    states = classify(target)
    diffs: list[tuple[str, str]] = []
    for rel, state in states.items():
        if state not in ("stale", "modified"):
            continue
        disk = (target / rel).read_text(encoding="utf-8").splitlines(keepends=True)
        template = _template_path(rel).read_text(encoding="utf-8").splitlines(keepends=True)
        text = "".join(
            unified_diff(disk, template, fromfile=rel, tofile=f"{rel} (template)")
        )
        diffs.append((rel, text))
    return diffs
