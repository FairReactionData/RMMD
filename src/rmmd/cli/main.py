"""Command-line interface."""

import shlex
from pathlib import Path
from typing import Any

import click
import yaml
from pydantic import ValidationError

import rmmd as rmmd_package
from rmmd.versioning import versions
from rmmd.versioning.migration import (
    DecisionError,
    Decisions,
    DecisionsRequired,
    MigrationError,
    format_decisions,
    migrate,
    read_decisions,
)
from rmmd.versioning.versions import (
    Major,
    SchemaVersionError,
    find_major,
    newer_minor_note,
    read_version,
)

EXIT_DECISIONS_REQUIRED = 3
"""exit code of ``rmmd migrate`` if the user has to make decisions"""


@click.group()
def rmmd():
    """RMMD CLI main function."""
    if ".dev" in rmmd_package.__version__:
        click.echo(
            f"Warning: rmmd {rmmd_package.__version__} is a development version. Its "
            "schema may contain changes that are not reflected in its schema version.",
            err=True,
        )


##############################################################################
# Helpers
##############################################################################


def _load(file: Path) -> tuple[dict[str, Any], str, Major]:
    """Read and validate an RMMD file against the schema major of its version.

    :return: content of the file, its schema version and its major
    :raises click.ClickException: if the file cannot be read, its version is not
        supported, or it is invalid
    """
    try:
        with open(file, encoding="utf-8") as f:
            content: Any = yaml.safe_load(f)
    except (OSError, yaml.YAMLError) as err:
        raise click.ClickException(f"Could not read {file}: {err}") from err

    try:
        version = read_version(content)
        major = find_major(version)
    except SchemaVersionError as err:
        raise click.ClickException(f"{file}: {err}") from err

    try:
        major.root.model_validate(content)
    except ValidationError as err:
        msg = f"{file} is not valid for schema version {version}:\n{err}"
        if note := newer_minor_note(version, major):
            msg += f"\n\nNote: {note}"
        raise click.ClickException(msg) from err

    return content, version, major


##############################################################################
# Commands
##############################################################################


@rmmd.command("validate")
@click.argument(
    "model_file", type=click.Path(exists=True, dir_okay=False, path_type=Path)
)
def validate(model_file: Path):
    """Validate MODEL_FILE against the RMMD schema.

    The schema version is chosen based on the schema_version field of MODEL_FILE.
    """
    _, version, major = _load(model_file)

    click.echo(f"Validation succeeded (schema version {version}).")
    if note := newer_minor_note(version, major):
        click.echo(f"Note: {note}", err=True)
    latest = versions.MAJORS[-1]
    if major != latest:
        click.echo(
            f"Note: schema major {major.name} is outdated. Use `rmmd migrate` to "
            f"migrate the file to schema version {latest.version}.",
            err=True,
        )


@rmmd.command("migrate")
@click.argument(
    "model_file", type=click.Path(exists=True, dir_okay=False, path_type=Path)
)
@click.option(
    "-o",
    "--output",
    type=click.Path(dir_okay=False, path_type=Path),
    help="File to write the migrated data to (may be MODEL_FILE). [default: stdout]",
)
@click.option(
    "--decisions",
    "decisions_file",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Decisions file with answers to questions of the migration. "
    "[default: MODEL_FILE with suffix .decisions.yaml]",
)
def migrate_command(model_file: Path, output: Path | None, decisions_file: Path | None):
    """Migrate MODEL_FILE to the latest schema version.

    Majors are migrated one step at a time (e.g., 1 -> 2 -> 3). Comments and
    formatting of MODEL_FILE are not preserved.

    Some steps ask questions that cannot be decided automatically. If they are not
    answered yet, nothing is migrated. Instead, rmmd writes the questions to the
    decisions file and exits with code 3. Replace each TODO in that file and rerun
    the command. Later steps may add more questions to the file.

    \b
    Exit codes:
      0  migration succeeded
      1  error, e.g., invalid MODEL_FILE or decisions file
      3  decisions required
    """
    content, version, source = _load(model_file)
    if note := newer_minor_note(version, source):
        # the file may contain data that this version of rmmd cannot represent
        raise click.ClickException(f"Cannot migrate {model_file}. {note}")
    if versions.version_key(version) == versions.version_key(
        versions.MAJORS[-1].version
    ):
        # output the file unchanged instead of dumping it, which would drop comments
        text = model_file.read_text(encoding="utf-8")
        if output is None:
            click.echo(text, nl=False)
        elif not (output.exists() and output.samefile(model_file)):
            output.write_text(text, encoding="utf-8")
        click.echo(f"{model_file} uses the latest schema version {version}.", err=True)
        return

    if decisions_file is None:
        decisions_file = model_file.with_name(f"{model_file.stem}.decisions.yaml")
    decisions = Decisions()
    try:
        if decisions_file.exists():
            decisions.answers = read_decisions(decisions_file)
        migrated = migrate(content, decisions)
    except DecisionsRequired as err:
        command = [
            "rmmd",
            "migrate",
            str(model_file),
            "--decisions",
            str(decisions_file),
        ]
        if output is not None:
            command += ["--output", str(output)]
        rerun = shlex.join(command)
        header = (
            f"Decisions for migrating {model_file} from schema version {version}.\n"
            f"Replace each TODO by one of the allowed values, then rerun:\n  {rerun}"
        )
        questions = list(decisions.questions.values())
        decisions_file.write_text(format_decisions(questions, header), encoding="utf-8")
        click.echo(
            f"{err} Answer {len(decisions.missing)} question(s) in {decisions_file} "
            f"and rerun:\n  {rerun}",
            err=True,
        )
        click.get_current_context().exit(EXIT_DECISIONS_REQUIRED)
    except DecisionError as err:
        raise click.ClickException(f"{decisions_file}: {err}") from err
    except MigrationError as err:
        raise click.ClickException(str(err)) from err

    target = versions.MAJORS[-1]
    migrated_yaml = yaml.safe_dump(migrated, sort_keys=False, allow_unicode=True)
    if output is None:
        click.echo(migrated_yaml, nl=False)
    else:
        output.write_text(migrated_yaml, encoding="utf-8")
    click.echo(
        f"Migrated {model_file} from schema version {version} to {target.version}.",
        err=True,
    )
