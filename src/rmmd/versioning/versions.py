"""Schema versions supported by this package.

See ``CONTRIBUTING.md`` for the versioning rules. In short: the package contains one
subpackage per schema major (``rmmd.schema.v<major>``, ``rmmd.schema.v0_<major>``
during the beta phase), each containing only the latest minor of that major.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Any, Self

from pydantic import BaseModel

if TYPE_CHECKING:
    from .migration import MigrationStep


##############################################################################
# Version strings
##############################################################################

_BETA_PATTERN = re.compile(r"^0\.(?P<major>[1-9]\d*)\.(?P<minor>\d+)b0?$")
"""beta versions: ``0.<major>.<minor>b`` (``0.<major>.<minor>b0`` is also accepted)"""
_RELEASE_PATTERN = re.compile(r"^(?P<major>[1-9]\d*)\.(?P<minor>\d+)$")
"""release versions: ``<major>.<minor>``"""

_VERSION_FORMAT_HELP = "'<major>.<minor>' (beta: '0.<major>.<minor>b')"


class SchemaVersionError(ValueError):
    """Raised if a schema version is malformed or not supported."""


@dataclass(frozen=True)
class SchemaVersion:
    """Parsed value of the ``schema_version`` field of an RMMD file."""

    major: str
    """name of the schema major, e.g., ``"2"``, or ``"0.1"`` during the beta phase"""
    minor: int

    @classmethod
    def parse(cls, version: str) -> Self:
        """Parse a schema version string.

        :param version: value of the ``schema_version`` field, e.g., ``"1.3"``
        :raises SchemaVersionError: if ``version`` does not follow the version format
        """
        if match := _BETA_PATTERN.match(version):
            major = f"0.{match['major']}"
        elif match := _RELEASE_PATTERN.match(version):
            major = match["major"]
        else:
            raise SchemaVersionError(
                f"Invalid schema version {version!r}. Expected {_VERSION_FORMAT_HELP}."
            )
        return cls(major=major, minor=int(match["minor"]))

    def __str__(self) -> str:
        if self.major.startswith("0."):
            return f"{self.major}.{self.minor}b"
        return f"{self.major}.{self.minor}"


##############################################################################
# Supported majors
##############################################################################


def _root_of(package: str) -> Callable[[], type[BaseModel]]:
    """Create a loader for the root model of a schema version package.

    The package is only imported when the loader is called to avoid building the
    models of all supported majors when only one is needed.

    :param package: fully qualified name of the schema version package
    """

    def load() -> type[BaseModel]:
        return importlib.import_module(f"{package}.root").Root

    return load


def _step_of(path: str) -> Callable[[], MigrationStep[Any, Any]]:
    """Create a loader for a migration step.

    The step is only imported when the loader is called, because it imports the
    schema packages of both majors.

    :param path: ``<module>:<class name>`` of the step, e.g.,
        ``rmmd.versioning.steps.v1_to_v2:MigrateV1ToV2``
    """
    module, _, name = path.partition(":")

    def load() -> MigrationStep[Any, Any]:
        return getattr(importlib.import_module(module), name)()

    return load


@dataclass(frozen=True)
class MajorVersion:
    """A schema major supported by this package."""

    name: str
    """name of the schema major, e.g., ``"2"``, or ``"0.1"`` during the beta phase"""
    minor: int
    """latest minor of this major, i.e., the one written by this package"""
    load_root: Callable[[], type[BaseModel]]
    """returns the root model of the latest minor of this major"""
    load_migration_to_next: Callable[[], MigrationStep[Any, Any]] | None = None
    """returns the migration step to the next major, if there is a next major"""

    @cached_property
    def root(self) -> type[BaseModel]:
        """root model of the latest minor of this major"""
        return self.load_root()

    @property
    def version(self) -> SchemaVersion:
        """latest schema version of this major"""
        return SchemaVersion(self.name, self.minor)


MAJORS: tuple[MajorVersion, ...] = (
    # oldest first; each entry (except the last) must define the migration to the next
    MajorVersion("0.1", 0, _root_of("rmmd.schema.v0_1")),
)
"""all schema majors supported by this package"""


def find_major(name: str, majors: Sequence[MajorVersion] | None = None) -> MajorVersion:
    """Look up a supported schema major by name.

    :param name: name of the schema major, e.g., ``"2"`` or ``"0.1"``
    :param majors: supported majors, oldest first (default: all supported majors)
    :raises SchemaVersionError: if the major is not supported
    """
    if majors is None:
        majors = MAJORS

    for major in majors:
        if major.name == name:
            return major

    supported = ", ".join(major.name for major in majors)
    raise SchemaVersionError(
        f"Schema major {name} is not supported by this version of rmmd "
        f"(supported: {supported}). If it is newer, upgrading rmmd may help."
    )


def read_schema_version(content: Any) -> SchemaVersion:
    """Read the schema version from the raw content of an RMMD file.

    :param content: parsed YAML content of the file
    :raises SchemaVersionError: if the version is missing or malformed
    """
    if not isinstance(content, dict):
        raise SchemaVersionError(
            "An RMMD file must contain a mapping at the top level."
        )
    if "schema_version" not in content:
        raise SchemaVersionError(
            f"Missing 'schema_version' field. Expected {_VERSION_FORMAT_HELP}."
        )
    version = content["schema_version"]
    if not isinstance(version, str):
        # YAML parses unquoted versions like 1.10 as float, losing trailing zeros
        raise SchemaVersionError(
            f"'schema_version' must be a string, got {version!r}. Quote the version "
            "in YAML files, e.g., schema_version: '1.10'."
        )
    return SchemaVersion.parse(version)


def newer_minor_note(version: SchemaVersion, major: MajorVersion) -> str | None:
    """Explain a version mismatch if a file uses a newer minor than supported.

    Minor versions are backward compatible, but this package rejects fields that were
    added in a newer minor (``extra="forbid"``), so upgrading rmmd may fix validation
    errors.

    :param version: schema version of the file
    :param major: supported major matching ``version``
    :return: a note for the user or None, if the minor is supported
    """
    if version.minor <= major.version.minor:
        return None
    return (
        f"The file uses schema version {version}, but this version of rmmd only "
        f"supports up to {major.version}. Upgrading rmmd may fix validation errors."
    )
