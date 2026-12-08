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
| `schema-major`      | Some existing valid file becomes invalid, or its meaning changes. Needs a [migration step](#migration-steps). Also breaks the package (no extra `package-breaking` fragment needed) | Removing or renaming a field. Changing a type or a default. Making an optional field required. Tightening a constraint. Changing a unit or the meaning of a field, also if only the docstring changes. |
| `schema-minor`      | Every existing file stays valid and means the same, but new files become valid                               | Adding an optional field, a type or an enum value. Loosening a constraint. Deprecating a field without removing it. |
| `schema-equivalent` | Exactly the same files are valid and they mean the same                                                       | Fixing a typo in a docstring. Refactoring. |
| `package-breaking`  | Code using the package or scripts calling the command line interface may break                               | Removing or renaming a function, module or class. Changing a CLI option. |
| `package-feature`   | Something new that does not break existing code                                                              | Adding a function, a CLI command or a migration step. |
| `package-fix`       | Something did not work as intended                                                                           | Fixing a crash in `rmmd migrate`. |
| `package-internal`  | Nothing changes for users of the package                                                                     | Refactoring. Improving an internal docstring. |

Schema models are Python classes, too: renaming a class in `src/rmmd/schema/latest/` is `schema-equivalent` (files do not change), but also `package-breaking` (imports break).
The check cannot detect this, so please add the `package-breaking` fragment yourself.

The fragment types decide the schema and package versions of the next release (see [Releases](#releases)).
If you are unsure which type applies, ask in your pull request.

The *changelog* check (`.github/workflows/changelog.yaml`) fails if
- a file in `src/rmmd/schema/latest/` changed, but no `schema-*` fragment was added,
- another file in `src/rmmd/` changed, but no `package-*` fragment was added,
- a `schema-major` or `schema-minor` fragment was added, but no file in `src/rmmd/schema/latest/` changed, or
- a fragment has an unknown type.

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

## Versioning

There are two independent versions, which are only changed by [releases](#releases):
- The **schema version** (`schema_version` in RMMD files) is `<major>.<minor>`, e.g., `1.3` (no patch). During the beta phase (before 1.0), it is `0.<major>.<minor>b`, e.g., `0.2.1b`. A new minor is backward compatible: a 1.4 reader handles 1.3 files, but a 1.3 reader may reject a 1.4 file because we use `extra="forbid"`. Files of older majors are migrated with `rmmd migrate`, one major at a time; migrating a file also sets its minor to the latest one.
- The **package version** follows [semantic versioning](https://semver.org/), e.g., `4.5.1` (before 1.0: `0.<major>.<minor>`). It is not stored in the repository, but derived from git tags when the package is built ([hatch-vcs](https://github.com/ofek/hatch-vcs)): a build of the release tag `v4.5.1` is `4.5.1`, a build of a later commit is a development version such as `4.5.2.dev3+g1a2b3c4`. An editable install keeps the version it was installed with until it is reinstalled.

The Python package contains the latest minor of each schema major:
- The current major lives in `src/rmmd/schema/latest/`. It is part of the Python API, so a new schema major is also a breaking change of the package.
- Older majors are frozen copies in private subpackages `src/rmmd/schema/_v<major>/` (beta: `_v0_<major>`), created by the release pipeline (see [Releases](#releases)). They are only used to validate and migrate old files, have no tests of their own and are excluded from linting. They are not changed, except to keep them working with new versions of their dependencies (e.g. Pydantic). If that becomes too much effort, a frozen major can be dropped (users can migrate with an older version of rmmd) or replaced by a JSON Schema, without changing any migration step. To work with an old file in Python, migrate it with `rmmd.versioning.migrate` and validate the result with `rmmd.schema.latest.root.Root`.
- Schema packages only import from themselves with relative imports (e.g., `from .keys import ...`), so that `latest/` can be copied. `tests/test_schema_imports.py` checks this.
- The schema version of a package is the default of `schema_version` in its `root.py`. `MAJORS` in `src/rmmd/versioning/versions.py` finds the supported majors by looking for the schema packages.

### Branching

- All pull requests target `main`, including breaking schema changes. Breaking changes are batched by releasing rarely: once a `schema-major` fragment is on `main`, the next release is a new schema major.
- Between the first breaking pull request and the release, `main` is in a *pending* state: `src/rmmd/schema/latest/` has the new structure, but still the version of the old major (also in `examples/`). The release pull request sets the new version. If a fix is urgent in this state, release the new major early.

### Migration steps

Every breaking schema change needs to be migrated:

1. The first breaking pull request after a release adds the migration step to the next major, e.g., `src/rmmd/versioning/v1_to_v2.py` (beta: `v0_1_to_v0_2.py`). Later breaking pull requests extend it. The docstring of `src/rmmd/versioning/migration.py` explains how steps work and contains a template.
2. Add test cases to `tests/migration/v1_to_v2/` (see `tests/migration/README.md`). Inputs are files of the last release, e.g., `git show v<last release>:examples/minimal.yaml`.
3. Update `examples/` to the new structure (keep their `schema_version`; the release pull request bumps it).

The tests check that a migration step exists if `changes/` contains a `schema-major` fragment and that each step has test cases.
In the pending state, the input of a test case cannot be validated against the old schema yet; this happens in the release pull request.

### Releases

Pull requests never change the schema or package version. Otherwise, parallel pull requests would conflict, and versions could be skipped or bumped twice. Instead, the [fragments](#changelog) of all pull requests since the last release decide the versions:

1. A maintainer clicks *Run workflow* of the *release* workflow in the *Actions* tab on GitHub (`.github/workflows/release.yaml`, only on `main`). It runs `tools/release.py prepare`, which
    1. bumps the schema version: a new major (minor 0) if `changes/` contains at least one `schema-major` fragment, else the next minor if it contains at least one `schema-minor` fragment.
       For a new major, it freezes the old major, i.e., copies `src/rmmd/schema/latest/` of the last release (tag `v<package version>`) to `src/rmmd/schema/_v<old major>/`, and sets `schema_version` in `examples/`.
    2. computes the package version from the tag of the last release and the highest-ranking fragment type:

        | Fragment types                     | Package version bump                     |
        | ---------------------------------- | ---------------------------------------- |
        | `package-breaking`, `schema-major` | major (minor while the package is < 1.0) |
        | `package-feature`, `schema-minor`  | minor                                    |
        | `package-fix`                      | patch                                    |

    3. runs `towncrier build`, which writes the fragments to `CHANGELOG.md` and deletes them.

    Both versions can be overridden when starting the workflow, e.g., to leave the beta phase (schema `1.0`, package `1.0.0`). The first release needs an explicit package version. Leaving the beta is a new schema major, so it needs a migration step `v0_<major>_to_v1.py`, even if it only returns its input.
    The workflow runs the tests and opens a release pull request from the branch `release/v<package version>`.
2. A maintainer checks the release pull request (`CHANGELOG.md`, versions, the frozen copy for a new major) and merges it. Do not rename its branch, and do not merge other pull requests while it is open: they would be released without a changelog entry (the workflow then refuses to publish, and you have to start it again with a newer package version).
3. Merging tags the merge commit with `v<package version>` (taken from the branch name) and creates a GitHub release.

The workflow needs *Allow GitHub Actions to create and approve pull requests* in *Settings → Actions → General* of the repository.

GitHub does not start workflows for events caused by the workflow token (`GITHUB_TOKEN`), to prevent workflows from triggering each other endlessly. So the usual checks (tests, linting, changelog) do not run on the release pull request; the release workflow runs the tests itself. If these checks are *required* in the branch protection rules, GitHub waits for them forever and the release pull request cannot be merged. Then either
- close and reopen the release pull request (this event is caused by you, so the checks run),
- push an empty commit to the release branch (`git commit --allow-empty`), or
- let the workflow use a token of a [GitHub App](https://github.com/actions/create-github-app-token) or a personal access token stored as a repository secret (pass it as `token` to `peter-evans/create-pull-request`). Then the checks run automatically, but the token has to be maintained.

The same applies to the tag and the release: they do not trigger other workflows, so future publishing steps (e.g. to PyPI) have to be added to the `publish` job of the release workflow.
