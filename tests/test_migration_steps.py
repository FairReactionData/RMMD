"""Test cases of the migration steps between schema majors (see
``tests/migration/README.md``)."""

from pathlib import Path

import pytest

import rmmd.versioning

from .helpers import MIGRATION_STEP, run_case

_HERE = Path(__file__).parent.resolve()
_CASES_DIR = _HERE / "migration"
_STEPS_DIR = Path(rmmd.versioning.__file__).parent
_SUFFIXES = (".decisions.yaml", ".expected.yaml")


def _steps(names: list[str]) -> set[str]:
    return {name for name in names if MIGRATION_STEP.match(name)}


def _cases() -> list[Path]:
    return sorted(
        path
        for path in _CASES_DIR.glob("*/*.yaml")
        if MIGRATION_STEP.match(path.parent.name) and not path.name.endswith(_SUFFIXES)
    )


##############################################################################
# Tests
##############################################################################


def test_every_step_has_cases():
    modules = _steps([path.stem for path in _STEPS_DIR.glob("v*_to_v*.py")])
    case_dirs = _steps([path.name for path in _CASES_DIR.iterdir() if path.is_dir()])
    with_cases = {case.parent.name for case in _cases()}

    assert not modules - with_cases, "Migration steps without test cases."
    assert not case_dirs - modules, "Test cases without migration step."


@pytest.mark.parametrize(
    "case", _cases(), ids=[str(case.relative_to(_CASES_DIR)) for case in _cases()]
)
def test_migration_case(case: Path):
    result, expected = run_case(case)
    assert result == expected
