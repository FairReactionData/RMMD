"""Migration of RMMD files between schema majors.

Data is migrated one major at a time (e.g., 1 -> 2 -> 3). Within a major, no
migration is needed because minors are backward compatible.

Migration steps convert plain data (the parsed YAML content of a file) instead of
Pydantic models of the old and the new major. Before each step, the data is
validated against the frozen schema package of the old major, and afterwards
against the schema of the new major, but the step itself never touches these
models. Frozen schema packages are old code that only keeps working as long as
Pydantic and Python stay compatible with it. If keeping a frozen package working
becomes too much maintenance work (e.g., after a Pydantic or Python update), it can
be dropped or replaced by a JSON Schema without rewriting any migration step.
Database migration tools such as Alembic or Django's migrations follow the same
pattern: migrations operate on the stored data, not on the current models.

Adding a migration step
=======================

A step migrates the latest minor of one major to the first minor of the next major.
The first pull request that breaks the schema adds the step for the next release as
a function ``migrate`` in a module of this package named after the two majors, e.g.,
``rmmd/versioning/v1_to_v2.py`` (beta: ``v0_1_to_v0_2.py``). Later breaking pull
requests extend it. Test cases go into ``tests/migration/v1_to_v2/``, see
"Migration steps" in ``CONTRIBUTING.md``::

    from typing import Any

    from rmmd.versioning.migration import Decisions, Question

    def migrate(content: dict[str, Any], decisions: Decisions) -> dict[str, Any]:
        '''Describe what changes between the majors and how data is migrated.'''
        species = content.get("species", {})
        # independent questions are asked together
        splits = decisions.ask_all([
            Question(
                f"split-{name}",
                f"Species {name} cannot be represented in 2.0 anymore because ...\\n"
                "Should it be split into several species?",
                ["yes", "no"],
            )
            for name in species
        ])
        # follow-up questions are only asked once the first ones are answered
        parts = decisions.ask_all([
            Question(f"parts-{name}", f"Into how many species is {name} split?", ["2", "3"])
            for name, split in zip(species, splits)
            if split == "yes"
        ])
        ...
        return content

``content`` is valid for the latest minor of the old major. It is a copy, so the
step may modify and return it. The step does not need to update
``schema_version``. If it needs input from the user, it asks questions with
:meth:`Decisions.ask_all` or :meth:`Decisions.ask`. If a question is not answered
yet, these methods abort the step, and all questions asked so far are written to a
decisions file for the user, see ``rmmd migrate --help``. Do not catch
:class:`DecisionsRequired` in a step. Steps must not import schema packages, so that
they keep working if a frozen package is dropped (see above).
"""

import copy
import importlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from . import versions
from .versions import Major, find_major, format_version, read_version

TODO = "TODO"
"""placeholder for answers in the decisions file"""


class MigrationError(Exception):
    """Raised if data cannot be migrated."""


class DecisionError(MigrationError):
    """Raised if a decisions file or an answer in it is invalid."""


class DecisionsRequired(MigrationError):
    """Raised if a migration step asked questions that have not been answered."""


##############################################################################
# Decisions
##############################################################################


@dataclass
class Question:
    """A question asked by a migration step."""

    id: str
    """unique id across all steps, e.g., ``"split-C4H8"``; key in the decisions file"""
    text: str
    """question and explanation for the user; may be multiline"""
    choices: list[str]
    """allowed answers, e.g., ``["yes", "no"]``"""
    answer: str | None = None
    """the user's answer, or None, if not answered yet (set by :class:`Decisions`)"""


class Decisions:
    """Answers of the user to questions that migration steps cannot decide."""

    def __init__(self, answers: dict[str, str] | None = None):
        """
        :param answers: answers by question id, e.g., read from a decisions file
        """
        self.answers = answers or {}
        self.questions: dict[str, Question] = {}
        """all questions asked so far by id"""

    def ask_all(self, questions: Sequence[Question]) -> list[str]:
        """Ask the user questions that do not depend on each other's answers.

        Ask independent questions together, so that the user can answer them in one
        go. Ask a question that depends on an answer only after getting that answer.

        :return: the answers in the order of ``questions``
        :raises DecisionsRequired: if a question is not answered yet; this aborts the
            step, and the user is asked to answer all questions asked so far
        :raises DecisionError: if an answer is not one of the choices
        """
        for question in questions:
            if question.id in self.questions:
                raise MigrationError(f"Question {question.id!r} was asked twice.")
            answer = self.answers.get(question.id)
            if answer is not None and answer not in question.choices:
                raise DecisionError(
                    f"Invalid answer {answer!r} to {question.id!r}. "
                    f"Allowed: {', '.join(question.choices)}"
                )
            self.questions[question.id] = replace(question, answer=answer)

        answers = [self.questions[q.id].answer for q in questions]
        if any(answer is None for answer in answers):
            raise DecisionsRequired("A question is not answered yet.")
        return [answer for answer in answers if answer is not None]

    def ask(self, id: str, text: str, choices: Sequence[str]) -> str:
        """Ask the user a single question, see :meth:`ask_all`."""
        return self.ask_all([Question(id, text, list(choices))])[0]

    @property
    def missing(self) -> list[Question]:
        """questions that have not been answered yet"""
        return [q for q in self.questions.values() if q.answer is None]


