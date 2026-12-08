"""Schema version detection and migration between schema majors.

See :mod:`rmmd.versioning.migration` for how to add a migration step.
"""

from .migration import (
    DecisionError,
    Decisions,
    DecisionsRequired,
    MigrationError,
    Question,
    migrate,
)
from .versions import MAJORS, Major, SchemaVersionError, find_major

__all__ = [
    "MAJORS",
    "DecisionError",
    "Decisions",
    "DecisionsRequired",
    "Major",
    "MigrationError",
    "Question",
    "SchemaVersionError",
    "find_major",
    "migrate",
]
