"""``eventrunner-cli setup`` — scaffold a rules project.

Writes starter files into a target directory: ``AGENTS.md`` (rule-authoring
guidance for agents), ``eventrunner.toml`` + ``rules.es``, ``.vscode/`` debug
launch/task files, agent skills under ``.github/skills/``, and the reference
docs under ``docs/``. Everything points at the installed ``eventrunner-cli``
console script, so it works on macOS and Windows.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from . import guidance

_TEMPLATES = Path(__file__).resolve().parent / "_setup"

_SKILLS = ("develop-eventscript-rules", "run-test-eventscript")
_DOCS = ("es-reference.md", "es-tutorial.md", "seed.md", "recipes.md", "scenario.md", "guidance.md")
_VSCODE = ("settings.json", "tasks.json", "extensions.json", "launch.json")
_HASS_SERVER = (
    "hass.sh",
    "docker-compose.yml",
    "config/configuration.yaml",
    "config/secrets.yaml",
    "README.md",
)


def _copy_if_absent(src: Path, dst: Path) -> bool:
    """Copy ``src`` to ``dst`` unless it already exists. Returns True when written."""
    if dst.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True


def _write_guidance_record(target: Path, written: list[str]) -> None:
    """Record the hashes of the guidance files this setup just wrote (ADR 0008)."""
    written_guidance = [label for label in written if label in guidance.GUIDANCE_FILES]
    if not written_guidance:
        return
    record = guidance.load_record(target) or {}
    files = dict(record.get("files", {})) if isinstance(record.get("files"), dict) else {}
    current = guidance.manifest()["files"]
    for label in written_guidance:
        files[label] = current[label]
    guidance.write_record(target, files)


def run(target: str | Path = ".") -> int:
    """Scaffold the project and return the process exit code."""
    target = Path(target).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)

    written: list[str] = []
    skipped: list[str] = []

    def copy(src: Path, dst: Path, label: str) -> None:
        if _copy_if_absent(src, dst):
            written.append(label)
        else:
            skipped.append(label)

    copy(_TEMPLATES / "AGENTS.md", target / "AGENTS.md", "AGENTS.md")

    for name in ("eventrunner.toml", "rules.es"):
        copy(_TEMPLATES / f"{name}.example", target / name, name)

    for name in _VSCODE:
        copy(_TEMPLATES / "vscode" / name, target / ".vscode" / name, f".vscode/{name}")

    for skill in _SKILLS:
        copy(
            _TEMPLATES / "skills" / skill / "SKILL.md",
            target / ".github" / "skills" / skill / "SKILL.md",
            f".github/skills/{skill}/SKILL.md",
        )

    for name in _DOCS:
        copy(_TEMPLATES / "docs" / name, target / "docs" / name, f"docs/{name}")

    for rel in _HASS_SERVER:
        copy(
            _TEMPLATES / "hass_server" / rel,
            target / "hass_server" / rel,
            f"hass_server/{rel}",
        )

    print(f"eventrunner: setup -> {target}")
    for name in written:
        print(f"  wrote {name}")
    for name in skipped:
        print(f"  kept {name} (already exists)")
    print("  .vscode/extensions.json recommends GsonSoft-development.eventrunner")
    print("  (install it from the VS Code Marketplace for .es syntax highlighting)")
    print("  .vscode/launch.json: offline / test container / production debug configs")
    _write_guidance_record(target, written)
    return 0
