#!/usr/bin/env python3
"""Sync scaffold templates from their canonical repo sources.

The files ``eventrunner-cli setup`` installs into user projects are copies of
canonical sources in this repository. Keep them byte-identical so the scaffold
never drifts:

* ``docs/*.md``            -> ``src/eventrunner/_setup/docs/*.md``
* ``.github/skills/<s>/SKILL.md`` -> ``src/eventrunner/_setup/skills/<s>/SKILL.md``

Run ``python3 scripts/sync-setup.py`` after editing a canonical source, or pass
``--check`` to fail (nonzero) when anything is out of sync.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# docs filename -> scaffold docs filename (identical names today)
DOCS: tuple[str, ...] = (
    "es-reference.md",
    "es-tutorial.md",
    "seed.md",
    "recipes.md",
    "scenario.md",
    "guidance.md",
)

# skill directory -> its scaffold skill directory
SKILLS: tuple[str, ...] = ("develop-eventscript-rules",)


def pairs() -> list[tuple[Path, Path]]:
    """Return ``(canonical, scaffold)`` pairs, canonical first."""
    out: list[tuple[Path, Path]] = []
    for name in DOCS:
        out.append((ROOT / "docs" / name, ROOT / "src" / "eventrunner" / "_setup" / "docs" / name))
    for skill in SKILLS:
        out.append(
            (
                ROOT / ".github" / "skills" / skill / "SKILL.md",
                ROOT / "src" / "eventrunner" / "_setup" / "skills" / skill / "SKILL.md",
            )
        )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if any scaffold is out of sync")
    args = parser.parse_args(argv)

    changed = False
    for source, target in pairs():
        if not source.is_file():
            print(f"error: canonical source missing: {source.relative_to(ROOT)}", file=sys.stderr)
            return 1
        source_text = source.read_text(encoding="utf-8")
        if target.is_file() and target.read_text(encoding="utf-8") == source_text:
            continue
        changed = True
        if args.check:
            print(f"out of sync: {target.relative_to(ROOT)}")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source_text, encoding="utf-8")
        print(f"synced {target.relative_to(ROOT)}")

    if args.check and changed:
        print("run `python3 scripts/sync-setup.py` to sync", file=sys.stderr)
        return 1
    if not changed:
        print("scaffold templates up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
