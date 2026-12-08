"""Tests for the release script ``tools/release.py``."""

import subprocess
from pathlib import Path

import pytest

from rmmd.versioning import versions
from tools import release
from tools.release import (
    ReleaseError,
    bump_package_version,
    next_schema_version,
    prepare,
)

_ROOT_MODULE = '''class Root(RmmdBaseModel, extra="forbid"):
    schema_version: Annotated[str, Field(pattern=r"^0\\.1\\.\\d+b0?$")] = "0.1.0b0"
    """version of the schema used"""
'''


##############################################################################
# Versions
##############################################################################


@pytest.mark.parametrize(
    "types, version, expected",
    [({"package-internal", "schema-equivalent"}, "0.1.0b", "0.1.0b"),
     ({"package-fix"}, "0.1.0b", "0.1.1b"),
     ({"package-fix", "schema-minor"}, "0.1.3b", "0.2.0b"),
     ({"package-feature"}, "1.2.3", "1.3.0"),
     ({"schema-major", "package-fix"}, "0.1.3b", "0.2.0b"),
     ({"package-breaking"}, "1.2.3", "2.0.0")],
)  # fmt: skip
def test_bump_package_version(types, version, expected):
    assert bump_package_version(version, types) == expected


@pytest.mark.parametrize(
    "types, version, override, expected",
    [({"schema-equivalent"}, "0.1.0b0", None, "0.1.0b0"),
     ({"schema-minor"}, "0.1.0b0", None, "0.1.1b"),
     ({"schema-minor", "schema-major"}, "0.1.3b", None, "0.2.0b"),
     ({"schema-major"}, "1.4", None, "2.0"),
     ({"schema-major"}, "0.3.1b", "1.0", "1.0")],
)  # fmt: skip
def test_next_schema_version(types, version, override, expected):
    assert next_schema_version(version, types, override) == expected


def test_next_schema_version_checks_override():
    with pytest.raises(ReleaseError, match="not newer"):
        next_schema_version("1.4", {"schema-minor"}, "1.3")
    with pytest.raises(ReleaseError, match="same major"):
        next_schema_version("1.4", {"schema-major"}, "1.5")


def test_versions_of_repository():
    # the release pipeline has to find the versions in this repository
    assert release.read_schema_version(release.ROOT) == versions.MAJORS[-1].version
    assert release.read_package_version(release.ROOT)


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
def repo(tmp_path, monkeypatch):
    """Toy repository with a released version 0.1.0b (schema 0.1.0b0)."""
    _write(tmp_path, "pyproject.toml", '[project]\nversion = "0.1.0b"\n')
    _write(tmp_path, "src/rmmd/schema/latest/root.py", _ROOT_MODULE)
    _write(tmp_path, "src/rmmd/schema/latest/keys.py", "# keys\n")
    _write(tmp_path, "examples/minimal.yaml", "# comment\nschema_version: 0.1.0b0\n")
    _write(tmp_path, "changes/README.md", "# Changelog fragments\n")
    _git(tmp_path, "init", "--quiet")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "--quiet", "-m", "release")
    _git(tmp_path, "tag", "v0.1.0b")
    _git(tmp_path, "tag", "schema-v0.1.0b0")
    # unreleased changes on main
    _write(tmp_path, "src/rmmd/schema/latest/keys.py", "# new keys\n")

    changelogs = []
    monkeypatch.setattr(
        release, "build_changelog", lambda root, version: changelogs.append(version)
    )
    return tmp_path


def _root_module(root: Path, package: str = "latest") -> str:
    return (root / f"src/rmmd/schema/{package}/root.py").read_text()


def test_prepare_minor(repo):
    _write(repo, "changes/1.schema-minor.md", "Add field.\n")
    assert prepare(repo) == ("0.2.0b", "0.1.1b")
    assert 'pattern=r"^0\\.1\\.\\d+b0?$")] = "0.1.1b"' in _root_module(repo)
    assert 'version = "0.2.0b"' in (repo / "pyproject.toml").read_text()
    assert not (repo / "src/rmmd/schema/_v0_1").exists()


def test_prepare_major_freezes_last_release(repo):
    _write(repo, "changes/1.schema-major.md", "Remove field.\n")
    _write(repo, "changes/2.package-fix.md", "Fix.\n")
    _write(repo, "src/rmmd/versioning/v0_1_to_v0_2.py", "def migrate(c, d): ...\n")
    assert prepare(repo) == ("0.2.0b", "0.2.0b")

    assert 'pattern=r"^0\\.2\\.\\d+b0?$")] = "0.2.0b"' in _root_module(repo)
    # the frozen package is the released one, not the current one
    assert _root_module(repo, "_v0_1") == _ROOT_MODULE
    assert (repo / "src/rmmd/schema/_v0_1/keys.py").read_text() == "# keys\n"
    assert (repo / "examples/minimal.yaml").read_text() == (
        "# comment\nschema_version: '0.2.0b'\n"
    )


def test_prepare_major_requires_migration_step(repo):
    _write(repo, "changes/1.schema-major.md", "Remove field.\n")
    with pytest.raises(ReleaseError, match="v0_1_to_v0_2.py is missing"):
        prepare(repo)


def test_prepare_leaving_beta(repo):
    _write(repo, "changes/1.schema-major.md", "Remove field.\n")
    _write(repo, "src/rmmd/versioning/v0_1_to_v1.py", "def migrate(c, d): ...\n")
    assert prepare(repo, "1.0.0", "1.0") == ("1.0.0", "1.0")
    assert 'pattern=r"^1\\.\\d+$")] = "1.0"' in _root_module(repo)
    assert (repo / "src/rmmd/schema/_v0_1/root.py").exists()


def test_prepare_requires_relevant_fragments(repo):
    with pytest.raises(ReleaseError, match="nothing to release"):
        prepare(repo)
    _write(repo, "changes/1.package-internal.md", "Refactor.\n")
    with pytest.raises(ReleaseError, match="released already"):
        prepare(repo)


def test_prepare_first_release(repo):
    _git(repo, "tag", "--delete", "v0.1.0b", "schema-v0.1.0b0")
    _write(repo, "changes/1.schema-major.md", "Remove field.\n")
    assert prepare(repo) == ("0.1.0b", "0.1.0b0")
    assert _root_module(repo) == _ROOT_MODULE
