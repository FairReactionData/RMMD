from pathlib import Path
from typing import Any, Literal


from .helpers import ExpectedError, assert_model_validation_errors
import yaml
import pytest
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

import importlib

_HERE = Path(__file__).parent.resolve()
"""directory of this file"""
_TEST_CASE_DIR = _HERE / "rmmd"


class TestMetadata(BaseModel):
    """specification of the metadata block of the test cases"""

    __test__ = False  # tells pytest that this class does not contain tests

    model_config = {"extra": "forbid"}

    failures: list[ExpectedError] = Field(default_factory=list)
    """each item is an expected validation error, given as tuple of a string representing the location of the error and a message."""
    description: str | None = None
    schema_part: str = "root.Root"  # complete schema by default
    test_type: Literal["direct", "multiple"] = "direct"
    """tells the test code to either validate directly against the schema_part
    or to create a new schema that is a list of schema_part and validate
    against that.
    """
    relative_path: Path
    """path to the example file relative to the test case directory"""


###############################################################################
# test case collection
###############################################################################


def _list_test_files():
    example_files = []
    for path in _TEST_CASE_DIR.rglob("test_*.yaml"):
        if path.is_file():
            example_files.append(path)
    return example_files


_test_cases = {  # will be filled later
    "argvalues": [],  # test data + schema
    "ids": [],  # test names
}

_errors_during_setup: list[tuple[str, str]] = []
"""list of files that could not be loaded"""


def _import_model(name: str, version: str) -> type[BaseModel]:
    """Get a model by its name

    :param name: dotted path relative to the schema version package, e.g.
        ``metadata.Reference``
    :param version: name of the schema version package, e.g. ``latest`` or ``v0_1``
    """
    parts = name.split(".")
    class_name = parts[-1]
    module_name = ".".join(["rmmd", "schema", version] + parts[:-1])

    module = importlib.import_module(module_name)
    model = getattr(module, class_name)

    return model


def _load_test_cases():
    """fills the global variable _test_cases with the test data from the files
    in the _TEST_CASE_DIR directory
    """
    global _test_cases

    example_files = _list_test_files()

    for file in example_files:
        try:
            with open(file, "rb") as f:
                content = yaml.safe_load_all(f)
                # convert generator to list
                content = [block for block in content]

        except (yaml.YAMLError, OSError) as err:
            _errors_during_setup.append((file, f"Could not read file: {err}"))
            continue

        match len(content):
            case 0:
                _errors_during_setup.append(
                    (
                        file,
                        "File is empty or only contains comments. "
                        "Expected two blocks: metadata and data.",
                    )
                )
                continue
            case 1:
                _errors_during_setup.append(
                    (
                        file,
                        "File contains only one block, expected two: "
                        "metadata and data.",
                    )
                )
                continue
            case 2:
                pass
            case _:
                _errors_during_setup.append(
                    (
                        file,
                        "File contains more than two blocks, expected two: "
                        "metadata and data.",
                    )
                )

        try:
            metadata = TestMetadata(
                **content[0], relative_path=file.relative_to(_TEST_CASE_DIR)
            )
        except ValidationError as err:
            _errors_during_setup.append((file, f"Metadata block is invalid: {err}"))
            continue
        data = content[1]

        try:
            # test cases are grouped by schema version: rmmd/<version>/...
            version = metadata.relative_path.parts[0]
            model = _import_model(metadata.schema_part, version)
        except (ImportError, AttributeError) as err:
            _errors_during_setup.append(
                (file, f"Could not import model {metadata.schema_part}: {err}")
            )
            continue

        if metadata.test_type == "multiple":
            model = TypeAdapter(list[model])
            # TypeAdapter does not have a model_validate method which is called
            # by the tests. Its validate_python behaves similar
            model.model_validate = model.validate_python

        id = f"{metadata.relative_path}"

        _test_cases["argvalues"].append((data, model, metadata.failures))
        _test_cases["ids"].append(id)


_load_test_cases()

###############################################################################
# tests
###############################################################################


def test_test_setup():
    """Test that the setup was successful and all examples were loaded"""

    if _errors_during_setup:
        msg = "\n".join(
            [f"Error loading {file}: {error}" for file, error in _errors_during_setup]
        )
        raise RuntimeError(f"Errors during setup:\n{msg}")


@pytest.mark.parametrize("data, schema, expected_errors", **_test_cases)  # type: ignore
def test_model_validation(data: Any, schema: type[BaseModel], expected_errors):
    """Test that invalid examples raise the expected validation errors"""
    assert_model_validation_errors(
        model=schema,
        data=data,
        expected_errors=expected_errors,
    )
