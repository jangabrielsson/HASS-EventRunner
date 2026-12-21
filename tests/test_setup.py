"""``eventrunner-cli setup`` scaffolding + the VS Code extension manifest."""

import json
from pathlib import Path

from eventrunner import setup


def test_setup_scaffolds_project(tmp_path):
    proj = tmp_path / "proj"

    assert setup.run(proj) == 0

    assert (proj / "AGENTS.md").is_file()
    assert (proj / "eventrunner.toml").is_file()
    assert (proj / "rules.es").is_file()
    assert (proj / ".vscode" / "settings.json").is_file()
    assert (proj / ".vscode" / "tasks.json").is_file()
    assert (proj / ".vscode" / "extensions.json").is_file()


def test_setup_is_idempotent(tmp_path):
    proj = tmp_path / "proj"

    setup.run(proj)
    (proj / "rules.es").write_text("log('mine')\n")
    setup.run(proj)

    # Existing files are not overwritten.
    assert (proj / "rules.es").read_text() == "log('mine')\n"


def test_setup_recommends_marketplace_extension(tmp_path):
    setup.run(tmp_path / "proj")
    rec = json.loads((tmp_path / "proj" / ".vscode" / "extensions.json").read_text())
    assert rec["recommendations"] == ["GsonSoft-development.eventrunner"]


def test_vscode_extension_is_valid():
    repo_root = Path(setup.__file__).resolve().parent.parent.parent
    pkg = json.loads((repo_root / "vscode" / "package.json").read_text(encoding="utf-8"))
    assert pkg["name"] == "eventrunner"
    assert pkg["publisher"] == "GsonSoft-development"
    assert pkg["contributes"]["languages"][0]["id"] == "eventscript"

    grammar = json.loads(
        (repo_root / "vscode" / "syntaxes" / "eventscript.tmLanguage.json").read_text(encoding="utf-8")
    )
    assert grammar["scopeName"] == "source.eventscript"
    assert "es" in grammar["fileTypes"]
