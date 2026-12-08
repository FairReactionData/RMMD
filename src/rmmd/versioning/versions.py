"""Schema majors supported by this package and schema versions of RMMD files.

See "Branching & Versioning" in ``CONTRIBUTING.md``. In short: the package contains
the latest minor of each supported schema major. The current major lives in
:mod:`rmmd.schema.latest`, older majors are frozen in ``rmmd.schema.v<major>``
(``rmmd.schema.v0_<major>`` during the beta phase).
"""

import importlib
import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

_BETA = re.compile(r"^0\.(?P<major>[1-9]\d*)\.(?P<minor>\d+)b0?$")
"""beta versions: ``0.<major>.<minor>b`` (``0.<major>.<minor>b0`` is also accepted)"""
_RELEASE = re.compile(r"^(?P<major>[1-9]\d*)\.(?P<minor>\d+)$")
"""release versions: ``<major>.<minor>``"""


class SchemaVersionError(ValueError):
    """Raised if a schema version is malformed or not supported."""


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


@dataclass(frozen=True)
class Major:
    """A schema major supported by this package."""

    version: str
    """latest schema version of this major, i.e., the one written by this package"""
    package: str
    """package containing the schema of :attr:`version`"""

    @property
    def name(self) -> str:
        """name of the major, e.g., ``"2"``, or ``"0.1"`` during the beta phase"""
        return parse_version(self.version)[0]

    @property
    def minor(self) -> int:
        """latest minor of this major"""
        return parse_version(self.version)[1]

    @property
    def root(self) -> type[BaseModel]:
        """root model of the schema (imported on first use)"""
        return importlib.import_module(f"{self.package}.root").Root


MAJORS: tuple[Major, ...] = (
    # oldest first. On the release of a new major, its predecessor is frozen, e.g.:
    #   Major("0.1.3b", "rmmd.schema.v0_1"),
    #   Major("0.2.0b", "rmmd.schema.latest"),
    Major("0.1.0b", "rmmd.schema.latest"),
)
"""all schema majors supported by this package"""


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
