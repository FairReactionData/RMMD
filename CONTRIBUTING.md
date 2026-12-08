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
- a `schema-*` fragment for changes in `src/rmmd/schema/latest/` (the current schema),
- a `package-*` fragment for changes anywhere else in `src/rmmd/` (Python API, command line interface, migration steps, frozen old schema majors, ...).

A pull request that changes both needs both, e.g. `123.schema-minor.md` and `123.package-feature.md`.
The *changelog* check on GitHub fails if a fragment is missing.
Changes to tests, documentation or CI alone do not need a fragment.
Fragments are named `<number>.<type>.md` and contain one or a few sentences for users, e.g.:
```
towncrier create 123.schema-minor.md --content "Add optional field \`foo\` to species."
```
For `<number>`, use
1. the number of the issue that the change addresses, so that the changelog links to the reason for the change,
2. otherwise the number of your pull request,
3. otherwise, e.g. before you open the pull request, `+<short-name>` (e.g. `+bibliography.schema-major.md`). Please rename the fragment once you know the number, but it is not checked: the changelog entry just has no link.

Several fragments of the same type for the same number get a counter, e.g. `42.package-fix.1.md` and `42.package-fix.2.md`.

| Type                | Use when                                                                                                     | Examples |
| ------------------- | ------------------------------------------------------------------------------------------------------------ | -------- |
| `schema-major`      | Some existing valid file becomes invalid, or its meaning changes. Needs a [migration step](#migration-steps). Also breaks the package (no extra `package-breaking` fragment needed) | Removing a field. Changing a unit, also if only the docstring changes. |
| `schema-minor`      | Every existing file stays valid and means the same, but new files become valid                               | Adding an optional field. Adding an enum value. |
| `schema-equivalent` | Exactly the same files are valid and they mean the same                                                       | Fixing a typo in a docstring. Refactoring. |
| `package-breaking`  | Code using the package or scripts calling the command line interface may break                               | Removing or renaming a function, module or class. Changing a CLI option. |
| `package-feature`   | Something new that does not break existing code                                                              | Adding a function, a CLI command or a migration step. |
| `package-fix`       | Something did not work as intended                                                                           | Fixing a crash in `rmmd migrate`. |
| `package-internal`  | Nothing changes for users of the package                                                                     | Refactoring. Improving an internal docstring. |

Schema models are Python classes, too: renaming a class in `src/rmmd/schema/latest/` is `schema-equivalent` (files do not change), but also `package-breaking` (imports break).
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
2. Add a yaml file to `tests/rmmd/`: In contrast to files in the `examples/` directory, these files can be used to test specific parts of the schema and allow testing of expected validation errors for invalid files. The test's schema part is resolved relative to the current schema (e.g., `metadata.Reference` → `rmmd.schema.latest.metadata.Reference`). Each yaml file in this directory must include a metadata block at the beginning that describes the test and specifies, if and how validation should fail.
3. Add a [pytest `test_*.py` file](https://docs.pytest.org/en/stable/getting-started.html#create-your-first-test) in `tests/rmmd/` (or in `tests/`, if it does not test the schema): These files can be used to write more complex tests that require Python code, i.e., if you want to test parts of the Python API.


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

# Versioning

> [!NOTE]
> **prerelease**: The section below describes the planned pattern after the first release.
> During the beta phase (version < 1.0), schema versions follow the pattern
> `0.<major>.<minor>b`,
> and frozen majors live in `schema/_v0_<major>` subpackages.
> We may remove the `schema/_v0_*` subpackages after releasing 1.0.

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
    - The current major lives in `src/rmmd/schema/latest/`. It is part of the Python API, so a schema major release is also a breaking change of the package.
    - Older majors are frozen in private subpackages `src/rmmd/schema/_v<major>/`, e.g., `src/rmmd/schema/_v1/`, by the release pipeline (see [Freezing a major](#freezing-a-major)). They are only used to validate and migrate old files, have no tests of their own and are not part of the Python API. To work with an old file in Python, migrate it with `rmmd.versioning.migrate` and validate the result with `rmmd.schema.latest.root.Root`.
    - Schema packages only import from themselves with relative imports (e.g., `from .keys import ...`), so that `latest/` can be copied to a frozen package. `tests/test_schema_imports.py` checks this.
    - The schema version is the default of `schema_version` in `root.py` of each schema package; the supported majors are found by looking for the schema packages (`MAJORS` in `src/rmmd/versioning/versions.py`).
- Schema minor mismatch:
    - If the package's schema minor is greater than or equal to a file's schema minor, the package reads the file. When migrating the file, the package bumps its schema minor to the package's schema minor.
    - If the package's schema minor is smaller than a file's schema minor, reading may fail (e.g., because the file uses fields added in a later minor). Error messages then suggest upgrading the Python package, as this may already fix the issue.
- Migration:
    - Migration of files between schema majors is done by the user via the command line interface (`rmmd migrate`), one major at a time.

## Branching

- All pull requests target `main`, including breaking schema changes.
- Breaking changes are batched by releasing rarely, not by a separate branch: once a `schema-major` fragment is on `main`, the next release is a new schema major.
- Between the first breaking pull request and the release, `main` is in a *pending* state: `src/rmmd/schema/latest/` has the new structure, but still the version of the old major (also in `examples/`). The release pull request sets the new version.
- If an urgent fix is needed while breaking changes wait on `main`, a maintainer creates a branch from the tag of the last release, applies the fix there and releases it manually. This should be rare.

## Migration steps

Every breaking schema change needs to be migrated:

1. The first breaking pull request after a release adds the migration step for the next major, e.g., `src/rmmd/versioning/v1_to_v2.py` (beta: `v0_1_to_v0_2.py`). Later breaking pull requests extend it. The docstring of `src/rmmd/versioning/migration.py` contains a template.
    - Steps convert the parsed YAML content (`dict -> dict`), not Pydantic models. The migration loop validates the input against the frozen old major and the output against the new major. This way, steps never break if a frozen major has to be dropped later (e.g., because it no longer works with a new Pydantic version).
    - If a step cannot decide something automatically, it asks the user (see `Decisions` in `migration.py`).
2. Add test cases to `tests/migration/v1_to_v2/` (see `tests/migration/README.md`): an input file of the old major (`<case>.yaml`), the expected output (`<case>.expected.yaml`, with `schema_version` of the first minor of the new major, e.g., `2.0`) and, if the step asks questions, the answers (`<case>.decisions.yaml`). Old examples make good inputs.
3. Update `examples/` to the new structure (keep their `schema_version`; the release pull request bumps it).

The tests check that a migration step exists if `changes/` contains a `schema-major` fragment and that each step has test cases. As long as the old major is the latest one (pending state), the input of a test case cannot be validated against the old schema yet. This is done in the release pull request.

## Releases

- Pull requests never change the schema or package version. Otherwise, parallel pull requests would conflict, and versions could be skipped or bumped twice before a release.
  Instead, they declare their impact with fragments (see [Changelog](#changelog)), which is enforced by the *changelog* check (`.github/workflows/changelog.yaml`):
    - If a file in `src/rmmd/schema/latest/` changed, at least one `schema-*` fragment is required.
    - If another file in `src/rmmd/` changed, at least one `package-*` fragment is required.
    - `schema-major` and `schema-minor` fragments are rejected if no file in `src/rmmd/schema/latest/` changed.
    - Release pull requests (which change `CHANGELOG.md`) are not checked.
- A maintainer starts a release with *Run workflow* of the *release* workflow in the *Actions* tab on GitHub (`.github/workflows/release.yaml`). It runs `tools/release.py prepare` (you can run it locally, too), which
    1. bumps the schema version according to the fragments in `changes/`: a new major (minor 0) if there is at least one `schema-major` fragment, else the next minor if there is at least one `schema-minor` fragment (independent of how many there are). `schema-equivalent` fragments do not bump the version.
        For a new major, it also [freezes the old major](#freezing-a-major) and sets `schema_version` in `examples/`.
    2. bumps the package version according to the highest-ranking fragment type in `changes/`. `package-internal` fragments do not bump the version.

        | Fragment types                                     | Package version bump               |
        | -------------------------------------------------- | ---------------------------------- |
        | `package-breaking`, `schema-major`                 | major (minor while the package is < 1.0) |
        | `package-feature`, `schema-minor`                  | minor                              |
        | `package-fix`                                      | patch                              |

        A schema major breaks `rmmd.schema.latest`, a schema minor adds to it.
        The package version and the schema version are independent, e.g. a `package-fix` release does not change the schema version.
    3. runs `towncrier build --version <package version>`, which writes the fragments to `CHANGELOG.md` and deletes them.

    Both versions can be overridden when starting the workflow, e.g., to leave the beta phase (schema `1.0`, package `1.0.0`).
    The workflow runs the tests and opens a release pull request.
- Merging the release pull request tags the merge commit with `v<package version>` (e.g. `v4.5.1`), creates a GitHub release, and, if the schema version changed, tags the merge commit with `schema-v<schema version>` (e.g. `schema-v1.3`). Tags are never moved.
- Pull requests opened by the workflow do not trigger other workflows, so the usual checks do not show up in the release pull request (the release workflow runs the tests itself).

### Freezing a major

The release of a new major freezes the last minor of the old major, i.e., the one tagged with the latest `schema-v<version>` tag, as `src/rmmd/schema/_v<old major>/`. `tools/release.py prepare` does this with

```
git archive schema-v<version>:src/rmmd/schema/latest | tar -x -C src/rmmd/schema/_v<old major>
```

Frozen majors are not changed afterwards, except to keep them working with new versions of their dependencies (e.g. Pydantic). They are excluded from linting and formatting. If keeping a frozen major working is too much effort, it can be dropped (users can migrate with an older version of rmmd) or replaced by a JSON Schema, without changing any migration step.
