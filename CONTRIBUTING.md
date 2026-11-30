# Contributing Guidelines

Thank you for taking the time to contribute to this project.

## Tell Us About Your Data, Report Bugs & Request Features

If you encounter any issues or have suggestions for new features, please create an issue:

- Clearly describe the bug or feature request.
- Check if the issue has already been reported or requested before submitting a new one.

## Code Contribution & Review Process

Issues marked as `help-wanted` are open for contribution.
Please let us know, if you are interested in working on an issue so that we can coordinate the work.

> [!NOTE]
> Details regarding decision-making and review processes are still to be determined. We encourage open discussions around design choices.


## Linting & Formatting

Linting and formatting is done with [ruff](https://docs.astral.sh/ruff/) using [pre-commit](https://pre-commit.com/) hooks.
This will auto-format your code to adhere to a consistent standard, so that you do not
have to think much about things like whitespace and line length.
If you have the `dev` dependencies installed, you can run these pre-commit hooks as follows.
```
pre-commit run --all-files
```
If you are using the Pixi environment, you can also do `pixi run -e dev lint` (or just `pixi run lint` inside the dev environment).

Since the format check also auto-formats your code, you should see a green check mark
for the format if you run it a second time.

These hooks are also run with GitHub Actions, so make sure they pass locally before submitting a PR.

## Testing & Examples

We are using [pytest](https://docs.pytest.org/en/7.4.x/) to test the schema and API.
Simply run `pytest` in the root directory to run all tests.
Tests are also run automatically on GitHub Actions for each pull request.

There are three ways to add tests:

1. Create an `examples/` file: All files in the `examples/` directory are automatically tested against the schema. You can add new examples to this directory to test your changes.
2. Add a yaml file to `tests/rmmd/<schema version>/` (e.g., `tests/rmmd/v0_1/`): In contrast to files in the `examples/` directory, these files can be used to test specific parts of the schema and allow testing of expected validation errors for invalid files. The test's schema part is resolved relative to the schema version package given by the directory name (e.g., `metadata.Reference` → `rmmd.schema.v0_1.metadata.Reference`). Each yaml file in this directory must include a metadata block at the beginning that describes the test and specifies, if and how validation should fail.
3. Add a [pytest `test_*.py` file](https://docs.pytest.org/en/stable/getting-started.html#create-your-first-test) in `tests/rmmd/<schema version>/`: These files can be used to write more complex tests that require Python code, i.e., if you want to test parts of the Python API.


> [!TIP]
> It may be easier to start with test/example files first to understand how the schema will be used before writing the Pydantic model.

## Conventions

### General Guidelines

- Use [Sphinx-style](https://sphinx-rtd-tutorial.readthedocs.io/en/latest/docstrings.html) docstrings for all public methods and classes.
- Other specific standards for this project will be spelled out in this document.
- Otherwise, please rely on the `pre-commit` formatting and linting hooks described
above. The [Ruff](https://docs.astral.sh/ruff/) format imposed by these hooks is broadly
consistent with the [PEP8 Style Guide](https://peps.python.org/pep-0008/), which may be
worth consulting if you are new to Python.

### Units

*These rules will change with #37*

The schema models both molecular and macroscopic quantities, so be cautious about units:
- Document units in square brackets within the docstring of a field.
- **Molecular quantities** should use these units:

    | Quantity    | Unit        |
    |-------------|-------------|
    | length      | Ångström    |
    | temperature  | Kelvin      |
    | mass        | a.m.u.     |
    | energy      | Hartree     |
    | time        | femtosecond  |
    | charge      | electron charge (proton: +1) |

> [!NOTE]
> While these units are commonly used in quantum chemistry software inputs/outputs, they do not form a consistent system of units!

- Modules dealing with **macroscopic thermodynamics** (thermochemistry, etc.) should adhere strictly to **SI units**.

### Naming Conventions

- Field names for (literature) references: References for related literature that describes the data (e.g., associated papers) should be called `references` whereas references that give the source for some data should be called `sources`. Both have type `list[CitationKey]`
- Base model names intended not for direct use should start with an underscore and end with `Base`, e.g., `_ThermoPropertyBase`.
- ...

## Design Principles

Here are some guiding principles for design:

- Prefer using `Literal["unknown"]` and `Literal["not-needed"]` over `None` to minimize ambiguity.
- Steer clear of hierarchical structures for models that may be related in a many-to-many relation to other models. Instead:
    1. Define a key for identifying a specific instance of the model in a dataset (e.g., `SpeciesName = Annotated[str, Field(pattern="^[a-zA-Z][a-zA-Z0-9-+*()]*$")]`).
    2. The base schema should get a dictionary of all such objects (e.g., `species: dict[SpeciesName, Species]`)
    3. Whenever another object is connected to your object use the key instead of the object itself (e.g., `reactants: list[SpeciesName]` not ~~`reactants: list[Species]`~~)
- When a model X only has a single one-to-one or one-to-many relationship to another model Y, they may be nested hierarchically, i.e., a field of Y has type X (without using keys).
- Favor the [annotated pattern](https://docs.pydantic.dev/latest/concepts/fields/#the-annotated-pattern) over `f: <type> = pydantic.Field(...)`.
- Add comments on your design decisions — describe **why** something was done **rather than** just **what** was done.
- Define units precisely for numerical values; avoid leaving unit choice up to users/data suppliers (e.g., do not add a unit field next to a value field).
- We use `extra=forbid` to avoid typos and users defining their own fields which could lead to issues between minor versions.

# Branching & Versioning

> [!NOTE]
> **prerelease**: The section below describes the planned pattern after the first release.
> During the beta phase (version < 1.0), schema versions follow the pattern
> `0.<major>.<minor>b`
> and live in `schema/v0_<major>` subpackages.
> We may remove the `schema/v0_*` subpackages after releasing 1.0.

- The following pattern mainly aims to keep maintenance effort low.
- There are two versions: the schema version (`schema_version`) and the Python package version.
    - The schema version follows `<schema major>.<schema minor>` (no patch/revision).
    - The package version follows [Python's packaging specification for version specifiers](https://packaging.python.org/en/latest/specifications/version-specifiers/#version-specifiers), e.g., `4.5.1`.
- Changes between schema minor versions are backward compatible
    - "backward compatible" here means that a 1.4 reader handles 1.3 files, but a 1.3 reader may reject a 1.4 file because we use `extra="forbid"`

    | Bump      | When                                                             | Examples                                                                                                                                                                                                                                          |
    | --------- | ---------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | **schema major** | Some existing valid file becomes invalid, or its meaning changes | Removing or renaming a field. Changing units or semantics with no structural change. Changing a type. Making an optional field required. Tightening a constraint (narrower range, enum value removed). Changing a default. Restructuring nesting. |
    | **schema minor** | Every old file still validates and means the same                | Adding an optional field. Adding a new type. Adding an enum value. Loosening a constraint. Deprecating a field without removing it.                                                                                                               |
- The Python package contains only the latest schema minor for each schema major.
- Schema minor mismatch:
    - If the package's schema minor is greater than or equal to a file's schema minor, the package reads the file. When writing the file, the package bumps its schema minor to the package's schema minor.
    - If the package's schema minor is smaller than a file's schema minor, reading may fail (e.g., because the file uses fields added in a later minor). Error messages then suggest upgrading the Python package, as this may already fix the issue.
- Migration:
    - Migration of files between schema majors is done by the user via the command line interface.

## Branching

- Branching follows the schema version.
- `main` is always releasable as the current major. Pull requests that only bump the schema minor version target `main`.
- `next` collects breaking schema changes. We merge `main` into it often so it doesn’t drift. When the major is ready, a maintainer merges `next` into `main` and releases the next major version.
    - The point of `next` is batching. Users can live with a schema major every year or two, but not one every month. Pooling breaking changes also means each major needs only one migration step (`v1_to_v2`).
    - Tests will be moved to the next major and the old major X (at its last minor X.Y) remains frozen in `src/rmmd/schema/vX`.
- No release branches: we do not ship 1.x schema additions after 2.0 is out. With a migration tool, users can usually just upgrade. Bug fixes to the Python tooling are a separate question that follows the package’s own versioning.

```
main     ──●──●──●──●──●──●──●──●──●──── (minor PRs, releases 1.1, 1.2, 1.3 …)
            \           \        \    \
next         ●──●──●─────●──●─────●────●──► merged into main → release 2.0
            (breaking PRs pile up here; main merged in regularly)
```
