"""``eventrunner-cli setup`` — scaffold a rules project.

Writes starter files into a target directory and installs the EventScript
syntax-highlighting extension into VS Code's user extension directory, so
``.es`` rule files get colored without a marketplace release.
"""

from __future__ import annotations

import shutil
from pathlib import Path

_TEMPLATES = Path(__file__).resolve().parent / "_setup"
_EXTENSION_ID = "eventrunner.eventscript"
_EXTENSION_VERSION = "0.0.0"


def _copy_if_absent(src: Path, dst: Path) -> bool:
    """Copy ``src`` to ``dst`` unless it already exists. Returns True when written."""
    if dst.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    return True


def _install_vscode_extension() -> Path:
    """Install the grammar into ``~/.vscode/extensions`` (idempotent)."""
    target = (
        Path.home()
        / ".vscode"
        / "extensions"
        / f"{_EXTENSION_ID}-{_EXTENSION_VERSION}"
    )
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(_TEMPLATES / "vscode_ext", target)
    return target


def run(target: str | Path = ".") -> int:
    """Scaffold the project and return the process exit code."""
    target = Path(target).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)

    written: list[str] = []
    skipped: list[str] = []

    for name in ("AGENTS.md",):
        if _copy_if_absent(_TEMPLATES / name, target / name):
            written.append(name)
        else:
            skipped.append(name)

    for name in ("eventrunner.toml", "rules.es"):
        src = _TEMPLATES / f"{name}.example"
        if _copy_if_absent(src, target / name):
            written.append(name)
        else:
            skipped.append(name)

    vscode = target / ".vscode"
    for name in ("settings.json", "tasks.json", "extensions.json"):
        if _copy_if_absent(_TEMPLATES / "vscode" / name, vscode / name):
            written.append(f".vscode/{name}")
        else:
            skipped.append(f".vscode/{name}")

    ext_dir = _install_vscode_extension()

    print(f"eventrunner: setup -> {target}")
    for name in written:
        print(f"  wrote {name}")
    for name in skipped:
        print(f"  kept {name} (already exists)")
    print(f"  installed VS Code extension -> {ext_dir}")
    print("  reload the VS Code window to enable .es syntax highlighting")
    return 0
