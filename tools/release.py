"""Prepare a release of rmmd, see "Releases" in ``CONTRIBUTING.md``.

Used by ``.github/workflows/release.yaml``; run from the repository root::

    python tools/release.py prepare [--package-version X] [--schema-version Y]
    python tools/release.py versions

Both commands print the package and the schema version as ``key=value`` lines (the
format of ``$GITHUB_OUTPUT``). Everything else is written to stderr.
"""

import argparse
import io
import re
import subprocess
import sys
import tarfile
from pathlib import Path

from rmmd.versioning.migration import step_module_name
from rmmd.versioning.versions import (
    format_version,
    next_major,
    package_name,
    parse_version,
    version_key,
    version_pattern,
)

ROOT = Path(__file__).resolve().parent.parent
"""root of the repository"""

_LATEST = Path("src/rmmd/schema/latest")
_ROOT_MODULE = _LATEST / "root.py"
_FRAGMENT_TYPES = {
    "schema-major",
    "schema-minor",
    "schema-equivalent",
    "package-breaking",
    "package-feature",
    "package-fix",
    "package-internal",
}
_SCHEMA_VERSION_LINE = re.compile(
    r'^(?P<start>\s*schema_version: Annotated\[str, Field\(pattern=r")'
    r'(?P<pattern>[^"]*)(?P<middle>"\)\] = ")(?P<version>[^"]*)(?P<end>")$',
    re.MULTILINE,
)
"""field ``schema_version`` in the root model; its pattern and default are updated"""
_PACKAGE_VERSION_LINE = re.compile(r'^version = "(?P<version>[^"]*)"$', re.MULTILINE)
_PACKAGE_VERSION = re.compile(
    r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)(?P<pre>[a-z]+\d*)?$"
)
_EXAMPLE_VERSION_LINE = re.compile(r"^schema_version:.*$", re.MULTILINE)


class ReleaseError(Exception):
    """Raised if the release cannot be prepared."""


##############################################################################
# Versions
##############################################################################


def bump_package_version(version: str, types: set[str]) -> str:
    """Bump the package version according to the types of the fragments.

    :param version: current package version, e.g., ``"0.1.0b"``
    :param types: types of the changelog fragments
    :return: new package version; the pre-release suffix (e.g. ``b``) is kept
    """
    match = _PACKAGE_VERSION.match(version)
    if not match:
        raise ReleaseError(f"Cannot bump package version {version!r}.")
    major, minor, patch = (int(match[part]) for part in ("major", "minor", "patch"))

    if types & {"package-breaking", "schema-major"}:
        if major == 0:  # breaking changes only bump the minor before 1.0
            minor, patch = minor + 1, 0
        else:
            major, minor, patch = major + 1, 0, 0
    elif types & {"package-feature", "schema-minor"}:
        minor, patch = minor + 1, 0
    elif "package-fix" in types:
        patch += 1
    return f"{major}.{minor}.{patch}{match['pre'] or ''}"


def next_schema_version(
    version: str, types: set[str], override: str | None = None
) -> str:
    """Schema version of the release.

    :param version: current schema version
    :param types: types of the changelog fragments
    :param override: schema version chosen by the maintainer, e.g., to leave the beta
    """
    name, minor = parse_version(version)
    if override is not None:
        new_name, _ = parse_version(override)
        if version_key(override) <= version_key(version):
            raise ReleaseError(
                f"Schema version {override} is not newer than {version}."
            )
        if "schema-major" in types and new_name == name:
            raise ReleaseError(
                f"changes/ contains schema-major fragments, but {override} has the "
                f"same major as {version}."
            )
        return override
    if "schema-major" in types:
        return format_version(next_major(name), 0)
    if "schema-minor" in types:
        return format_version(name, minor + 1)
    return version


##############################################################################
# Repository
##############################################################################


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def tag_exists(root: Path, tag: str) -> bool:
    """Check whether a tag exists in the repository at ``root``."""
    return bool(_git(root, "tag", "--list", tag))


def is_first_release(root: Path) -> bool:
    """Check whether no release has been tagged yet."""
    return not _git(root, "tag", "--list", "v*")


def fragment_types(root: Path) -> set[str]:
    """Types of the changelog fragments in ``changes/``.

    :raises ReleaseError: if a fragment has an unknown type
    """
    types = set()
    for path in (root / "changes").glob("*.md"):
        if path.name == "README.md":
            continue
        type_ = path.name.removesuffix(".md").rpartition(".")[2]
        if type_ not in _FRAGMENT_TYPES:
            raise ReleaseError(f"Unknown type of changelog fragment {path.name}.")
        types.add(type_)
    return types


def read_schema_version(root: Path) -> str:
    """Schema version of ``rmmd.schema.latest`` (default of ``schema_version``)."""
    match = _SCHEMA_VERSION_LINE.search((root / _ROOT_MODULE).read_text("utf-8"))
    if not match:
        raise ReleaseError(f"Field schema_version not found in {_ROOT_MODULE}.")
    return match["version"]


