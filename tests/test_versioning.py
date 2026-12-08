"""Tests for schema version detection, migration and the related CLI commands."""

import importlib
import sys
from pathlib import Path
from types import ModuleType
from typing import Annotated

import pytest
import yaml
from click.testing import CliRunner
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from rmmd.cli import rmmd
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
    step_module,
)
from rmmd.versioning.versions import (
    Major,
    SchemaVersionError,
    parse_version,
    read_version,
)

_EXAMPLES_DIR = Path(__file__).parent.parent / "examples"


##############################################################################
# Toy schema majors: 0.1 -> 0.2 -> 1
##############################################################################


class _RootA(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Annotated[str, Field(pattern=r"^0\.1\.\d+b0?$")]
    species: list[str] = []


class _RootB(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Annotated[str, Field(pattern=r"^0\.2\.\d+b0?$")]
    species: list[str] = []


class _RootC(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Annotated[str, Field(pattern=r"^1\.\d+$")]
    species: dict[str, int] = {}


def _a_to_b(data: _RootA, decisions: Decisions) -> _RootB:
    """Species are only kept if the user wants to keep them."""
    keep = decisions.ask_all(
        [
            Question(f"keep-{name}", f"Keep {name}?", ["yes", "no"])
            for name in data.species
        ]
    )
    kept = [name for name, answer in zip(data.species, keep) if answer == "yes"]
    return _RootB(schema_version="0.2.1b", species=kept)


def _b_to_c(data: _RootB, decisions: Decisions) -> _RootC:
    """Each species gets a number of isomers chosen by the user, if it has any."""
    has_isomers = decisions.ask_all(
        [
            Question(f"has-isomers-{name}", "Isomers?", ["yes", "no"])
            for name in data.species
        ]
    )
    # follow-up question
    with_isomers = [n for n, a in zip(data.species, has_isomers) if a == "yes"]
    isomers = decisions.ask_all(
        [
            Question(f"isomers-{name}", "How many\nisomers?", ["2", "3"])
            for name in with_isomers
        ]
    )
    species = dict.fromkeys(data.species, 1) | dict(
        zip(with_isomers, map(int, isomers))
    )
    return _RootC(schema_version="1.0", species=species)


def _module(name: str, **attributes) -> ModuleType:
    module = ModuleType(name)
    module.__dict__.update(attributes)
    return module


@pytest.fixture
def toy_majors(monkeypatch):
    """Replace the supported schema majors and migration steps by toys."""
    majors = (Major("0.1.0b", "toy_a"), Major("0.2.1b", "toy_b"), Major("1.0", "toy_c"))
    modules = [
        _module("toy_a.root", Root=_RootA),
        _module("toy_b.root", Root=_RootB),
        _module("toy_c.root", Root=_RootC),
        _module(step_module(majors[0], majors[1]), migrate=_a_to_b),
        _module(step_module(majors[1], majors[2]), migrate=_b_to_c),
    ]
    for module in modules:
        monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(versions, "MAJORS", majors)
    return majors


def _runner() -> CliRunner:
    try:  # click < 8.2 mixes stderr into stdout by default
        return CliRunner(mix_stderr=False)
    except TypeError:
        return CliRunner()


##############################################################################
# Versions
##############################################################################


@pytest.mark.parametrize(
    "version, major, minor",
    [("0.1.0b0", "0.1", 0), ("0.1.0b", "0.1", 0), ("0.12.3b", "0.12", 3),
     ("1.0", "1", 0), ("2.10", "2", 10)],
)  # fmt: skip
def test_parse_version(version, major, minor):
    assert parse_version(version) == (major, minor)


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


def test_supported_majors_are_consistent():
    for major in versions.MAJORS:
        # the root model must accept the version written by this package
        field = major.root.model_fields["schema_version"]
        TypeAdapter(Annotated[field.annotation, field]).validate_python(major.version)
    for old, new in zip(versions.MAJORS, versions.MAJORS[1:]):
        importlib.import_module(step_module(old, new))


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
    data = _RootA(schema_version="0.1.0b", species=["A", "B", "C"])
    result = migrate(data, toy_majors[0], Decisions(answers))
    assert result == _RootC(schema_version="1.0", species={"A": 3, "B": 1})


def test_migrate_asks_step_by_step(toy_majors):
    data = _RootA(schema_version="0.1.0b", species=["A", "B"])

    decisions = Decisions()
    with pytest.raises(DecisionsRequired, match="0.1 -> 0.2"):
        migrate(data, toy_majors[0], decisions)
    assert list(decisions.questions) == ["keep-A", "keep-B"]

    # questions of the second step depend on the result of the first step
    decisions = Decisions({"keep-A": "yes", "keep-B": "no"})
    with pytest.raises(DecisionsRequired, match="0.2 -> 1"):
        migrate(data, toy_majors[0], decisions)
    assert [q.id for q in decisions.missing] == ["has-isomers-A"]

    # follow-up questions are only asked after the question they depend on
    decisions = Decisions({"keep-A": "yes", "keep-B": "no", "has-isomers-A": "yes"})
    with pytest.raises(DecisionsRequired, match="0.2 -> 1"):
        migrate(data, toy_majors[0], decisions)
    assert [q.id for q in decisions.missing] == ["isomers-A"]


def test_migrate_latest_is_noop(toy_majors):
    data = _RootC(schema_version="1.0")
    assert migrate(data, toy_majors[2], Decisions()) is data


def test_migrate_reports_missing_step(toy_majors, monkeypatch):
    monkeypatch.delitem(sys.modules, step_module(toy_majors[1], toy_majors[2]))
    with pytest.raises(MigrationError, match="Migration 0.2 -> 1 is missing"):
        migrate(_RootB(schema_version="0.2.0b"), toy_majors[1], Decisions())


##############################################################################
# CLI
##############################################################################


def _write(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    return path


def test_cli_validate_example():
    result = _runner().invoke(rmmd, ["validate", str(_EXAMPLES_DIR / "minimal.yaml")])
    assert result.exit_code == 0, result.output
    assert "Validation succeeded" in result.output


def test_cli_validate_unsupported_major(tmp_path):
    file = _write(tmp_path / "f.yaml", "schema_version: 0.9.0b\n")
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 1
    assert "Schema major 0.9 is not supported" in result.stderr


def test_cli_validate_newer_minor(tmp_path):
    minimal = (_EXAMPLES_DIR / "minimal.yaml").read_text().replace("0.1.0b0", "0.1.7b")
    file = _write(tmp_path / "f.yaml", minimal)
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 0, result.output
    assert "Upgrading rmmd may fix" in result.stderr

    file = _write(tmp_path / "g.yaml", minimal + "\nnew: 1\n")
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 1
    assert "Upgrading rmmd may fix" in result.stderr


def test_cli_validate_outdated_major(tmp_path, toy_majors):
    file = _write(tmp_path / "f.yaml", "schema_version: 0.2.0b\nspecies: [A]\n")
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 0, result.output
    assert "schema major 0.2 is outdated" in result.stderr


def test_cli_migrate_with_decisions(tmp_path, toy_majors):
    file = _write(tmp_path / "f.yaml", "schema_version: '0.1.0b'\nspecies: [A, B]\n")
    output = tmp_path / "out.yaml"
    decisions = tmp_path / "f.decisions.yaml"
    args = ["migrate", str(file), "-o", str(output)]

    # first step: the decisions file is created next to the input
    result = _runner().invoke(rmmd, args)
    assert result.exit_code == 3, result.output
    assert f"--decisions {decisions}" in result.stderr
    assert not output.exists()
    text = decisions.read_text()
    assert "# Keep A?" in text and "allowed: yes, no" in text

    # second step: answers of the first step are kept
    decisions.write_text(text.replace('"TODO"', "yes", 1).replace('"TODO"', "no", 1))
    result = _runner().invoke(rmmd, args)
    assert result.exit_code == 3, result.output
    assert read_decisions(decisions) == {"keep-A": "yes", "keep-B": "no"}
    assert '"has-isomers-A"' in decisions.read_text()

    # follow-up question
    decisions.write_text(decisions.read_text().replace('"TODO"', "yes"))
    result = _runner().invoke(rmmd, args)
    assert result.exit_code == 3, result.output
    assert '"isomers-A"' in decisions.read_text()

    decisions.write_text(decisions.read_text().replace('"TODO"', "2"))
    result = _runner().invoke(rmmd, args)
    assert result.exit_code == 0, result.output
    assert yaml.safe_load(output.read_text()) == {
        "schema_version": "1.0",
        "species": {"A": 2},
    }


def test_cli_migrate_invalid_answer(tmp_path, toy_majors):
    file = _write(tmp_path / "f.yaml", "schema_version: '0.2.0b'\nspecies: [A]\n")
    decisions = _write(
        tmp_path / "d.yaml",
        "decisions:\n  has-isomers-A:\n    decision: yes\n  isomers-A:\n    decision: 5\n",
    )
    result = _runner().invoke(
        rmmd, ["migrate", str(file), "--decisions", str(decisions)]
    )
    assert result.exit_code == 1
    assert "Invalid answer '5' to 'isomers-A'" in result.stderr


def test_cli_migrate_latest_bumps_minor(tmp_path, toy_majors, monkeypatch):
    monkeypatch.setattr(versions, "MAJORS", (*toy_majors[:2], Major("1.3", "toy_c")))
    file = _write(tmp_path / "f.yaml", "schema_version: '1.0'\nspecies: {A: 2}\n")
    result = _runner().invoke(rmmd, ["migrate", str(file)])
    assert result.exit_code == 0, result.output
    assert yaml.safe_load(result.stdout) == {
        "schema_version": "1.3",
        "species": {"A": 2},
    }
