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

## Changelog

We use [towncrier](https://towncrier.readthedocs.io/) to collect changes to the schema and the Python package.
**If your pull request changes anything in `src/rmmd/`, add a fragment file to `changes/`**, even for a typo in a docstring:
- a `schema-*` fragment for changes in `src/rmmd/schema/`,
- a `package-*` fragment for changes anywhere else in `src/rmmd/` (Python API, command line interface, ...).

A pull request that changes both needs both, e.g. `123.schema-minor.md` and `123.package-feature.md`.
The *changelog* check on GitHub fails if a fragment is missing.
Changes to tests, documentation or CI alone do not need a fragment.
Fragments are named `<PR number>.<type>.md` (or `+<short-name>.<type>.md` if you do not have a PR number yet) and contain one or a few sentences for users, e.g.:
```
towncrier create 123.schema-minor.md --content "Add optional field \`foo\` to species."
```

| Type                | Use when                                                                                                     | Examples |
| ------------------- | ------------------------------------------------------------------------------------------------------------ | -------- |
| `schema-major`      | Some existing valid file becomes invalid, or its meaning changes (only on the branch of the next major, see [Branching](#branching)). Also breaks the package (no extra `package-breaking` fragment needed) | Removing a field. Changing a unit, also if only the docstring changes. |
| `schema-minor`      | Every existing file stays valid and means the same, but new files become valid                               | Adding an optional field. Adding an enum value. |
| `schema-equivalent` | Exactly the same files are valid and they mean the same                                                       | Fixing a typo in a docstring. Refactoring. |
| `package-breaking`  | Code using the package or scripts calling the command line interface may break                               | Removing or renaming a function, module or class. Changing a CLI option. |
| `package-feature`   | Something new that does not break existing code                                                              | Adding a function, a CLI command or a migration step. |
| `package-fix`       | Something did not work as intended                                                                           | Fixing a crash in `rmmd migrate`. |
| `package-internal`  | Nothing changes for users of the package                                                                     | Refactoring. Improving an internal docstring. |

Schema models are Python classes, too: renaming a class in `src/rmmd/schema/` is `schema-equivalent` (files do not change), but also `package-breaking` (imports break).
The check cannot detect this, so please add the `package-breaking` fragment yourself.

The fragment types decide the schema and package versions of the next release (see [Releases](#releases)).
If you are unsure which type applies, ask in your pull request.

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
2. Add a yaml file to `tests/rmmd/latest/`: In contrast to files in the `examples/` directory, these files can be used to test specific parts of the schema and allow testing of expected validation errors for invalid files. The test's schema part is resolved relative to the schema package given by the directory name (e.g., `metadata.Reference` → `rmmd.schema.latest.metadata.Reference`; frozen majors have their own directories, e.g., `tests/rmmd/v0_1/`). Each yaml file in this directory must include a metadata block at the beginning that describes the test and specifies, if and how validation should fail.
3. Add a [pytest `test_*.py` file](https://docs.pytest.org/en/stable/getting-started.html#create-your-first-test) in `tests/rmmd/latest/` (or in `tests/`, if it does not test the schema): These files can be used to write more complex tests that require Python code, i.e., if you want to test parts of the Python API.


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
> `0.<major>.<minor>b`,
> and frozen majors live in `schema/v0_<major>` subpackages.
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
    - The current major lives in `src/rmmd/schema/latest/`, on `main` as well as on the branch of the next major. This keeps merging `main` into that branch simple.
    - Older majors are frozen in `src/rmmd/schema/v<major>/` subpackages, e.g., `src/rmmd/schema/v1/`, upon creating the branch for the next major.
    - `rmmd.schema.latest` is part of the Python API. Hence, a schema major release is also a breaking change of the package.
    - Schema packages only import from themselves with relative imports (e.g., `from .keys import ...`), so that `latest/` can be copied to a frozen package. `tests/test_schema_imports.py` checks this.
- Schema minor mismatch:
    - If the package's schema minor is greater than or equal to a file's schema minor, the package reads the file. When writing the file, the package bumps its schema minor to the package's schema minor.
    - If the package's schema minor is smaller than a file's schema minor, reading may fail (e.g., because the file uses fields added in a later minor). Error messages then suggest upgrading the Python package, as this may already fix the issue.
- Migration:
    - Migration of files between schema majors is done by the user via the command line interface.

## Branching

- Branching follows the schema version.
- `main` is always releasable as the current major. Pull requests that only bump the schema minor version target `main`.
- The branch of the next major collects breaking schema changes. It is named after that major, e.g. `v2` (`v0_2` during the beta). We merge `main` into it often so it doesn’t drift. When the major is ready, a maintainer merges it into `main`, releases the new major version, deletes the branch, and opens the branch of the following major (e.g. `v3`) from `main` (see [Releases](#releases)).
    - There is only one such branch at a time. Its point is batching, i.e., collecting breaking changes to release only every year or so, but not every month. Pooling breaking changes also means each major needs only one migration step (`v1_to_v2`).
    - The branch name has no dots, so it never clashes with release tags (e.g. `v4.5.1`), which follow the package version, not the schema version.
- No release branches: we do not ship 1.x schema additions after 2.0 is out. With a migration tool, users can usually just upgrade. Bug fixes to the Python tooling are a separate question that follows the package’s own versioning.

```
main     ──●──●──●──●──●──●──●──●──●──── (minor PRs, releases 1.1, 1.2, 1.3 …)
            \           \        \    \
v2           ●──●──●─────●──●─────●────●──► merged into main → release 2.0, delete v2, open v3
            (breaking PRs pile up here; main merged in regularly)
```

## Releases

- Pull requests never change the schema or package version. Otherwise, parallel pull requests would conflict, and versions could be skipped or bumped twice before a release.
  Instead, they declare their impact with fragments (see [Changelog](#changelog)), which is enforced by the *changelog* check (`.github/workflows/changelog.yaml`):
    - If a file in `src/rmmd/schema/` changed, at least one `schema-*` fragment is required.
    - If a file in `src/rmmd/` outside of `src/rmmd/schema/` changed, at least one `package-*` fragment is required.
    - `schema-major` and `schema-minor` fragments are rejected if no file in `src/rmmd/schema/` changed.
    - `schema-major` fragments are rejected in pull requests into `main`, unless they come from the branch of the next major (any branch named `v<digits/underscores>`, e.g. `v2` or `v0_2`).
    - Release pull requests (which change `CHANGELOG.md`) are not checked.
- At release time, the maintainer
    1. bumps the schema minor by one if `changes/` contains at least one `schema-minor` fragment (independent of how many there are). `schema-equivalent` fragments do not bump the version.
        The latest schema minor of each major is defined in `MAJORS` in `src/rmmd/versioning/versions.py`.
    2. bumps the package version according to the highest-ranking fragment type in `changes/`. `package-internal` fragments do not bump the version.

        | Fragment types                                     | Package version bump               |
        | -------------------------------------------------- | ---------------------------------- |
        | `package-breaking`, `schema-major`                 | major (minor while the package is < 1.0) |
        | `package-feature`, `schema-minor`                  | minor                              |
        | `package-fix`                                      | patch                              |

        A schema major breaks `rmmd.schema.latest`, a schema minor adds to it.
        The package version and the schema version are independent, e.g. a `package-fix` release does not change the schema version.
    3. runs `towncrier build --version <package version>`, which writes the fragments to `CHANGELOG.md` and deletes them.
- `schema-major` fragments are collected on the branch of the next major. Releasing a new major (merging that branch into `main`) starts the new major at minor 0.

### Freezing a major

When creating the branch for the next major, you need to freeze the old major.
The migration step to the next major needs the schema of the old major, so the old major is frozen on the branch of the next major. For example, for the branch `v0_2`:

1. Copy the old major from `main` (run from the repository root):
    ```
    rm -rf src/rmmd/schema/v0_1 tests/rmmd/v0_1
    mkdir src/rmmd/schema/v0_1 tests/rmmd/v0_1
    git archive main:src/rmmd/schema/latest | tar -x -C src/rmmd/schema/v0_1
    git archive main:tests/rmmd/latest | tar -x -C tests/rmmd/v0_1
    ```
    Python tests in `tests/rmmd/v0_1/` still import `rmmd.schema.latest`: replace it by `rmmd.schema.v0_1`.
2. In `MAJORS` in `src/rmmd/versioning/versions.py`, let the old major point to the frozen package and add the new major, e.g., `Major("0.1.3b", "rmmd.schema.v0_1"), Major("0.2.0b", "rmmd.schema.latest")`.
3. Change the pattern of `schema_version` in `src/rmmd/schema/latest/root.py` to the new major.
4. Add the migration step, e.g., `src/rmmd/versioning/v0_1_to_v0_2.py` (see the docstring of `src/rmmd/versioning/migration.py`). The previous step, if any (e.g., `v1_to_v2.py` when freezing `v2`), imports `rmmd.schema.latest`: replace it by the frozen package.

Do this when opening the branch, and repeat step 1 (and the version in step 2) after each merge of `main` into the branch, so that the frozen major matches the last minor released on `main`.
