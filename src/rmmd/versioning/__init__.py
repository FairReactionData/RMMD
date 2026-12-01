"""Schema version detection and migration between schema majors.

See :mod:`rmmd.versioning.migration` for how to add a migration step.
"""

from .decisions import Decision, DecisionError
from .migration import DecisionsRequired, MigrationError, MigrationStep, migrate
from .versions import (
    MAJORS,
    MajorVersion,
    SchemaVersion,
    SchemaVersionError,
    find_major,
    read_schema_version,
)

__all__ = [
    "MAJORS",
    "Decision",
    "DecisionError",
    "DecisionsRequired",
    "MajorVersion",
    "MigrationError",
    "MigrationStep",
    "SchemaVersion",
    "SchemaVersionError",
    "find_major",
    "migrate",
    "read_schema_version",
]