def write_schema_version(root: Path, version: str):
    """Set pattern and default of ``schema_version`` in ``rmmd.schema.latest``."""
    path = root / _ROOT_MODULE
    pattern = version_pattern(parse_version(version)[0])
    text = _SCHEMA_VERSION_LINE.sub(
        lambda m: f"{m['start']}{pattern}{m['middle']}{version}{m['end']}",
        path.read_text("utf-8"),
    )
    path.write_text(text, "utf-8")


def read_package_version(root: Path) -> str:
    """Package version in ``pyproject.toml``."""
    match = _PACKAGE_VERSION_LINE.search((root / "pyproject.toml").read_text("utf-8"))
    if not match:
        raise ReleaseError("Package version not found in pyproject.toml.")
    return match["version"]


def write_package_version(root: Path, version: str):
    """Set the package version in ``pyproject.toml``."""
    path = root / "pyproject.toml"
    text = _PACKAGE_VERSION_LINE.sub(f'version = "{version}"', path.read_text("utf-8"))
    path.write_text(text, "utf-8")


def write_example_versions(root: Path, version: str):
    """Set ``schema_version`` in all examples."""
    for path in (root / "examples").glob("*.yaml"):
        text = path.read_text("utf-8")
        # quoted, because YAML would parse 1.10 as float
        text = _EXAMPLE_VERSION_LINE.sub(f"schema_version: '{version}'", text)
        path.write_text(text, "utf-8")


def freeze(root: Path, version: str):
    """Copy the schema of a released version to the frozen package of its major.

    :param version: schema version, whose tag ``schema-v<version>`` is copied
    :raises ReleaseError: if the tag is missing or the frozen package exists
    """
    tag = f"schema-v{version}"
    if not tag_exists(root, tag):
        raise ReleaseError(f"Tag {tag} of the last schema release is missing.")
    target = root / _LATEST.parent / package_name(parse_version(version)[0])
    if target.exists():
        raise ReleaseError(f"{target.relative_to(root)} exists already.")

    archive = subprocess.run(
        ["git", "archive", "--format=tar", f"{tag}:{_LATEST.as_posix()}"],
        cwd=root,
        check=True,
        capture_output=True,
    ).stdout
    target.mkdir()
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(target, filter="data")


def build_changelog(root: Path, version: str):
    """Write the fragments to ``CHANGELOG.md`` and delete them."""
    subprocess.run(
        ["towncrier", "build", "--yes", "--version", version],
        cwd=root,
        check=True,
        stdout=sys.stderr,
    )


##############################################################################
# Commands
##############################################################################


def prepare(
    root: Path, package_version: str | None = None, schema_version: str | None = None
) -> tuple[str, str]:
    """Bump the versions, freeze the old schema major for a new major and build the
    changelog.

    :param package_version: package version chosen by the maintainer
    :param schema_version: schema version chosen by the maintainer
    :return: new package and schema version
    :raises ReleaseError: if the release cannot be prepared
    """
    types = fragment_types(root)
    if not types:
        raise ReleaseError("No changelog fragments in changes/, nothing to release.")
    old_package, old_schema = read_package_version(root), read_schema_version(root)

    if is_first_release(root):
        new_package = package_version or old_package
        new_schema = schema_version or old_schema
    else:
        new_package = package_version or bump_package_version(old_package, types)
        new_schema = next_schema_version(old_schema, types, schema_version)
    if tag_exists(root, f"v{new_package}"):
        raise ReleaseError(
            f"Package version {new_package} has been released already. If changes/ only "
            "contains fragments without visible effect, no release is needed."
        )

    old_name, new_name = parse_version(old_schema)[0], parse_version(new_schema)[0]
    if new_name != old_name and not is_first_release(root):
        step = step_module_name(old_name, new_name).rpartition(".")[2]
        if not (root / "src/rmmd/versioning" / f"{step}.py").exists():
            raise ReleaseError(
                f"Migration step src/rmmd/versioning/{step}.py is missing."
            )
        freeze(root, old_schema)
        write_example_versions(root, new_schema)

    write_schema_version(root, new_schema)
    write_package_version(root, new_package)
    build_changelog(root, new_package)
    return new_package, new_schema


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_parser = commands.add_parser(
        "prepare", help="bump versions, freeze the old major and build the changelog"
    )
    prepare_parser.add_argument(
        "--package-version", help="override the package version"
    )
    prepare_parser.add_argument("--schema-version", help="override the schema version")
    commands.add_parser("versions", help="print the current versions")
    args = parser.parse_args(argv)

    try:
        if args.command == "prepare":
            package, schema = prepare(
                ROOT, args.package_version or None, args.schema_version or None
            )
        else:
            package, schema = read_package_version(ROOT), read_schema_version(ROOT)
    except ReleaseError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"package_version={package}")
    print(f"schema_version={schema}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
