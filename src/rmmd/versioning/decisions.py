"""Decisions that a user has to make during a migration and the decisions file.

Migrations are not interactive (to keep them scriptable, e.g., by agents). Instead,
open decisions are written to a YAML file which the user fills out and passes back
to ``rmmd migrate --decisions <file>``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Generic, TypeAlias, TypeVar

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

T = TypeVar("T")

TODO = "TODO"
"""placeholder for decisions that have not been made yet"""

Answers: TypeAlias = dict[str, dict[str, Any]]
"""raw answers from a decisions file: step name -> decision id -> answer"""


class DecisionError(ValueError):
    """Raised if a decisions file or an answer in it is invalid."""


##############################################################################
# Decisions
##############################################################################


@dataclass(frozen=True)
class Decision(Generic[T]):
    """A question that a migration step cannot answer automatically."""

    id: str
    """identifier, unique within a migration step, e.g., ``split-species-C4H8``"""
    question: str
    """explanation of why the decision is needed and the question itself; may span
    multiple lines"""
    choices: Mapping[str, T]
    """allowed answers (case-insensitive) mapped to the value passed to the
    migration step; several answers may map to the same value"""

    @classmethod
    def yes_no(cls, id: str, question: str) -> Decision[bool]:
        """Create a yes/no decision.

        :param id: identifier of the decision
        :param question: explanation and question
        """
        yes = {answer: True for answer in ("y", "yes", "true")}
        no = {answer: False for answer in ("n", "no", "false")}
        return Decision(id=id, question=question, choices=yes | no)

    def allowed_values(self) -> str:
        """Human-readable list of allowed answers, aliases separated by ``|``."""
        groups: list[tuple[Any, list[str]]] = []
        for answer, value in self.choices.items():
            for group_value, answers in groups:
                if type(group_value) is type(value) and group_value == value:
                    answers.append(answer)
                    break
            else:
                groups.append((value, [answer]))
        return ", ".join("|".join(answers) for _, answers in groups)

    def resolve(self, answer: Any) -> T:
        """Convert a raw answer from the decisions file to its value.

        :param answer: answer as parsed from YAML; YAML may parse answers like
            ``yes`` or ``2`` as bool or int, so it is compared as lower-case string
        :raises DecisionError: if the answer is not allowed
        """
        normalized = str(answer).strip().lower()
        for choice, value in self.choices.items():
            if choice.lower() == normalized:
                return value
        raise DecisionError(
            f"Invalid answer {answer!r} for decision {self.id!r}. "
            f"Allowed values: {self.allowed_values()}"
        )


def is_answered(answer: Any) -> bool:
    """Whether a raw answer from the decisions file has been filled out."""
    return answer is not None and answer != TODO


##############################################################################
# Decisions file
##############################################################################


class _DecisionEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Any = None


class _DecisionsFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decisions: dict[str, dict[str, _DecisionEntry]] = {}


def read_decisions_file(path: Path) -> Answers:
    """Read the answers from a decisions file.

    :param path: path to the decisions file
    :return: raw answers by step name and decision id
    :raises DecisionError: if the file has an invalid structure
    """
    with open(path, encoding="utf-8") as file:
        try:
            content = yaml.safe_load(file) or {}
        except yaml.YAMLError as err:
            raise DecisionError(
                f"Could not parse decisions file {path}: {err}"
            ) from err

    try:
        parsed = _DecisionsFile.model_validate(content)
    except ValidationError as err:
        raise DecisionError(f"Invalid decisions file {path}:\n{err}") from err

    return {
        step: {id: entry.decision for id, entry in entries.items()}
        for step, entries in parsed.decisions.items()
    }


@dataclass(frozen=True)
class DecisionRecord:
    """A decision of a migration step and its raw answer, if any."""

    step: str
    decision: Decision[Any]
    answer: Any = None


def format_decisions_file(records: Sequence[DecisionRecord], header: str) -> str:
    """Create the content of a decisions file.

    The file is written by hand instead of with ``yaml.dump`` to include each
    decision's question and allowed values as comments.

    :param records: decisions in the order they should appear, grouped by step
    :param header: text at the top of the file; may span multiple lines
    """
    lines = [f"# {line}".rstrip() for line in header.splitlines()]
    lines.append("decisions:")

    current_step = None
    for record in records:
        if record.step != current_step:
            current_step = record.step
            lines.append(f"  {json.dumps(record.step)}:")

        answer = record.answer if is_answered(record.answer) else TODO
        lines.append(f"    {json.dumps(record.decision.id)}:")
        lines.extend(
            f"      # {line}".rstrip() for line in record.decision.question.splitlines()
        )
        lines.append(
            f"      decision: {json.dumps(answer)}"
            f"  # allowed values: {record.decision.allowed_values()}"
        )

    return "\n".join(lines) + "\n"
