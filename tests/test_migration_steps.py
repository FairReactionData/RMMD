"""Test cases of the migration steps between schema majors.

Each migration step ``rmmd/versioning/v<old>_to_v<new>.py`` needs test cases in
``tests/migration/v<old>_to_v<new>/`` (see "Migration steps" in ``CONTRIBUTING.md``):

- ``<case>.yaml``: input file in the latest minor of the old major
- ``<case>.decisions.yaml``: answers to the questions of the step (optional, same
  format as the decisions file of ``rmmd migrate``)
- ``<case>.expected.yaml``: expected output in the first minor of the new major

Only the step itself is run, so the test cases of a step never change when later
majors are added. Until the new major is released, the old major is still the
latest one, so the input cannot be validated against the old schema yet. This is
done once the release pipeline has frozen the old major.
"""

import copy
import importlib
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

import rmmd.versioning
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

_HERE = Path(__file__).parent.resolve()
_CASES_DIR = _HERE / "migration"
_CHANGES_DIR = _HERE.parent / "changes"
_STEPS_DIR = Path(rmmd.versioning.__file__).parent
_STEP = re.compile(r"^v(?P<old>\d+(_\d+)?)_to_v(?P<new>\d+(_\d+)?)$")
"""name of a migration step module or of its directory of test cases"""
_SUFFIXES = (".decisions.yaml", ".expected.yaml")


def _steps(names: list[str]) -> set[str]:
    return {name for name in names if _STEP.match(name)}


def _cases() -> list[Path]:
    return sorted(
        path
        for path in _CASES_DIR.glob("*/*.yaml")
        if _STEP.match(path.parent.name) and not path.name.endswith(_SUFFIXES)
    )


def _load(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_case(case: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run the migration step of a test case.

    :return: migrated and expected data
    """
    match = _STEP.match(case.parent.name)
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


##############################################################################
# Tests
##############################################################################


def test_every_step_has_cases():
    modules = _steps([path.stem for path in _STEPS_DIR.glob("v*_to_v*.py")])
    case_dirs = _steps([path.name for path in _CASES_DIR.iterdir() if path.is_dir()])
    with_cases = {case.parent.name for case in _cases()}

    assert not modules - with_cases, "Migration steps without test cases."
    assert not case_dirs - modules, "Test cases without migration step."


def test_breaking_changes_have_step():
    if not list(_CHANGES_DIR.glob("*.schema-major.md")):
        pytest.skip("no breaking schema changes since the last release")
    latest = versions.MAJORS[-1].name.replace(".", "_")
    steps = [path.stem for path in _STEPS_DIR.glob(f"v{latest}_to_v*.py")]
    assert _steps(steps), (
        "changes/ contains schema-major fragments, but the migration step "
        f"rmmd/versioning/v{latest}_to_v<next major>.py is missing."
    )


@pytest.mark.parametrize(
    "case", _cases(), ids=[str(case.relative_to(_CASES_DIR)) for case in _cases()]
)
def test_migration_case(case: Path):
    result, expected = run_case(case)
    assert result == expected
