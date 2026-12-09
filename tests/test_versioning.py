"""Tests for schema version detection and migration (see ``conftest.py`` for the toy
schema majors used by many tests)."""

import importlib
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from rmmd import schema
from rmmd.versioning import versions
from rmmd.versioning.migration import (
    DecisionError,
    Decisions,
    DecisionsRequired,
    MigrationError,
    Question,
    format_decisions,
    migrate,
    read_decisions,
    run_step,
    step_module,
)
from .helpers import run_case

from rmmd.versioning.versions import (
    Major,
    SchemaVersionError,
    format_version,
    package_name,
    parse_version,
    read_version,
    version_key,
    version_pattern,
)


def _write(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    return path


##############################################################################
# Versions
##############################################################################


@pytest.mark.parametrize("version", ["1", "1.0.0", "0.1.0", "0.0.1b", "01.2", "v1.2"])
def test_parse_invalid_version(version):
    with pytest.raises(SchemaVersionError, match="Invalid schema version"):
        parse_version(version)


def test_read_version_rejects_unquoted_numbers():
    with pytest.raises(SchemaVersionError, match="must be a string"):
        read_version(yaml.safe_load("schema_version: 1.10"))


def test_read_version_requires_version():
    with pytest.raises(SchemaVersionError, match="Missing 'schema_version'"):
        read_version({"metadata": {}})


@pytest.mark.parametrize(
    "name, minor, version, key",
    [("0.1", 0, "0.1.0b", (0, 1, 0)), ("0.12", 3, "0.12.3b", (0, 12, 3)),
     ("1", 0, "1.0", (1, 0, 0)), ("2", 10, "2.10", (2, 0, 10))],
)  # fmt: skip
def test_version_helpers(name, minor, version, key):
    assert format_version(name, minor) == version
    assert parse_version(version) == (name, minor)
    assert version_key(version) == key


def test_parse_version_accepts_b0():
    assert parse_version("0.1.0b0") == ("0.1", 0)


def test_majors_are_found(tmp_path, monkeypatch):
    for name in ["latest", "_v1", "_v0_10", "_v0_2", "_v0", "_vfoo", "other"]:
        (tmp_path / name).mkdir()
        (tmp_path / name / "__init__.py").touch()
    monkeypatch.setattr(schema, "__path__", [str(tmp_path)])
    packages = [major.package for major in versions._find_majors()]
    assert packages == [
        "rmmd.schema._v0_2", "rmmd.schema._v0_10", "rmmd.schema._v1", "rmmd.schema.latest"
    ]  # fmt: skip


@pytest.mark.parametrize("major", versions.MAJORS, ids=lambda major: major.package)
def test_supported_major_is_consistent(major: Major):
    field = major.root.model_fields["schema_version"]
    patterns = [m.pattern for m in field.metadata if hasattr(m, "pattern")]
    # the release pipeline relies on this pattern and on the default
    assert patterns == [version_pattern(major.name)]
    assert parse_version(major.version)  # the default is the version written
    if major is not versions.MAJORS[-1]:
        assert major.package == f"rmmd.schema.{package_name(major.name)}"


def test_supported_steps_exist():
    for old, new in zip(versions.MAJORS, versions.MAJORS[1:]):
        importlib.import_module(step_module(old.name, new.name))


##############################################################################
# Decisions
##############################################################################


def test_ask_all_records_questions():
    decisions = Decisions({"a": "no", "c": "3"})
    assert decisions.ask("a", "A?", ["yes", "no"]) == "no"
    questions = [Question("b", "B?", ["2", "3"]), Question("c", "C?", ["2", "3"])]
    with pytest.raises(DecisionsRequired):
        decisions.ask_all(questions)
    assert list(decisions.questions) == ["a", "b", "c"]
    assert [q.id for q in decisions.missing] == ["b"]


def test_ask_rejects_invalid_answer():
    with pytest.raises(DecisionError, match="Allowed: 2, 3"):
        Decisions({"a": "4"}).ask("a", "A?", ["2", "3"])


def test_ask_rejects_duplicate_questions():
    decisions = Decisions({"a": "yes"})
    decisions.ask("a", "A?", ["yes", "no"])
    with pytest.raises(MigrationError, match="asked twice"):
        decisions.ask("a", "A?", ["yes", "no"])


def test_decisions_file_round_trip(tmp_path):
    questions = [
        Question("keep-A", "Keep A?", ["yes", "no"], "no"),
        Question("n", "line 1\nline 2", ["2", "3"], None),
    ]
    path = tmp_path / "decisions.yaml"
    path.write_text(format_decisions(questions, "header"))

    text = path.read_text()
    assert "# line 1\n" in text and "# line 2\n" in text
    assert read_decisions(path) == {"keep-A": "no"}

    # unquoted answers are parsed as bool or int by YAML
    path.write_text(text.replace('"no"', "no").replace('"TODO"', "3"))
    assert read_decisions(path) == {"keep-A": "no", "n": "3"}


def test_decisions_file_must_be_mapping(tmp_path):
    path = tmp_path / "decisions.yaml"
    path.write_text("decisions:\n  a: yes\n")
    with pytest.raises(DecisionError, match="expected 'decision' for 'a'"):
        read_decisions(path)


##############################################################################
# Migration loop
##############################################################################


def test_migrate_one_step_at_a_time(toy_majors):
    answers = {"keep-A": "yes", "keep-B": "yes", "keep-C": "no",
               "has-isomers-A": "yes", "has-isomers-B": "no", "isomers-A": "3"}  # fmt: skip
    content = {"schema_version": "0.97.0b", "species": ["A", "B", "C"]}
    result = migrate(content, Decisions(answers))
    assert result == {"schema_version": "99.0", "species": {"A": 3, "B": 1}}
    assert content == {"schema_version": "0.97.0b", "species": ["A", "B", "C"]}


def test_migrate_asks_step_by_step(toy_majors):
    content = {"schema_version": "0.97.0b", "species": ["A", "B"]}

    decisions = Decisions()
    with pytest.raises(DecisionsRequired, match="0.97 -> 0.98"):
        migrate(content, decisions)
    assert list(decisions.questions) == ["keep-A", "keep-B"]

    # questions of the second step depend on the result of the first step
    decisions = Decisions({"keep-A": "yes", "keep-B": "no"})
    with pytest.raises(DecisionsRequired, match="0.98 -> 99"):
        migrate(content, decisions)
    assert [q.id for q in decisions.missing] == ["has-isomers-A"]

    # follow-up questions are only asked after the question they depend on
    decisions = Decisions({"keep-A": "yes", "keep-B": "no", "has-isomers-A": "yes"})
    with pytest.raises(DecisionsRequired, match="0.98 -> 99"):
        migrate(content, decisions)
    assert [q.id for q in decisions.missing] == ["isomers-A"]


def test_migrate_validates_input(toy_majors):
    with pytest.raises(ValidationError):
        migrate({"schema_version": "0.97.0b", "foo": 1}, Decisions())
    with pytest.raises(ValidationError):
        migrate({"schema_version": "99.0", "foo": 1}, Decisions())


def test_migrate_rejects_unsupported_major(toy_majors):
    with pytest.raises(SchemaVersionError, match="Schema major 3 is not supported"):
        migrate({"schema_version": "3.0"}, Decisions())


def test_run_step_sets_first_minor(toy_majors):
    content = {"schema_version": "0.98.1b", "species": []}
    result = run_step(content, toy_majors[1], toy_majors[2], Decisions())
    assert result == {"schema_version": "99.0", "species": {}}


def test_run_step_rejects_invalid_result(toy_majors, monkeypatch):
    def broken(content: dict[str, Any], decisions: Decisions) -> dict[str, Any]:
        return content  # species is still a list

    step = ModuleType("step")
    step.migrate = broken
    monkeypatch.setitem(
        sys.modules, step_module(toy_majors[1].name, toy_majors[2].name), step
    )
    with pytest.raises(MigrationError, match="0.98 -> 99 produced invalid data"):
        run_step(
            {"schema_version": "0.98.1b", "species": ["A"]},
            toy_majors[1],
            toy_majors[2],
            Decisions(),
        )


def test_migrate_reports_missing_step(toy_majors, monkeypatch):
    monkeypatch.delitem(
        sys.modules, step_module(toy_majors[1].name, toy_majors[2].name)
    )
    with pytest.raises(MigrationError, match="Migration 0.98 -> 99 is missing"):
        migrate({"schema_version": "0.98.0b"}, Decisions())


def _write_case(directory: Path, content: str, expected: str, decisions: str = ""):
    directory.mkdir(parents=True, exist_ok=True)
    _write(directory / "case.yaml", content)
    _write(directory / "case.expected.yaml", expected)
    if decisions:
        _write(directory / "case.decisions.yaml", decisions)
    return directory / "case.yaml"


def test_run_case_of_pending_step(tmp_path, toy_majors, monkeypatch):
    # the step 0.98 -> 99 is not released yet
    monkeypatch.setattr(versions, "MAJORS", (Major("toy_a"), Major("toy_c_pending")))
    case = _write_case(
        tmp_path / "v0_98_to_v99",
        "schema_version: 0.98.0b\nspecies: [A]\n",
        "schema_version: '99.0'\nspecies: {A: 1}\n",
        "decisions:\n  has-isomers-A: {decision: no}\n",
    )
    result, expected = run_case(case)
    assert result == expected
