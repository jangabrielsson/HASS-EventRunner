"""``eventrunner-cli setup`` — scaffold a rules project.

Writes starter files into a target directory: ``AGENTS.md`` (rule-authoring
guidance for agents), ``eventrunner.toml`` + ``rules.es``, and ``.vscode/``
task/association files. The ``.vscode/extensions.json`` recommends the
EventRunner syntax-highlighting extension (published to the Marketplace by
the repository's release workflow).
"""

from __future__ import annotations

import shutil
from pathlib import Path

_TEMPLATES = Path(__file__).resolve().parent / "_setup"


def _copy_if_absent(src: Path, dst: Path) -> bool:
    """Copy ``src`` to ``dst`` unless it already exists. Returns True when written."""
    if dst.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    return True


def run(target: str | Path = ".") -> int:
    """Scaffold the project and return the process exit code."""
    target = Path(target).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)

    written: list[str] = []
    skipped: list[str] = []

    if _copy_if_absent(_TEMPLATES / "AGENTS.md", target / "AGENTS.md"):
        written.append("AGENTS.md")
    else:
        skipped.append("AGENTS.md")

    for name in ("eventrunner.toml", "rules.es"):
        if _copy_if_absent(_TEMPLATES / f"{name}.example", target / name):
            written.append(name)
        else:
            skipped.append(name)

    vscode = target / ".vscode"
    for name in ("settings.json", "tasks.json", "extensions.json"):
        if _copy_if_absent(_TEMPLATES / "vscode" / name, vscode / name):
            written.append(f".vscode/{name}")
        else:
            skipped.append(f".vscode/{name}")

    print(f"eventrunner: setup -> {target}")
    for name in written:
        print(f"  wrote {name}")
    for name in skipped:
        print(f"  kept {name} (already exists)")
    print("  .vscode/extensions.json recommends GsonSoft-development.eventrunner")
    print("  (install it from the VS Code Marketplace for .es syntax highlighting)")
    return 0
