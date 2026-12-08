# Test cases of migration steps

Each migration step `src/rmmd/versioning/v<old>_to_v<new>.py` has its test cases in a directory `v<old>_to_v<new>/` here, e.g., `v0_1_to_v0_2/`:

- `<case>.yaml`: input file in the latest minor of the old major
- `<case>.decisions.yaml`: answers to the questions of the step (optional, same format as the decisions file written by `rmmd migrate`)
- `<case>.expected.yaml`: expected output in the first minor of the new major (e.g. `schema_version: '2.0'`; quote it, since YAML reads `2.0` as a number)

They are run by `tests/test_migration_steps.py`. Only the step itself is run, so the test cases of a step never change when later majors are added.
See "Migration steps" in [CONTRIBUTING.md](../../CONTRIBUTING.md).
