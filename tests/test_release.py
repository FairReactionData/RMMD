"""Tests for the release script ``tools/release.py``."""

import datetime
import subprocess
from pathlib import Path

import pytest

from rmmd.versioning import versions
from tools import release
from tools.release import ReleaseError, prepare

_ROOT_MODULE = '''class Root(RmmdBaseModel, extra="forbid"):
    schema_version: Annotated[str, Field(pattern=r"^0\\.1\\.\\d+b0?$")] = "0.1.0b"
    """version of the schema used"""
'''


def test_schema_version_of_repository():
    # the release pipeline has to find the schema version in this repository
    assert release.read_schema_version(release.ROOT) == versions.MAJORS[-1].version


##############################################################################
# Preparing a release in a toy repository
##############################################################################


def _git(root: Path, *args: str):
    subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


def _write(root: Path, path: str, content: str):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(content, encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    """Toy repository with a released version 0.1.0 (schema 0.1.0b)."""
    _write(tmp_path, "src/rmmd/schema/latest/root.py", _ROOT_MODULE)
    _write(tmp_path, "src/rmmd/schema/latest/keys.py", "# keys\n")
    _write(tmp_path, "examples/minimal.yaml", "# comment\nschema_version: '0.1.0b'\n")
    _git(tmp_path, "init", "--quiet")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "--quiet", "-m", "release")
    _git(tmp_path, "tag", "v0.1.0")
    # unreleased changes on main
    _write(tmp_path, "src/rmmd/schema/latest/keys.py", "# new keys\n")
    return tmp_path


def _root_module(root: Path, package: str = "latest") -> str:
    return (root / f"src/rmmd/schema/{package}/root.py").read_text()


def test_prepare_package_only(repo, monkeypatch, capfd):
    monkeypatch.setattr(release, "ROOT", repo)
    _write(repo, "notes.md", "## What's Changed\n* Fix the thing by @someone\n")
    assert release.main(["0.1.1", "--notes", str(repo / "notes.md")]) == 0
    # stdout is written to $GITHUB_OUTPUT by the release workflow
    assert capfd.readouterr().out == "package_version=0.1.1\nschema_version=0.1.0b\n"
    assert _root_module(repo) == _ROOT_MODULE
    today = datetime.date.today().isoformat()
    assert (repo / "CHANGELOG.md").read_text() == (
        f"# Changelog\n\n## 0.1.1 (schema 0.1.0b) - {today}\n\n"
        "### What's Changed\n* Fix the thing by @someone\n"
    )


def test_changelog_entry_above_previous_release(tmp_path):
    _write(
        tmp_path,
        "CHANGELOG.md",
        "# Changelog\n\nIntro.\n\n## 0.1.0 (schema 0.1.0b)\n\nOld.\n",
    )
    release.add_changelog_entry(tmp_path, "0.2.0", "0.2.0b", "New.")
    text = (tmp_path / "CHANGELOG.md").read_text()
    assert text.startswith("# Changelog\n\nIntro.\n\n## 0.2.0 (schema 0.2.0b) - ")
    assert text.endswith("\n\nNew.\n\n## 0.1.0 (schema 0.1.0b)\n\nOld.\n")


def test_prepare_minor(repo):
    assert prepare(repo, "0.2.0", "0.1.1b") == ("0.2.0", "0.1.1b")
    assert 'pattern=r"^0\\.1\\.\\d+b0?$")] = "0.1.1b"' in _root_module(repo)
    assert not (repo / "src/rmmd/schema/_v0_1").exists()


def test_prepare_major_freezes_last_release(repo):
    _write(repo, "src/rmmd/versioning/v0_1_to_v0_2.py", "def migrate(c, d): ...\n")
    assert prepare(repo, "0.2.0", "0.2.0b") == ("0.2.0", "0.2.0b")

    assert 'pattern=r"^0\\.2\\.\\d+b0?$")] = "0.2.0b"' in _root_module(repo)
    # the frozen package is the released one, not the current one
    assert _root_module(repo, "_v0_1") == _ROOT_MODULE
    assert (repo / "src/rmmd/schema/_v0_1/keys.py").read_text() == "# keys\n"
    assert (repo / "examples/minimal.yaml").read_text() == (
        "# comment\nschema_version: '0.2.0b'\n"
    )


def test_prepare_requires_major_after_breaking_changes(repo):
    _write(repo, "src/rmmd/versioning/v0_1_to_v0_2.py", "def migrate(c, d): ...\n")
    with pytest.raises(ReleaseError, match="v0_1_to_v0_2.py exists"):
        prepare(repo, "0.2.0", "0.1.1b")


def test_prepare_major_requires_migration_step(repo):
    with pytest.raises(ReleaseError, match="v0_1_to_v0_2.py is missing"):
        prepare(repo, "0.2.0", "0.2.0b")


def test_prepare_leaving_beta(repo):
    _write(repo, "src/rmmd/versioning/v0_1_to_v1.py", "def migrate(c, d): ...\n")
    assert prepare(repo, "1.0.0", "1.0") == ("1.0.0", "1.0")
    assert 'pattern=r"^1\\.\\d+$")] = "1.0"' in _root_module(repo)
    assert (repo / "src/rmmd/schema/_v0_1/root.py").exists()


@pytest.mark.parametrize(
    "package, schema, error",
    [("v0.2.0", None, "Invalid package version"),
     ("0.1.0", None, "not newer than the last release v0.1.0"),
     ("0.0.9", None, "not newer"),
     ("0.2.0", "0.0.9b", "Invalid schema version"),
     ("0.2.0", "0.1.1b0", "Write the schema version as 0.1.1b"),
     ("0.2.0", "0.2.3b", "A new major starts at minor 0"),
     ("0.2.0", "2", "Invalid schema version")],
)  # fmt: skip
def test_prepare_checks_versions(repo, package, schema, error):
    with pytest.raises(ReleaseError, match=error):
        prepare(repo, package, schema)
    assert _root_module(repo) == _ROOT_MODULE


def test_last_release_is_highest_version_tag(repo):
    _git(repo, "tag", "v0.0.9")
    _git(repo, "tag", "very-old")
    assert release.last_release(repo) == "v0.1.0"
    _git(repo, "tag", "--delete", "v0.1.0", "v0.0.9")
    assert release.last_release(repo) is None


def test_prepare_rejects_older_schema_version(repo):
    release.write_schema_version(repo, "0.1.3b")
    with pytest.raises(ReleaseError, match="0.1.2b is older than 0.1.3b"):
        prepare(repo, "0.2.0", "0.1.2b")


def test_prepare_first_release(repo):
    _git(repo, "tag", "--delete", "v0.1.0")
    # a new major in the first release does not need a migration step
    assert prepare(repo, "0.1.0", "0.2.0b") == ("0.1.0", "0.2.0b")
    assert not (repo / "src/rmmd/schema/_v0_1").exists()
    assert "schema_version: '0.2.0b'" in (repo / "examples/minimal.yaml").read_text()
