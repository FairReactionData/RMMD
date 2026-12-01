"""Tests for schema version detection, migration and the related CLI commands."""

from pathlib import Path
from typing import Annotated

import pytest
import yaml
from click.testing import CliRunner
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from rmmd.cli import rmmd
from rmmd.versioning import versions
from rmmd.versioning.decisions import (
    Decision,
    DecisionError,
    DecisionRecord,
    format_decisions_file,
    read_decisions_file,
)
from rmmd.versioning.migration import (
    DecisionsRequired,
    MigrationError,
    MigrationStep,
    migrate,
)
from rmmd.versioning.versions import (
    MajorVersion,
    SchemaVersion,
    SchemaVersionError,
    read_schema_version,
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


class _AToB(MigrationStep[_RootA, _RootB]):
    """Species are only kept if the user wants to keep them."""

    def decisions(self, data):
        return [
            Decision.yes_no(f"keep-{name}", f"Keep {name}?") for name in data.species
        ]

    def migrate(self, data, decisions):
        kept = [s for s in data.species if decisions[f"keep-{s}"]]
        return _RootB(schema_version="0.2.1b", species=kept)


class _BToC(MigrationStep[_RootB, _RootC]):
    """Each species gets a number of isomers chosen by the user."""

    def decisions(self, data):
        return [
            Decision(
                f"isomers-{name}", f"How many isomers\nhas {name}?", {"2": 2, "3": 3}
            )
            for name in data.species
        ]

    def migrate(self, data, decisions):
        isomers = {s: decisions[f"isomers-{s}"] for s in data.species}
        return _RootC(schema_version="1.0", species=isomers)


_TOY_MAJORS = (
    MajorVersion("0.1", 0, lambda: _RootA, lambda: _AToB()),
    MajorVersion("0.2", 1, lambda: _RootB, lambda: _BToC()),
    MajorVersion("1", 0, lambda: _RootC),
)


@pytest.fixture
def toy_majors(monkeypatch):
    """Replace the supported schema majors by the toy majors."""
    monkeypatch.setattr(versions, "MAJORS", _TOY_MAJORS)
    return _TOY_MAJORS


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
def test_parse_schema_version(version, major, minor):
    assert SchemaVersion.parse(version) == SchemaVersion(major, minor)


@pytest.mark.parametrize("version", ["1", "1.0.0", "0.1.0", "0.0.1b", "01.2", "v1.2"])
def test_parse_invalid_schema_version(version):
    with pytest.raises(SchemaVersionError, match="Invalid schema version"):
        SchemaVersion.parse(version)


def test_read_schema_version_rejects_unquoted_numbers():
    content = yaml.safe_load("schema_version: 1.10")
    with pytest.raises(SchemaVersionError, match="must be a string"):
        read_schema_version(content)


def test_read_schema_version_requires_version():
    with pytest.raises(SchemaVersionError, match="Missing 'schema_version'"):
        read_schema_version({"metadata": {}})


def test_supported_majors_are_consistent():
    for major in versions.MAJORS:
        # the root model must accept the version written by this package
        field = major.root.model_fields["schema_version"]
        TypeAdapter(Annotated[field.annotation, field]).validate_python(
            str(major.version)
        )
    for old in versions.MAJORS[:-1]:
        assert old.load_migration_to_next is not None, old.name


##############################################################################
# Decisions
##############################################################################


@pytest.mark.parametrize("answer, value", [("yes", True), (True, True), ("N", False)])
def test_yes_no_decision(answer, value):
    # YAML parses unquoted yes/true as bool
    assert Decision.yes_no("x", "?").resolve(answer) is value


def test_decision_rejects_invalid_answer():
    decision = Decision("x", "?", {"2": 2, "3": 3})
    assert decision.resolve(2) == 2
    with pytest.raises(DecisionError, match="Allowed values: 2, 3"):
        decision.resolve("4")


def test_allowed_values_groups_aliases():
    assert Decision.yes_no("x", "?").allowed_values() == "y|yes|true, n|no|false"


def test_decisions_file_round_trip(tmp_path):
    records = [
        DecisionRecord("0.1 -> 0.2", Decision.yes_no("keep-A", "Keep A?"), "no"),
        DecisionRecord("0.2 -> 1", Decision("n", "line 1\nline 2", {"2": 2}), None),
    ]
    path = tmp_path / "decisions.yaml"
    path.write_text(format_decisions_file(records, "header"))

    text = path.read_text()
    assert "# line 1\n" in text and "# line 2\n" in text
    assert read_decisions_file(path) == {
        "0.1 -> 0.2": {"keep-A": "no"},
        "0.2 -> 1": {"n": "TODO"},
    }


def test_decisions_file_rejects_unknown_keys(tmp_path):
    path = tmp_path / "decisions.yaml"
    path.write_text("decisions:\n  step:\n    id:\n      answer: yes\n")
    with pytest.raises(DecisionError, match="Invalid decisions file"):
        read_decisions_file(path)


##############################################################################
# Migration loop
##############################################################################


def test_migrate_one_step_at_a_time(toy_majors):
    a, _, c = toy_majors
    answers = {
        "0.1 -> 0.2": {"keep-A": "yes", "keep-B": "no"},
        "0.2 -> 1": {"isomers-A": 3},
    }
    result = migrate(_RootA(schema_version="0.1.0b", species=["A", "B"]), a, c, answers)
    assert result == _RootC(schema_version="1.0", species={"A": 3})


def test_migrate_asks_for_decisions_step_by_step(toy_majors):
    a, _, c = toy_majors
    data = _RootA(schema_version="0.1.0b", species=["A"])

    with pytest.raises(DecisionsRequired) as first:
        migrate(data, a, c, {})
    assert first.value.step == "0.1 -> 0.2"
    assert [r.decision.id for r in first.value.missing] == ["keep-A"]

    # decisions of the second step depend on the result of the first step
    with pytest.raises(DecisionsRequired) as second:
        migrate(data, a, c, {"0.1 -> 0.2": {"keep-A": "yes"}})
    assert second.value.step == "0.2 -> 1"
    assert [r.decision.id for r in second.value.records] == ["keep-A", "isomers-A"]
    assert [r.decision.id for r in second.value.missing] == ["isomers-A"]


def test_migrate_to_same_major_is_noop(toy_majors):
    data = _RootB(schema_version="0.2.0b", species=["A"])
    assert migrate(data, toy_majors[1], toy_majors[1], {}) is data


def test_migrate_rejects_downgrade(toy_majors):
    with pytest.raises(MigrationError, match="older major"):
        migrate(_RootC(schema_version="1.0"), toy_majors[2], toy_majors[0], {})


def test_migrate_requires_registered_step(toy_majors):
    a, b = (
        MajorVersion("0.1", 0, lambda: _RootA),
        MajorVersion("0.2", 0, lambda: _RootB),
    )
    with pytest.raises(MigrationError, match="No migration step 0.1 -> 0.2"):
        migrate(_RootA(schema_version="0.1.0b"), a, b, {}, majors=(a, b))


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
    minimal = (_EXAMPLES_DIR / "minimal.yaml").read_text()
    file = _write(tmp_path / "f.yaml", minimal.replace("0.1.0b0", "0.1.7b"))
    result = _runner().invoke(rmmd, ["validate", str(file)])
    assert result.exit_code == 0, result.output
    assert "Upgrading rmmd may fix" in result.stderr

    file = _write(
        tmp_path / "g.yaml", minimal.replace("0.1.0b0", "0.1.7b") + "\nnew: 1\n"
    )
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

    # first step: decisions file is created next to the input
    result = _runner().invoke(rmmd, args)
    assert result.exit_code == 3, result.output
    assert f"--decisions {decisions}" in result.stderr
    assert not output.exists()
    text = decisions.read_text()
    assert "# Keep A?" in text and "allowed values: y|yes|true, n|no|false" in text

    # without --decisions, the existing file is not overwritten
    result = _runner().invoke(rmmd, args)
    assert result.exit_code == 1
    assert "already exists" in result.stderr

    # second step: answers of the first step are kept
    args += ["--decisions", str(decisions)]
    decisions.write_text(text.replace('"TODO"', "yes", 1).replace('"TODO"', "no", 1))
    result = _runner().invoke(rmmd, args)
    assert result.exit_code == 3, result.output
    assert read_decisions_file(decisions) == {
        "0.1 -> 0.2": {"keep-A": True, "keep-B": False},
        "0.2 -> 1": {"isomers-A": "TODO"},
    }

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
        'decisions:\n  "0.2 -> 1":\n    isomers-A:\n      decision: 5\n',
    )
    result = _runner().invoke(
        rmmd, ["migrate", str(file), "--decisions", str(decisions)]
    )
    assert result.exit_code == 1
    assert "Invalid answer 5 for decision 'isomers-A'" in result.stderr


def test_cli_migrate_within_major_bumps_minor(tmp_path, toy_majors):
    file = _write(tmp_path / "f.yaml", "schema_version: 0.2.0b0\nspecies: [A]\n")
    result = _runner().invoke(rmmd, ["migrate", str(file), "--to", "0.2"])
    assert result.exit_code == 0, result.output
    assert yaml.safe_load(result.stdout) == {
        "schema_version": "0.2.1b",
        "species": ["A"],
    }