def read_decisions(path: Path) -> dict[str, str]:
    """Read the answers from a decisions file.

    :return: answers by question id; unanswered questions are left out
    :raises DecisionError: if the file is malformed
    """
    try:
        content = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as err:
        raise DecisionError(f"Could not read {path}: {err}") from err

    entries = content.get("decisions") if isinstance(content, dict) else None
    if not isinstance(entries, dict):
        raise DecisionError(f"{path}: expected a mapping 'decisions'.")

    answers = {}
    for id, entry in entries.items():
        if not isinstance(entry, dict) or "decision" not in entry:
            raise DecisionError(f"{path}: expected 'decision' for {id!r}.")
        answer = entry["decision"]
        if answer == TODO or answer is None:
            continue
        # YAML parses unquoted yes/no as bool and numbers as int or float
        if isinstance(answer, bool):
            answer = "yes" if answer else "no"
        answers[str(id)] = str(answer)
    return answers


def format_decisions(questions: Sequence[Question], header: str) -> str:
    """Write questions and their answers (TODO, if missing) as decisions file.

    :param header: comment at the top of the file
    """
    lines = [f"# {line}" for line in header.splitlines()]
    lines.append("decisions:")
    for q in questions:
        # JSON strings are valid YAML and keep answers like "yes" or "2" strings
        lines.append(f"  {json.dumps(q.id)}:")
        lines += [f"    # {line}" for line in q.text.splitlines()]
        answer = json.dumps(TODO if q.answer is None else q.answer)
        lines.append(f"    decision: {answer}  # allowed: {', '.join(q.choices)}")
    return "\n".join(lines) + "\n"


##############################################################################
# Migration loop
##############################################################################


def step_module(old: Major, new: Major) -> str:
    """Name of the module that migrates ``old`` to ``new``, e.g.,
    ``rmmd.versioning.v0_1_to_v0_2``."""
    return step_module_name(old.name, new.name)


def step_module_name(old: str, new: str) -> str:
    """Name of the module that migrates the major named ``old`` to the major named
    ``new``, e.g., ``("0.1", "0.2")`` -> ``rmmd.versioning.v0_1_to_v0_2``."""
    return f"{__package__}.v{old.replace('.', '_')}_to_v{new.replace('.', '_')}"


def run_step(
    content: dict[str, Any], old: Major, new: Major, decisions: Decisions
) -> dict[str, Any]:
    """Migrate data from the latest minor of ``old`` to the first minor of ``new``.

    :param content: data of the major ``old``; not modified
    :param decisions: answers of the user; collects the questions of the step
    :return: migrated data, valid for ``new``
    :raises pydantic.ValidationError: if ``content`` is not valid for ``old``
    :raises DecisionsRequired: if the step asked questions that are not answered
    :raises DecisionError: if an answer is invalid
    :raises MigrationError: if the step is missing or returns invalid data
    """
    old.root.model_validate(content)

    module = step_module(old, new)
    try:
        step = importlib.import_module(module).migrate
    except ModuleNotFoundError as err:
        if err.name != module:
            raise
        raise MigrationError(f"Migration {old.name} -> {new.name} is missing.")

    try:
        migrated = step(copy.deepcopy(content), decisions)
    except DecisionsRequired as err:
        raise DecisionsRequired(
            f"Migration {old.name} -> {new.name} requires decisions."
        ) from err

    migrated = _with_version(migrated, format_version(new.name, 0))
    try:
        new.root.model_validate(migrated)
    except ValidationError as err:
        raise MigrationError(
            f"Migration {old.name} -> {new.name} produced invalid data. This is a bug "
            f"in rmmd, please report it.\n{err}"
        ) from err
    return migrated


def migrate(content: dict[str, Any], decisions: Decisions) -> dict[str, Any]:
    """Migrate data to the latest schema version, one major at a time.

    :param content: data of an RMMD file, e.g., parsed from YAML; not modified
    :param decisions: answers of the user; collects the questions of all steps
    :return: migrated data with the latest schema version; validate it with
        :class:`rmmd.schema.latest.root.Root` to work with it
    :raises SchemaVersionError: if the schema version of ``content`` is invalid or
        not supported
    :raises pydantic.ValidationError: if ``content`` is not valid for its schema
        version
    :raises DecisionsRequired: if a step asked questions that are not answered
        (later steps may ask more questions once these are answered)
    :raises DecisionError: if an answer is invalid
    :raises MigrationError: if the migration is not possible
    """
    source = find_major(read_version(content))
    majors = versions.MAJORS
    start = majors.index(source)
    if start == len(majors) - 1:
        source.root.model_validate(content)
    for old, new in zip(majors[start:], majors[start + 1 :]):
        content = run_step(content, old, new, decisions)
    # minors are backward compatible
    return _with_version(content, majors[-1].version)


def _with_version(content: dict[str, Any], version: str) -> dict[str, Any]:
    """Copy of ``content`` with another schema version (at the same position)."""
    return {**content, "schema_version": version}
