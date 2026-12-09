"""Shared fixtures: toy schema majors for tests of versioning, migration and the CLI."""

import sys
from types import ModuleType
from typing import Annotated, Any

import pytest
from pydantic import BaseModel, ConfigDict, Field

from rmmd.versioning import versions
from rmmd.versioning.migration import Decisions, Question, step_module
from rmmd.versioning.versions import Major


##############################################################################
# Toy schema majors: 0.97 -> 0.98 -> 99
##############################################################################


class _RootA(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Annotated[str, Field(pattern=r"^0\.97\.\d+b0?$")] = "0.97.0b"
    species: list[str] = []


class _RootB(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Annotated[str, Field(pattern=r"^0\.98\.\d+b0?$")] = "0.98.1b"
    species: list[str] = []


class _RootC(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Annotated[str, Field(pattern=r"^99\.\d+$")] = "99.0"
    species: dict[str, int] = {}


class _RootCPending(_RootC):
    """_RootC before its release: the structure is new, the version is still old"""

    schema_version: Annotated[str, Field(pattern=r"^0\.98\.\d+b0?$")] = "0.98.1b"


class _RootC3(_RootC):
    """a later minor of the major of _RootC"""

    schema_version: Annotated[str, Field(pattern=r"^99\.\d+$")] = "99.3"


def _a_to_b(content: dict[str, Any], decisions: Decisions) -> dict[str, Any]:
    """Species are only kept if the user wants to keep them."""
    species = content.get("species", [])
    keep = decisions.ask_all(
        [Question(f"keep-{name}", f"Keep {name}?", ["yes", "no"]) for name in species]
    )
    content["species"] = [name for name, a in zip(species, keep) if a == "yes"]
    return content


def _b_to_c(content: dict[str, Any], decisions: Decisions) -> dict[str, Any]:
    """Each species gets a number of isomers chosen by the user, if it has any."""
    species = content.get("species", [])
    has_isomers = decisions.ask_all(
        [Question(f"has-isomers-{name}", "Isomers?", ["yes", "no"]) for name in species]
    )
    # follow-up question
    with_isomers = [n for n, a in zip(species, has_isomers) if a == "yes"]
    isomers = decisions.ask_all(
        [
            Question(f"isomers-{name}", "How many\nisomers?", ["2", "3"])
            for name in with_isomers
        ]
    )
    content["species"] = dict.fromkeys(species, 1) | dict(
        zip(with_isomers, map(int, isomers))
    )
    return content


def _module(name: str, **attributes) -> ModuleType:
    module = ModuleType(name)
    module.__dict__.update(attributes)
    return module


@pytest.fixture
def toy_majors(monkeypatch):
    """Replace the supported schema majors and migration steps by toys."""
    roots = {"toy_a": _RootA, "toy_b": _RootB, "toy_c": _RootC, "toy_c3": _RootC3,
             "toy_c_pending": _RootCPending}  # fmt: skip
    for package, root in roots.items():
        monkeypatch.setitem(sys.modules, f"{package}.root", _module("root", Root=root))
    majors = (Major("toy_a"), Major("toy_b"), Major("toy_c"))
    for old, new, step in [(*majors[:2], _a_to_b), (*majors[1:], _b_to_c)]:
        monkeypatch.setitem(
            sys.modules, step_module(old.name, new.name), _module("s", migrate=step)
        )
    monkeypatch.setattr(versions, "MAJORS", majors)
    return majors
