"""Migration of RMMD data between schema majors.

Data is migrated one major at a time (e.g., 1 -> 2 -> 3): each step reads the latest
minor of one major as Pydantic object and returns the latest minor of the next
major. Within a major, no migration is needed because minors are backward
compatible.

Adding a migration step
=======================

1. Implement a :class:`MigrationStep` subclass in a new module
   ``rmmd/versioning/steps/v<old>_to_v<new>.py`` (e.g., ``v1_to_v2.py``).
2. Describe in the class docstring *what* changes between the two majors and *how*
   the step migrates it, so that users can understand what happens to their data.
3. Register the step on the old major in :data:`rmmd.versioning.versions.MAJORS`::

       MajorVersion(
           "1", 4, _root_of("rmmd.schema.v1"),
           _step_of("rmmd.versioning.steps.v1_to_v2:MigrateV1ToV2"),
       ),
       MajorVersion("2", 0, _root_of("rmmd.schema.v2")),

   The step module is only imported when a migration needs it.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

from .decisions import Answers, Decision, DecisionError, DecisionRecord, is_answered
from . import versions
from .versions import MajorVersion

SourceT = TypeVar("SourceT", bound=BaseModel)
TargetT = TypeVar("TargetT", bound=BaseModel)


class MigrationError(Exception):
    """Raised if data cannot be migrated."""


class DecisionsRequired(MigrationError):
    """Raised if a migration step needs decisions that have not been made yet."""

    def __init__(self, step: str, records: Sequence[DecisionRecord]):
        """
        :param step: name of the step that needs the decisions
        :param records: all decisions of this and all previous steps, answered or not
        """
        self.step = step
        self.records = list(records)
        super().__init__(f"Migration step {step} requires decisions.")

    @property
    def missing(self) -> list[DecisionRecord]:
        """decisions that have not been answered yet"""
        return [record for record in self.records if not is_answered(record.answer)]


##############################################################################
# Migration steps
##############################################################################


class MigrationStep(ABC, Generic[SourceT, TargetT]):
    """Migrates the latest minor of one schema major to the next major.

    Subclasses describe in their docstring what changes between the two majors and
    how existing data is migrated.

    Example::

        from rmmd.schema import v1, v2

        class MigrateV1ToV2(MigrationStep[v1.root.Root, v2.root.Root]):
            '''Species are split into ...'''

            def decisions(self, data):
                return [
                    Decision.yes_no(f"keep-foo-{name}", f"Keep foo of {name}?")
                    for name in data.species
                ]

            def migrate(self, data, decisions):
                return v2.root.Root(...)
    """

    def decisions(self, data: SourceT) -> Sequence[Decision[Any]]:
        """Decisions needed to migrate ``data``.

        Override this method if the migration cannot be done automatically. The
        default implementation requires no decisions.

        :param data: data to migrate
        :return: decisions with ids that are unique within this step
        """
        return ()

    @abstractmethod
    def migrate(self, data: SourceT, decisions: Mapping[str, Any]) -> TargetT:
        """Migrate data to the next major.

        :param data: data in the latest minor of the old major; must not be modified
        :param decisions: values of all decisions returned by :meth:`decisions` by id
        :return: data in the latest minor of the new major
        """


##############################################################################
# Migration loop
##############################################################################


def step_name(source: MajorVersion, target: MajorVersion) -> str:
    """Name of the step between two majors, used as key in decisions files."""
    return f"{source.name} -> {target.name}"


def migrate(
    data: BaseModel,
    source: MajorVersion,
    target: MajorVersion,
    answers: Answers,
    majors: Sequence[MajorVersion] | None = None,
) -> BaseModel:
    """Migrate data from one schema major to a newer one, one major at a time.

    :param data: validated data in the latest minor of ``source``
    :param source: major of ``data``
    :param target: major to migrate to; may be ``source`` (no migration needed)
    :param answers: raw answers from a decisions file
    :param majors: supported majors, oldest first (default: all supported majors)
    :return: data in the latest minor of ``target``
    :raises DecisionsRequired: if a step needs decisions that have not been made;
        later steps may require more decisions once this one is answered
    :raises DecisionError: if an answer is invalid
    :raises MigrationError: if the migration is not possible
    """
    if majors is None:
        majors = versions.MAJORS

    names = [major.name for major in majors]
    start, end = names.index(source.name), names.index(target.name)
    if end < start:
        raise MigrationError(
            f"Cannot migrate from schema major {source.name} to the older major "
            f"{target.name}."
        )

    records: list[DecisionRecord] = []
    for old, new in zip(majors[start:end], majors[start + 1 : end + 1]):
        name = step_name(old, new)
        if old.load_migration_to_next is None:
            raise MigrationError(f"No migration step {name} is implemented.")
        step = old.load_migration_to_next()

        step_answers = answers.get(name, {})
        decisions = list(step.decisions(data))
        ids = [decision.id for decision in decisions]
        if len(ids) != len(set(ids)):
            raise MigrationError(f"Migration step {name} returned duplicate decisions.")

        records.extend(
            DecisionRecord(name, decision, step_answers.get(decision.id))
            for decision in decisions
        )
        if not all(is_answered(step_answers.get(id)) for id in ids):
            raise DecisionsRequired(name, records)

        try:
            values = {d.id: d.resolve(step_answers[d.id]) for d in decisions}
        except DecisionError as err:
            raise DecisionError(f"Migration step {name}: {err}") from err

        data = step.migrate(data, values)
        if not isinstance(data, new.root):
            raise MigrationError(
                f"Migration step {name} returned {type(data).__name__} instead of "
                f"the root model of schema major {new.name}."
            )

    return data
