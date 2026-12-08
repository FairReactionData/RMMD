"""Module containing helper functions for testing."""

import copy
import importlib
import re
from pathlib import Path
from typing import Any, Self

import pytest
import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator
from pydantic_core import ErrorDetails

from rmmd.versioning import versions
from rmmd.versioning.migration import (
    Decisions,
    DecisionsRequired,
    format_decisions,
    read_decisions,
    run_step,
    step_module_name,
)
from rmmd.versioning.versions import format_version


def _err_loc_str(loc: tuple[str | int, ...]) -> str:
    """Convert a location tuple to a string"""
    loc_str = loc[0] if isinstance(loc[0], str) else f"[{loc[0]}]"

    for loc_entry in loc[1:]:
        if isinstance(loc_entry, int):
            loc_str += f"[{loc_entry}]"
        else:
            loc_str += f".{loc_entry}"

    return loc_str


class ExpectedError(BaseModel):
    """Expected validation error for a model validation test."""

    loc: tuple[str | int, ...]
    """Location of the error in the data structure."""
    msg: str | None = None
    """Expected error message.

    Either msg or msg_pattern must be provided."""
    msg_pattern: str | None = None
    """regex pattern to match against the error message.

    Either msg or msg_pattern must be provided."""

    @model_validator(mode="after")
    def check_either_msg_or_pattern_existing(self) -> Self:
        """Ensure that either msg or msg_pattern is provided."""
        if self.msg is None != self.msg_pattern is None:
            raise ValueError(
                "Either 'msg' or 'msg_pattern' must be provided, but not both."
            )
        return self

    model_config = ConfigDict(
        frozen=True,  # make instances immutable
        extra="forbid",  # forbid additional fields
    )

    def is_equivalent_to_error(self, error: ErrorDetails) -> bool:
        """Check if this expected error is equivalent to the given error."""
        if self.loc != tuple(error["loc"]):
            return False

        if self.msg and self.msg != error["msg"]:
            return False

        if self.msg_pattern and not re.match(self.msg_pattern, error["msg"]):
            return False

        return True


def assert_model_validation_errors(
    model: type[BaseModel], data: Any, expected_errors: list[ExpectedError]
):
    """Assert that the model validation raises the expected errors.

    :param model: The Pydantic model to validate against.
    :param data: The data to validate.
    :param expected_errors: A list of tuples where each tuple contains a
                            location (as a tuple of strings or integers) and a
                            regex pattern for the expected error message.
    """
    msg = ""
    # encountered ids will be removed from this set:
    unencountered_expected_errids = {i for i in range(len(expected_errors))}

    try:
        model.model_validate(data)
    except ValidationError as val_err:
        actual_errors = val_err.errors()
        # ids of actual errors that were not expected
        unexpected_actual_errids = {i for i in range(len(actual_errors))}

        for i_expected, expected_err in enumerate(expected_errors):
            for i_actual, actual_err in enumerate(actual_errors):
                if expected_err.is_equivalent_to_error(actual_err):
                    # expected error was encountered
                    unencountered_expected_errids.discard(i_expected)
                    unexpected_actual_errids.discard(i_actual)

        if unexpected_actual_errids:
            msg += "Unexpected error(s):\n"
            for i in unexpected_actual_errids:
                actual_err = actual_errors[i]
                loc = actual_err["loc"]
                errmsg = actual_err["msg"]
                input = actual_err["input"]

                if loc:
                    msg += f"    {_err_loc_str(loc)}: {errmsg}\n"
                    msg += f"        input: {input}\n"
                else:
                    msg += f"    {errmsg}\n"
                    msg += f"        input: {input}\n"

    if unencountered_expected_errids:
        msg += "Expected error(s) missing:\n"
        for i in unencountered_expected_errids:
            expected_err = expected_errors[i]
            loc = expected_err.loc
            errpattern = expected_err.msg_pattern or expected_err.msg

            if loc:
                msg += f"    {_err_loc_str(loc)}: {errpattern}\n"
            else:
                msg += f"    {errpattern}\n"

    if msg:
        pytest.fail(msg)


##############################################################################
# Migration test cases
##############################################################################

MIGRATION_STEP = re.compile(r"^v(?P<old>\d+(_\d+)?)_to_v(?P<new>\d+(_\d+)?)$")
"""name of a migration step module or of its directory of test cases"""


def _load(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_case(case: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run the migration step of a test case.

    :return: migrated and expected data
    """
    match = MIGRATION_STEP.match(case.parent.name)
    assert match, f"{case.parent} is not named after a migration step"
    old, new = (match[group].replace("_", ".") for group in ("old", "new"))
    stem = case.name.removesuffix(".yaml")
    content = _load(case)
    expected = _load(case.with_name(f"{stem}.expected.yaml"))
    decisions_file = case.with_name(f"{stem}.decisions.yaml")
    decisions = Decisions(
        read_decisions(decisions_file) if decisions_file.exists() else None
    )

    majors = {major.name: major for major in versions.MAJORS}
    try:
        if old in majors and new in majors:
            result = run_step(content, majors[old], majors[new], decisions)
        else:
            # the step of the next release: its old major is still the latest one
            latest = versions.MAJORS[-1]
            assert old == latest.name, (
                f"Migration {old} -> {new} does not start at a supported major."
            )
            step = importlib.import_module(step_module_name(old, new)).migrate
            result = step(copy.deepcopy(content), decisions)
            result = {**result, "schema_version": format_version(new, 0)}
            # until the release, `latest` still has the version of the old major
            latest.root.model_validate({**result, "schema_version": latest.version})
    except DecisionsRequired:
        questions = list(decisions.questions.values())
        pytest.fail(
            f"Unanswered questions. Add the answers to {decisions_file}:\n\n"
            + format_decisions(questions, f"answers for {case.name}")
        )
    return result, expected
