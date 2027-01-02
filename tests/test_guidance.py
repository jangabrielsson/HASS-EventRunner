"""Tests for versioned, non-destructive guidance refresh (ADR 0008)."""

import hashlib
import json

from eventrunner import cli, guidance, setup


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def test_manifest_matches_guidance_files():
    m = guidance.manifest()
    assert set(m["files"]) == set(guidance.GUIDANCE_FILES)
    assert m["version"]


def test_setup_writes_record_and_status_is_clean(tmp_path, capsys):
    assert setup.run(tmp_path) == 0
    capsys.readouterr()
    assert (tmp_path / guidance.RECORD_NAME).is_file()

    assert cli.main(["guidance", "status", str(tmp_path)]) == 0
    out, _ = capsys.readouterr()
    for rel in guidance.GUIDANCE_FILES:
        assert "up-to-date" in out
        assert rel in out


def test_status_json(tmp_path, capsys):
    setup.run(tmp_path)
    capsys.readouterr()
    assert cli.main(["guidance", "status", str(tmp_path), "--json"]) == 0
    out, _ = capsys.readouterr()
    payload = json.loads(out)
    assert payload["schema"] == "eventrunner.guidance.v1"
    assert payload["managed"] is True
    assert all(f["state"] == "up-to-date" for f in payload["files"])


def test_update_fills_missing(tmp_path):
    # A directory with no files and no record: everything is missing.
    assert set(guidance.classify(tmp_path).values()) == {"missing"}
    actions = guidance.update(tmp_path)
    assert all(action == "copied" for _, action in actions)
    assert set(guidance.classify(tmp_path).values()) == {"up-to-date"}


def test_user_edit_is_skipped(tmp_path):
    setup.run(tmp_path)
    # Simulate a user edit on a guidance file.
    agent = tmp_path / "AGENTS.md"
    agent.write_text(agent.read_text() + "\n# my local notes\n", encoding="utf-8")

    assert guidance.classify(tmp_path)["AGENTS.md"] == "modified"
    actions = dict(guidance.update(tmp_path))
    assert actions["AGENTS.md"] == "skipped (modified)"
    assert agent.read_text(encoding="utf-8").endswith("# my local notes\n")


def test_stale_file_is_updated(tmp_path):
    setup.run(tmp_path)
    # Rewrite one file and its recorded hash to an "old" version, so the shipped
    # template is now newer: pristine-but-stale.
    rel = "docs/seed.md"
    old = "old seed docs\n"
    (tmp_path / rel).write_text(old, encoding="utf-8")
    record = guidance.load_record(tmp_path)
    record["files"][rel] = _sha256(old)
    guidance.write_record(tmp_path, record["files"])

    assert guidance.classify(tmp_path)[rel] == "stale"
    actions = dict(guidance.update(tmp_path))
    assert actions[rel] == "updated"
    assert guidance.classify(tmp_path)[rel] == "up-to-date"
    assert (tmp_path / rel).read_text(encoding="utf-8") != old


def test_init_adopts_current_files(tmp_path):
    # No record (pre-ADR project): classify reports unmanaged.
    (tmp_path / "AGENTS.md").write_text("user-owned baseline\n", encoding="utf-8")
    assert guidance.classify(tmp_path)["AGENTS.md"] == "unmanaged"

    pristine, owned = guidance.init(tmp_path)
    assert pristine == []
    assert owned == ["AGENTS.md"]
    # A customized file is adopted as owned, never auto-updated.
    assert guidance.classify(tmp_path)["AGENTS.md"] == "owned"
    assert dict(guidance.update(tmp_path))["AGENTS.md"] == "skipped (owned)"
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == "user-owned baseline\n"


def test_check_exit_codes(tmp_path, capsys):
    assert cli.main(["guidance", "check", str(tmp_path)]) == 1  # missing
    capsys.readouterr()
    setup.run(tmp_path)
    capsys.readouterr()
    assert cli.main(["guidance", "check", str(tmp_path)]) == 0
