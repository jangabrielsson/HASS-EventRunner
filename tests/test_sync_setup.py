"""The scaffolded templates must stay byte-identical to their canonical sources."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_scaffold_templates_in_sync():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "sync-setup.py"), "--check"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stdout + result.stderr
