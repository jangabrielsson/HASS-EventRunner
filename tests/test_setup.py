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
    assert (proj / ".vscode" / "launch.json").is_file()
    assert (proj / ".github" / "skills" / "develop-eventscript-rules" / "SKILL.md").is_file()
    assert (proj / ".github" / "skills" / "run-test-eventscript" / "SKILL.md").is_file()
    assert (proj / "docs" / "es-reference.md").is_file()
    assert (proj / "docs" / "es-tutorial.md").is_file()


def test_setup_launch_json_configs(tmp_path):
    setup.run(tmp_path / "proj")
    cfg = json.loads((tmp_path / "proj" / ".vscode" / "launch.json").read_text())
    names = [c["name"] for c in cfg["configurations"]]
    assert names == [
        "EventRunner: run rules (offline FakeHass)",
        "EventRunner: run rules (HASS test container)",
        "EventRunner: run rules (HASS production)",
    ]
    # Uses the installed module, so it works cross-platform.
    assert all(c["module"] == "eventrunner" for c in cfg["configurations"])


def test_setup_docs_match_repo_docs():
    repo_root = Path(setup.__file__).resolve().parent.parent.parent
    for name in ("es-reference.md", "es-tutorial.md"):
        src = repo_root / "docs" / name
        tpl = repo_root / "src" / "eventrunner" / "_setup" / "docs" / name
        assert src.read_text() == tpl.read_text(), f"{name} is out of sync with _setup/docs"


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
