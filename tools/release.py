"""Prepare a release of rmmd, see "Releases" in ``CONTRIBUTING.md``.

Used by ``.github/workflows/release.yaml``; run from the repository root::

    python tools/release.py <package version> [--schema-version <schema version>]

It checks the versions, sets the schema version and, for a new schema major, freezes
the old major. It prints the package and the schema version as ``key=value`` lines
(the format of ``$GITHUB_OUTPUT``). Everything else is written to stderr.

The package version is not stored in the repository: hatch-vcs derives it from the tag
``v<package version>`` of a release when the package is built.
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
    SchemaVersionError,
    package_name,
    parse_version,
    version_key,
    version_pattern,
)

ROOT = Path(__file__).resolve().parent.parent
"""root of the repository"""

_LATEST = Path("src/rmmd/schema/latest")
_ROOT_MODULE = _LATEST / "root.py"
_STEPS = Path("src/rmmd/versioning")
"""directory of the migration steps"""
_SCHEMA_VERSION_LINE = re.compile(
    r'^(?P<start>\s*schema_version: Annotated\[str, Field\(pattern=r")'
    r'(?P<pattern>[^"]*)(?P<middle>"\)\] = ")(?P<version>[^"]*)(?P<end>")$',
    re.MULTILINE,
)
"""field ``schema_version`` in the root model; its pattern and default are updated"""
_PACKAGE_VERSION = re.compile(r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)$")
_EXAMPLE_VERSION_LINE = re.compile(r"^schema_version:.*$", re.MULTILINE)


class ReleaseError(Exception):
    """Raised if the release cannot be prepared."""


##############################################################################
# Repository
##############################################################################


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def last_release(root: Path) -> str | None:
    """Tag of the last release before ``HEAD``, or ``None`` before the first release."""
    try:
        return _git(root, "describe", "--tags", "--abbrev=0", "--match", "v*", "HEAD")
    except subprocess.CalledProcessError:
        return None


def read_schema_version(root: Path, tag: str | None = None) -> str:
    """Schema version of ``rmmd.schema.latest`` (default of ``schema_version``).

    :param tag: read the version of this tag instead of the working tree
    """
    if tag is None:
        text = (root / _ROOT_MODULE).read_text("utf-8")
    else:
        text = _git(root, "show", f"{tag}:{_ROOT_MODULE.as_posix()}")
    match = _SCHEMA_VERSION_LINE.search(text)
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


def write_example_versions(root: Path, version: str):
    """Set ``schema_version`` in all examples."""
    for path in (root / "examples").glob("*.yaml"):
        text = path.read_text("utf-8")
        # quoted, because YAML would parse 1.10 as float
        text = _EXAMPLE_VERSION_LINE.sub(f"schema_version: '{version}'", text)
        path.write_text(text, "utf-8")


def freeze(root: Path, tag: str):
    """Copy the schema of a release to the frozen package of its major.

    :param tag: tag of the release, e.g., ``v0.3.1``
    :raises ReleaseError: if the frozen package exists
    """
    target = (
        root
        / _LATEST.parent
        / package_name(parse_version(read_schema_version(root, tag))[0])
    )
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


##############################################################################
# Commands
##############################################################################


def _package_key(version: str) -> tuple[int, ...]:
    if not _PACKAGE_VERSION.match(version):
        raise ReleaseError(
            f"Invalid package version {version!r}, expected e.g. '1.2.3'."
        )
    return tuple(int(part) for part in version.split("."))


def prepare(
    root: Path, package_version: str, schema_version: str | None = None
) -> tuple[str, str]:
    """Check the versions, set the schema version and, for a new schema major, freeze
    the old major and set the schema version of the examples.

    :param package_version: version of the release, e.g., ``"0.3.0"``
    :param schema_version: new schema version, default: unchanged
    :return: package and schema version of the release
    :raises ReleaseError: if the release cannot be prepared
    """
    new_package = _package_key(package_version)
    last = last_release(root)
    if last is not None and new_package <= _package_key(last.removeprefix("v")):
        raise ReleaseError(
            f"Package version {package_version} is not newer than the last release "
            f"{last}."
        )

    old_schema = read_schema_version(root)
    new_schema = schema_version or old_schema
    try:
        if version_key(new_schema) < version_key(old_schema):
            raise ReleaseError(
                f"Schema version {new_schema} is older than {old_schema}."
            )
        old_name, new_name = parse_version(old_schema)[0], parse_version(new_schema)[0]
    except SchemaVersionError as err:
        raise ReleaseError(str(err)) from err

    if new_name == old_name:
        # a migration step from the current major means breaking changes on main
        pending = f"v{old_name.replace('.', '_')}_to_v*.py"
        if steps := sorted((root / _STEPS).glob(pending)):
            raise ReleaseError(
                f"{_STEPS / steps[0].name} exists, so the schema contains breaking "
                f"changes. Choose a schema version of a new major instead of {new_schema}."
            )
    else:
        if last is not None:
            step = step_module_name(old_name, new_name).rpartition(".")[2]
            if not (root / _STEPS / f"{step}.py").exists():
                raise ReleaseError(f"Migration step {_STEPS / step}.py is missing.")
            freeze(root, last)
        write_example_versions(root, new_schema)
    write_schema_version(root, new_schema)
    return package_version, new_schema


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("package_version", help="version of the release, e.g., 0.3.0")
    parser.add_argument(
        "--schema-version", help="new schema version (default: unchanged)"
    )
    args = parser.parse_args(argv)

    try:
        package, schema = prepare(
            ROOT, args.package_version, args.schema_version or None
        )
    except ReleaseError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"package_version={package}")
    print(f"schema_version={schema}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
