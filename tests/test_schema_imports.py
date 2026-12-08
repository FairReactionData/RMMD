"""Tests that each schema package is self-contained.

On the release of a new major, ``rmmd.schema.latest`` is copied to a frozen package
``rmmd.schema._v<major>``. This only works if schema packages import from themselves
with relative imports, never from other packages of ``rmmd``.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

import rmmd.schema

_SCHEMA_DIR = Path(rmmd.schema.__file__).parent
_PACKAGES = sorted(
    p.name for p in _SCHEMA_DIR.iterdir() if (p / "__init__.py").exists()
)


def _rmmd_imports(file: Path, module: str) -> Iterator[tuple[int, str, bool]]:
    """Find all imports of modules of ``rmmd`` in a file.

    :param module: fully qualified name of the module defined by ``file``
    :return: line number, fully qualified name of the imported module, and whether
        the import is relative
    """
    package = module if file.name == "__init__.py" else module.rpartition(".")[0]
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names = [(alias.name, False) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [(node.module or "", False)]
        elif isinstance(node, ast.ImportFrom):
            base = package.rsplit(".", node.level - 1)[0]
            names = [(f"{base}.{node.module}" if node.module else base, True)]
        else:
            continue
        for name, relative in names:
            if name == "rmmd" or name.startswith("rmmd."):
                yield node.lineno, name, relative


def test_schema_packages_found():
    assert "latest" in _PACKAGES


@pytest.mark.parametrize("package", _PACKAGES)
def test_schema_package_is_self_contained(package: str):
    prefix = f"rmmd.schema.{package}"
    violations = []
    for file in sorted((_SCHEMA_DIR / package).rglob("*.py")):
        relative_path = file.relative_to(_SCHEMA_DIR).with_suffix("")
        module = ".".join(["rmmd", "schema", *relative_path.parts]).removesuffix(
            ".__init__"
        )
        for lineno, name, relative in _rmmd_imports(file, module):
            inside = name == prefix or name.startswith(prefix + ".")
            if not (relative and inside):
                violations.append(f"{file.relative_to(_SCHEMA_DIR)}:{lineno}: {name}")

    assert not violations, (
        f"{prefix} may only import from itself with relative imports (e.g. "
        "`from .keys import ...`):\n" + "\n".join(violations)
    )
