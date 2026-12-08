"""Schema majors supported by this package and schema versions of RMMD files.

See "Versioning" in ``CONTRIBUTING.md``. In short: the package contains the latest
minor of each supported schema major. The current major lives in
:mod:`rmmd.schema.latest`, older majors are frozen in private packages
``rmmd.schema._v<major>`` (``rmmd.schema._v0_<major>`` during the beta phase), which
are created by the release pipeline. The supported majors are found by looking for
these packages, so :data:`MAJORS` never has to be edited by hand.
"""

import importlib
import pkgutil
import re
from dataclasses import dataclass
from functools import cached_property
from typing import Any

from pydantic import BaseModel

import rmmd.schema

_BETA = re.compile(r"^0\.(?P<major>[1-9]\d*)\.(?P<minor>\d+)b0?$")
"""beta versions: ``0.<major>.<minor>b`` (``0.<major>.<minor>b0`` is also accepted)"""
_RELEASE = re.compile(r"^(?P<major>[1-9]\d*)\.(?P<minor>\d+)$")
"""release versions: ``<major>.<minor>``"""
_FROZEN_PACKAGE = re.compile(r"^_v(?P<name>0_[1-9]\d*|[1-9]\d*)$")
"""name of a frozen schema package, e.g., ``_v2`` or ``_v0_1``"""


class SchemaVersionError(ValueError):
    """Raised if a schema version is malformed or not supported."""


##############################################################################
# Version strings
##############################################################################


def parse_version(version: str) -> tuple[str, int]:
    """Split a schema version into the name of its major and its minor.

    Example: ``"0.1.2b"`` -> ``("0.1", 2)``, ``"2.3"`` -> ``("2", 3)``

    :raises SchemaVersionError: if ``version`` is malformed
    """
    if match := _BETA.match(version):
        return f"0.{match['major']}", int(match["minor"])
    if match := _RELEASE.match(version):
        return match["major"], int(match["minor"])
    raise SchemaVersionError(
        f"Invalid schema version {version!r}. Expected '<major>.<minor>' "
        "(beta: '0.<major>.<minor>b')."
    )


def major_key(name: str) -> tuple[int, int]:
    """Sort key of the name of a major, e.g., ``"0.2"`` -> ``(0, 2)``, ``"2"`` ->
    ``(2, 0)``

    :raises SchemaVersionError: if ``name`` is malformed
    """
    parse_version(format_version(name, 0))  # check the name
    if name.startswith("0."):
        return 0, int(name[2:])
    return int(name), 0


def version_key(version: str) -> tuple[int, int, int]:
    """Sort key of a schema version, e.g., ``"0.2.1b"`` -> ``(0, 2, 1)``

    :raises SchemaVersionError: if ``version`` is malformed
    """
    name, minor = parse_version(version)
    return *major_key(name), minor


def format_version(name: str, minor: int) -> str:
    """Schema version of a minor of a major, e.g., ``("0.2", 1)`` -> ``"0.2.1b"``,
    ``("2", 1)`` -> ``"2.1"``
    """
    return f"{name}.{minor}b" if name.startswith("0.") else f"{name}.{minor}"


def next_major(name: str) -> str:
    """Name of the major following a major, e.g., ``"0.1"`` -> ``"0.2"``, ``"1"`` ->
    ``"2"``

    Leaving the beta phase (e.g., ``"0.3"`` -> ``"1"``) has to be done explicitly.
    """
    beta, major = major_key(name)
    return f"0.{major + 1}" if beta == 0 else str(beta + 1)


def version_pattern(name: str) -> str:
    """Regular expression for all versions of a major, as used for
    ``schema_version`` in the root model of the major."""
    if name.startswith("0."):
        return rf"^0\.{name[2:]}\.\d+b0?$"
    return rf"^{name}\.\d+$"


def package_name(name: str) -> str:
    """Name of the frozen package of a major, e.g., ``"0.1"`` -> ``"_v0_1"``"""
    return f"_v{name.replace('.', '_')}"


##############################################################################
# Supported majors
##############################################################################


@dataclass(frozen=True)
class Major:
    """A schema major supported by this package."""

    package: str
    """package containing the schema, e.g., ``"rmmd.schema.latest"``"""

    @cached_property
    def root(self) -> type[BaseModel]:
        """root model of the schema (imported on first use)"""
        return importlib.import_module(f"{self.package}.root").Root

    @cached_property
    def version(self) -> str:
        """latest schema version of this major, i.e., the one written by this package
        (the default of ``schema_version`` in the root model)"""
        return self.root.model_fields["schema_version"].default

    @property
    def name(self) -> str:
        """name of the major, e.g., ``"2"``, or ``"0.1"`` during the beta phase"""
        return parse_version(self.version)[0]

    @property
    def minor(self) -> int:
        """latest minor of this major"""
        return parse_version(self.version)[1]


def _find_majors() -> tuple[Major, ...]:
    """Find the schema packages: frozen packages, oldest first, then ``latest``."""
    frozen = []
    for module in pkgutil.iter_modules(rmmd.schema.__path__):
        if module.ispkg and (match := _FROZEN_PACKAGE.match(module.name)):
            name = match["name"].replace("_", ".")
            frozen.append((major_key(name), f"{rmmd.schema.__name__}.{module.name}"))
    packages = [package for _, package in sorted(frozen)]
    packages.append(f"{rmmd.schema.__name__}.latest")
    return tuple(Major(package) for package in packages)


MAJORS: tuple[Major, ...] = _find_majors()
"""all schema majors supported by this package, oldest first"""


def find_major(version: str) -> Major:
    """Find the supported major of a schema version.

    :param version: schema version, e.g., ``"0.1.0b"``
    :raises SchemaVersionError: if the version is malformed or its major is not
        supported
    """
    name, _ = parse_version(version)
    for major in MAJORS:
        if major.name == name:
            return major

    supported = ", ".join(major.name for major in MAJORS)
    raise SchemaVersionError(
        f"Schema major {name} is not supported by this version of rmmd (supported: "
        f"{supported}). If it is newer, upgrading rmmd may help."
    )


def read_version(content: Any) -> str:
    """Read the schema version from the content of an RMMD file.

    :param content: parsed YAML content of the file
    :raises SchemaVersionError: if the version is missing or not a string
    """
    if not isinstance(content, dict) or "schema_version" not in content:
        raise SchemaVersionError("Missing 'schema_version' field.")
    version = content["schema_version"]
    if not isinstance(version, str):
        # YAML parses unquoted versions like 1.10 as float, losing trailing zeros
        raise SchemaVersionError(
            f"'schema_version' must be a string, got {version!r}. Quote the version, "
            "e.g., schema_version: '1.10'."
        )
    return version


def newer_minor_note(version: str, major: Major) -> str | None:
    """Explain a version mismatch if a file uses a newer minor than supported.

    Minors are backward compatible, but this package rejects fields that were added
    in a newer minor (``extra="forbid"``), so upgrading rmmd may fix validation
    errors.

    :return: a note for the user or None, if the minor is supported
    """
    if parse_version(version)[1] <= major.minor:
        return None
    return (
        f"The file uses schema version {version}, but this version of rmmd only "
        f"supports up to {major.version}. Upgrading rmmd may fix validation errors."
    )
