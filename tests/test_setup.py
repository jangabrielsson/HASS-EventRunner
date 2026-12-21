"""``eventrunner-cli setup`` scaffolding + bundled VS Code extension."""

import json

from eventrunner import setup


def test_setup_scaffolds_project(tmp_path, monkeypatch):
    # Redirect HOME so the VS Code extension install doesn't touch the real user.
    monkeypatch.setenv("HOME", str(tmp_path))
    proj = tmp_path / "proj"

    assert setup.run(proj) == 0

    assert (proj / "AGENTS.md").is_file()
    assert (proj / "eventrunner.toml").is_file()
    assert (proj / "rules.es").is_file()
    assert (proj / ".vscode" / "settings.json").is_file()
    assert (proj / ".vscode" / "tasks.json").is_file()
    assert (proj / ".vscode" / "extensions.json").is_file()

    ext = tmp_path / ".vscode" / "extensions" / "eventrunner.eventscript-0.0.0"
    assert (ext / "syntaxes" / "eventscript.tmLanguage.json").is_file()
    assert (ext / "language-configuration.json").is_file()


def test_setup_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    proj = tmp_path / "proj"

    setup.run(proj)
    (proj / "rules.es").write_text("log('mine')\n")
    setup.run(proj)

    # Existing files are not overwritten.
    assert (proj / "rules.es").read_text() == "log('mine')\n"


def test_grammar_is_valid(tmp_path):
    grammar = setup._TEMPLATES / "vscode_ext" / "syntaxes" / "eventscript.tmLanguage.json"
    data = json.loads(grammar.read_text(encoding="utf-8"))
    assert data["scopeName"] == "source.eventscript"
    assert "es" in data["fileTypes"]
    assert "repository" in data
