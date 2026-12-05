#!/usr/bin/env python3
"""Validate all design/ entities against .hub/schema.json and the cross-file rules in x-hub.graph_rules.

Thin CLI wrapper around `design_hub.validate` kept for backwards compatibility with
`make validate` and direct `python3 scripts/validate.py` invocations.

Usage: python3 scripts/validate.py [--root PATH] [--schema PATH] [--strict]
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
_SRC = str(ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from design_hub.validate import (
    DATE_RE,
    DELIMITER,
    IMPLEMENTED_RULES,
    PROJECT_CONFIG_REL,
    PROJECT_SCHEMA_REL,
    UniqueKeyLoader,
    enabled_rules,
    entity_files,
    iter_link_targets,
    parse_frontmatter,
    parse_project_config,
    resolve_project_schema_path,
    spec_problem,
    updated_error,
)
from design_hub.validate import load_schema as _load_schema
from design_hub.validate import main as _main
from design_hub.validate import validate as _validate
from design_hub.validate import validate_project_config as _validate_project_config

__all__ = [
    "DATE_RE",
    "DELIMITER",
    "IMPLEMENTED_RULES",
    "PROJECT_CONFIG_REL",
    "PROJECT_SCHEMA_REL",
    "ROOT",
    "UniqueKeyLoader",
    "enabled_rules",
    "entity_files",
    "iter_link_targets",
    "load_schema",
    "main",
    "parse_frontmatter",
    "parse_project_config",
    "resolve_project_schema_path",
    "spec_problem",
    "updated_error",
    "validate",
    "validate_project_config",
]


def load_schema(root: Path, schema_path: Path | None = None) -> dict[str, Any]:
    return _load_schema(root, schema_path, allow_bundled_fallback=False)


def validate_project_config(
    root: Path,
    schema_path: Path | None = None,
) -> tuple[bool, bool, set[str], list[str]]:
    return _validate_project_config(root, schema_path=schema_path, allow_bundled_fallback=False)


def validate(
    root: Path,
    schema_path: Path | None = None,
    schema: dict[str, Any] | None = None,
) -> tuple[list[str], list[str], dict[str, dict[str, Any]]]:
    return _validate(root, schema_path=schema_path, schema=schema, allow_bundled_fallback=False)


def main(argv: list[str] | None = None) -> int:
    return _main(argv, default_root=ROOT, allow_bundled_fallback=False)


if __name__ == "__main__":
    raise SystemExit(main())
