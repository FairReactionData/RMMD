"""Tests for the command-line interface (``rmmd validate``, ``rmmd migrate``)."""

import re
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

import rmmd as rmmd_package
from rmmd.cli import rmmd
from rmmd.versioning import versions
from rmmd.versioning.migration import read_decisions
from rmmd.versioning.versions import Major, format_version

_EXAMPLES_DIR = Path(__file__).parent.parent / "examples"


def _write(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    return path


def _runner() -> CliRunner:
    try:  # click < 8.2 mixes stderr into stdout by default
        return CliRunner(mix_stderr=False)
    except TypeError:
        return CliRunner()


def test_cli_validate_example():
    result = _runner().invoke(rmmd, ["validate", str(_EXAMPLES_DIR / "minimal.yaml")])
    assert result.exit_code == 0, result.output
    assert "Validation succeeded" in result.output


def test_cli_validate_invalid_file(tmp_path):
    minimal = (_EXAMPLES_DIR / "minimal.yaml").read_text()
    file = _write(tmp_path / "f.yaml", minimal + "\nunknown_field: 1\n")
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 1
    assert "is not valid for schema version" in result.stderr
    assert "unknown_field" in result.stderr
    assert "Upgrading rmmd" not in result.stderr  # only for newer minors


def test_cli_validate_unreadable_file(tmp_path):
    file = _write(tmp_path / "f.yaml", "schema_version: [unclosed\n")
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 1
    assert f"Could not read {file}" in result.stderr


def test_cli_validate_missing_version(tmp_path):
    file = _write(tmp_path / "f.yaml", "species: {}\n")
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 1
    assert "Missing 'schema_version'" in result.stderr


def test_cli_validate_unsupported_major(tmp_path):
    file = _write(tmp_path / "f.yaml", "schema_version: 0.9.0b\n")
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 1
    assert "Schema major 0.9 is not supported" in result.stderr


def test_cli_validate_newer_minor(tmp_path):
    latest = versions.MAJORS[-1]
    newer = format_version(latest.name, latest.minor + 1)
    minimal = re.sub(
        "^schema_version:.*$",
        f"schema_version: '{newer}'",
        (_EXAMPLES_DIR / "minimal.yaml").read_text(),
        flags=re.MULTILINE,
    )
    file = _write(tmp_path / "f.yaml", minimal)
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 0, result.output
    assert "Upgrading rmmd may fix" in result.stderr

    file = _write(tmp_path / "g.yaml", minimal + "\nnew: 1\n")
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 1
    assert "Upgrading rmmd may fix" in result.stderr


def test_cli_validate_outdated_major(tmp_path, toy_majors):
    file = _write(tmp_path / "f.yaml", "schema_version: 0.98.0b\nspecies: [A]\n")
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 0, result.output
    # the version of the file, not the latest minor of its major (0.98.1b)
    assert "Validation succeeded (schema version 0.98.0b)" in result.stdout
    assert "schema major 0.98 is outdated" in result.stderr


def test_cli_migrate_with_decisions(tmp_path, toy_majors):
    file = _write(tmp_path / "f.yaml", "schema_version: '0.97.0b'\nspecies: [A, B]\n")
    output = tmp_path / "out.yaml"
    decisions = tmp_path / "f.decisions.yaml"
    args = ["migrate", str(file), "-o", str(output)]

    # first step: the decisions file is created next to the input
    result = _runner().invoke(rmmd, args)
    assert result.exit_code == 3, result.output
    assert f"--decisions {decisions}" in result.stderr
    assert not output.exists()
    text = decisions.read_text()
    assert "# Keep A?" in text and "allowed: yes, no" in text

    # second step: answers of the first step are kept
    decisions.write_text(text.replace('"TODO"', "yes", 1).replace('"TODO"', "no", 1))
    result = _runner().invoke(rmmd, args)
    assert result.exit_code == 3, result.output
    assert read_decisions(decisions) == {"keep-A": "yes", "keep-B": "no"}
    assert '"has-isomers-A"' in decisions.read_text()

    # follow-up question
    decisions.write_text(decisions.read_text().replace('"TODO"', "yes"))
    result = _runner().invoke(rmmd, args)
    assert result.exit_code == 3, result.output
    assert '"isomers-A"' in decisions.read_text()

    decisions.write_text(decisions.read_text().replace('"TODO"', "2"))
    result = _runner().invoke(rmmd, args)
    assert result.exit_code == 0, result.output
    assert yaml.safe_load(output.read_text()) == {
        "schema_version": "99.0",
        "species": {"A": 2},
    }


def test_cli_migrate_invalid_answer(tmp_path, toy_majors):
    file = _write(tmp_path / "f.yaml", "schema_version: '0.98.0b'\nspecies: [A]\n")
    decisions = _write(
        tmp_path / "d.yaml",
        "decisions:\n  has-isomers-A:\n    decision: yes\n  isomers-A:\n    decision: 5\n",
    )
    result = _runner().invoke(
        rmmd, ["migrate", str(file), "--decisions", str(decisions)]
    )
    assert result.exit_code == 1
    assert "Invalid answer '5' to 'isomers-A'" in result.stderr


def test_cli_migrate_latest_bumps_minor(tmp_path, toy_majors, monkeypatch):
    monkeypatch.setattr(versions, "MAJORS", (*toy_majors[:2], Major("toy_c3")))
    file = _write(tmp_path / "f.yaml", "schema_version: '99.0'\nspecies: {A: 2}\n")
    result = _runner().invoke(rmmd, ["migrate", str(file)])
    assert result.exit_code == 0, result.output
    assert yaml.safe_load(result.stdout) == {
        "schema_version": "99.3",
        "species": {"A": 2},
    }


def test_cli_migrate_latest_version_keeps_file(tmp_path, toy_majors):
    text = "# comment\nschema_version: '99.0'\nspecies: {}\n"
    file = _write(tmp_path / "f.yaml", text)
    output = tmp_path / "out.yaml"
    result = _runner().invoke(rmmd, ["migrate", str(file), "-o", str(output)])
    assert result.exit_code == 0, result.output
    assert "uses the latest schema version 99.0" in result.stderr
    assert output.read_text() == text

    result = _runner().invoke(rmmd, ["migrate", str(file)])
    assert result.stdout == text
    result = _runner().invoke(rmmd, ["migrate", str(file), "-o", str(file)])
    assert result.exit_code == 0, result.output
    assert file.read_text() == text


def test_cli_migrate_rejects_newer_minor(tmp_path, toy_majors):
    file = _write(tmp_path / "f.yaml", "schema_version: '99.1'\nspecies: {}\n")
    result = _runner().invoke(rmmd, ["migrate", str(file)])
    assert result.exit_code == 1
    assert "Cannot migrate" in result.stderr


@pytest.mark.parametrize(
    "version, warns", [("0.2.0", False), ("0.2.1.dev3+g1a2b", True)]
)
def test_cli_warns_about_development_version(version, warns, monkeypatch):
    monkeypatch.setattr(rmmd_package, "__version__", version)
    result = _runner().invoke(rmmd, ["validate", str(_EXAMPLES_DIR / "minimal.yaml")])
    assert result.exit_code == 0, result.output
    assert ("is a development version" in result.stderr) == warns
