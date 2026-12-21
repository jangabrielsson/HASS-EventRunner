import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_rendered_docs_are_up_to_date():
    """Committed docs/*.html must match the markdown sources.

    Run ``.venv/bin/python scripts/render-docs-html.py`` to regenerate them
    after editing a doc.
    """
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "render-docs-html.py"), "--check"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stdout + result.stderr
