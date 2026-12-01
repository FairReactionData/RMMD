"""Command-line interface."""

import shlex
from pathlib import Path
from typing import Any

import click
import yaml
from pydantic import BaseModel, ValidationError

from rmmd.versioning import versions
from rmmd.versioning.decisions import (
    DecisionError,
    format_decisions_file,
    read_decisions_file,
)
from rmmd.versioning.migration import DecisionsRequired, MigrationError, migrate
from rmmd.versioning.versions import (
    MajorVersion,
    SchemaVersion,
    SchemaVersionError,
    find_major,
    newer_minor_note,
    read_schema_version,
)

EXIT_DECISIONS_REQUIRED = 3
"""exit code of ``rmmd migrate`` if the user has to make decisions"""


@click.group()
def rmmd():
    """RMMD CLI main function."""
    pass


##############################################################################
# Helpers
##############################################################################


def _load(file: Path) -> tuple[Any, SchemaVersion, MajorVersion]:
    """Read an RMMD file and determine its schema major.

    :raises click.ClickException: if the file cannot be read or its version is not
        supported
    """
    try:
        with open(file, encoding="utf-8") as f:
            content = yaml.safe_load(f)
    except (OSError, yaml.YAMLError) as err:
        raise click.ClickException(f"Could not read {file}: {err}") from err

    try:
        version = read_schema_version(content)
        major = find_major(version.major)
    except SchemaVersionError as err:
        raise click.ClickException(f"{file}: {err}") from err

    return content, version, major


def _validate(file: Path, content: Any, version: SchemaVersion, major: MajorVersion):
    """Validate the content of an RMMD file against its schema major.

    :raises click.ClickException: if the content is invalid
    """
    try:
        return major.root.model_validate(content)
    except ValidationError as err:
        msg = f"{file} is not valid for schema version {major.version}:\n{err}"
        if note := newer_minor_note(version, major):
            msg += f"\n\nNote: {note}"
        raise click.ClickException(msg) from err


def _dump(data: BaseModel, major: MajorVersion) -> str:
    """Serialize data of a schema major to YAML."""
    content = data.model_dump(mode="json", by_alias=True, exclude_unset=True)
    # bump the minor and write the version first as in the input files
    del content["schema_version"]
    content = {"schema_version": str(major.version), **content}
    return yaml.safe_dump(content, sort_keys=False, allow_unicode=True)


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
    content, version, major = _load(model_file)
    _validate(model_file, content, version, major)

    click.echo(f"Validation succeeded (schema version {major.version}).")
    if note := newer_minor_note(version, major):
        click.echo(f"Note: {note}", err=True)
    latest = versions.MAJORS[-1]
    if major.name != latest.name:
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
    "--to",
    "target_name",
    metavar="MAJOR",
    help="Schema major to migrate to, e.g., '2' (beta: '0.2'). [default: latest]",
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
    help="Decisions file with answers to open questions of the migration. It is "
    "created or extended if further decisions are needed.",
)
def migrate_command(
    model_file: Path,
    target_name: str | None,
    output: Path | None,
    decisions_file: Path | None,
):
    """Migrate MODEL_FILE to a newer schema major.

    Majors are migrated one step at a time (e.g., 1 -> 2 -> 3). The result uses
    the latest schema minor of the target major supported by this version of rmmd.
    Comments and formatting of MODEL_FILE are not preserved.

    Some steps need decisions that cannot be made automatically. In that case,
    nothing is migrated. Instead, rmmd writes a decisions file that explains each
    open decision and lists its allowed values, and exits with code 3. Replace each
    TODO in that file and rerun the command with --decisions <file>. Later steps may
    need more decisions, which are added to the same file.

    \b
    Exit codes:
      0  migration succeeded
      1  error, e.g., invalid MODEL_FILE or decisions file
      3  decisions required
    """
    content, version, source = _load(model_file)
    data = _validate(model_file, content, version, source)

    try:
        target = find_major(target_name) if target_name else versions.MAJORS[-1]
    except SchemaVersionError as err:
        raise click.ClickException(str(err)) from err

    if note := newer_minor_note(version, source):
        # the file may contain data that this version of rmmd cannot represent
        raise click.ClickException(f"Cannot migrate {model_file}. {note}")

    answers = {}
    if decisions_file is not None and decisions_file.exists():
        try:
            answers = read_decisions_file(decisions_file)
        except DecisionError as err:
            raise click.ClickException(str(err)) from err

    try:
        migrated = migrate(data, source, target, answers)
    except DecisionsRequired as required:
        _write_decisions_file(
            required, model_file, target, output, decisions_file, source
        )
        click.get_current_context().exit(EXIT_DECISIONS_REQUIRED)
    except MigrationError as err:
        raise click.ClickException(str(err)) from err
    except DecisionError as err:
        raise click.ClickException(f"{decisions_file}: {err}") from err

    migrated_yaml = _dump(migrated, target)
    if output is None:
        click.echo(migrated_yaml, nl=False)
    else:
        output.write_text(migrated_yaml, encoding="utf-8")
    click.echo(
        f"Migrated {model_file} from schema version {version} to {target.version}.",
        err=True,
    )


def _write_decisions_file(
    required: DecisionsRequired,
    model_file: Path,
    target: MajorVersion,
    output: Path | None,
    decisions_file: Path | None,
    source: MajorVersion,
):
    """Write open decisions to a decisions file and tell the user how to proceed."""
    if decisions_file is None:
        decisions_file = model_file.with_name(f"{model_file.stem}.decisions.yaml")
        if decisions_file.exists():
            # do not overwrite answers the user may have given in an earlier run
            raise click.ClickException(
                f"Migration requires decisions, but {decisions_file} already "
                f"exists. Pass --decisions {decisions_file} to use it."
            )

    command = ["rmmd", "migrate", str(model_file), "--to", target.name]
    if output is not None:
        command += ["--output", str(output)]
    command += ["--decisions", str(decisions_file)]
    rerun = shlex.join(command)

    header = (
        f"Decisions for migrating {model_file} from schema major {source.name} to "
        f"{target.name}.\n"
        "Replace each TODO by one of the allowed values, then rerun:\n"
        f"  {rerun}"
    )
    decisions_file.write_text(
        format_decisions_file(required.records, header), encoding="utf-8"
    )

    click.echo(
        f"Migration step {required.step} requires {len(required.missing)} "
        f"decision(s). Fill out {decisions_file} and rerun:\n  {rerun}",
        err=True,
    )
