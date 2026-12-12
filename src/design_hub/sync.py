"""Sync framework-managed docs in a thin design hub with the installed design-hub version."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from design_hub import __version__
from design_hub.assets import list_template_assets, managed_files, read_asset_bytes
from design_hub.init_hub import (
    DEFAULT_FRAMEWORK_REPO,
    FRAMEWORK_META_REL,
    build_framework_metadata,
)

NEVER_TOUCH_PREFIXES = ("design/",)
NEVER_TOUCH_FILES = frozenset(
    {
        "INDEX.md",
        ".hub/graph.json",
        ".hub/counters.json",
        ".hub/project.yaml",
        ".github/CODEOWNERS",
    }
)


def _load_existing_meta(root: Path) -> dict[str, Any]:
    path = root / FRAMEWORK_META_REL
    if not path.exists():
        return {}
    if not path.is_file():
        raise ValueError(f"{FRAMEWORK_META_REL} exists but is not a regular file.")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"{FRAMEWORK_META_REL} is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise TypeError(f"{FRAMEWORK_META_REL} must contain a JSON object.")
    return raw


def _expected_meta_bytes(root: Path, files: list[str]) -> bytes:
    existing = _load_existing_meta(root)
    framework_repo = str(existing.get("framework_repo") or DEFAULT_FRAMEWORK_REPO)
    framework_ref = str(existing.get("framework_ref") or f"v{__version__}")
    meta = build_framework_metadata(framework_repo, framework_ref, files)
    return (json.dumps(meta, indent=2) + "\n").encode("utf-8")


def plan_sync(root: Path) -> list[tuple[str, str, bytes]]:
    """Return list of (rel_path, action['create'|'update'], target_bytes) for out-of-sync files."""
    if not (root / "design").is_dir():
        raise ValueError(f"No design/ directory found at {root / 'design'}. Refusing to sync a non-hub directory.")

    files = managed_files()
    changes: list[tuple[str, str, bytes]] = []

    for rel in files:
        if rel in NEVER_TOUCH_FILES or rel.startswith(NEVER_TOUCH_PREFIXES):
            raise RuntimeError(f"Refusing to manage protected hub file: {rel}")
        expected = read_asset_bytes(rel)
        dest = root / rel
        if not dest.exists():
            changes.append((rel, "create", expected))
        elif dest.read_bytes() != expected:
            changes.append((rel, "update", expected))

    meta_rel = FRAMEWORK_META_REL.as_posix()
    meta_bytes = _expected_meta_bytes(root, files)
    meta_path = root / FRAMEWORK_META_REL
    if not meta_path.exists():
        changes.append((meta_rel, "create", meta_bytes))
    elif meta_path.read_bytes() != meta_bytes:
        changes.append((meta_rel, "update", meta_bytes))

    return changes


def _normalize_newlines(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def template_override_drift(root: Path) -> tuple[list[str], list[tuple[str, str]]]:
    """Compare local `.hub/templates/` overrides with the bundled templates.

    Returns `(drifted, unreadable)`: the overrides whose content differs from the bundled
    template (ignoring CRLF vs LF line endings), and `(path, error)` for each override that
    could not be read. One unreadable file never hides drift in the others.

    Thin hubs have no `.hub/templates/`: `design-hub new` reads the bundled templates, so a
    framework upgrade delivers template changes on its own. A local override is the hub's own
    customization, so `sync` never rewrites it; it only reports the drift so the owner can
    merge the bundled changes (or delete the override to fall back to the bundled template).
    """
    drifted: list[str] = []
    unreadable: list[tuple[str, str]] = []
    for rel in list_template_assets():
        local = root / rel
        if not local.is_file():
            continue
        try:
            local_bytes = local.read_bytes()
            bundled_bytes = read_asset_bytes(rel)
        except OSError as exc:
            unreadable.append((rel, str(exc)))
            continue
        if _normalize_newlines(local_bytes) != _normalize_newlines(bundled_bytes):
            drifted.append(rel)
    return drifted, unreadable


def _sync_templates(root: Path, *, refresh: bool, dry_run: bool, strict: bool) -> bool:
    """Report, refresh, or enforce local `.hub/templates/` overrides. Returns False on a template error.

    - `refresh` (`--templates` without `--check`): rewrite each *existing* drifted override with its
      bundled template (or print what would change under `--dry-run`). Never creates templates.
    - `strict` (`--strict-templates`, or `--templates`): drift that this run does not refresh, and
      overrides that cannot be read, are errors.
    - Otherwise drift is a non-fatal NOTE.
    """
    try:
        drifted, unreadable = template_override_drift(root)
    except OSError as exc:
        print(f"{'ERROR' if strict else 'WARNING'}: could not compare local .hub/templates/ overrides: {exc}",
              file=sys.stderr)
        return not strict
    ok = True
    for rel, error in unreadable:
        print(f"{'ERROR' if strict else 'WARNING'}: could not compare local template override {rel}: {error}",
              file=sys.stderr)
        ok = ok and not strict

    if refresh:
        for rel in drifted:
            if dry_run:
                print(f"Would refresh {rel}")
                continue
            try:
                (root / rel).write_bytes(read_asset_bytes(rel))
            except OSError as exc:
                print(f"ERROR: could not refresh {rel}: {exc}", file=sys.stderr)
                ok = False
                continue
            print(f"Refreshed {rel}")
        if not drifted and not unreadable:
            print("OK: No local template overrides needed refreshing.")
        return ok

    if not drifted:
        return ok
    if strict:
        print(
            f"ERROR: {len(drifted)} local template override(s) differ from the templates bundled with "
            f"design-hub {__version__}:",
            file=sys.stderr,
        )
        for rel in drifted:
            print(f"  - {rel}", file=sys.stderr)
        print(
            "Run 'design-hub sync --templates' to refresh them, merge the bundled changes by hand, "
            "or delete an override to use the bundled template.",
            file=sys.stderr,
        )
        return False
    print(
        f"NOTE: {len(drifted)} local template override(s) differ from the templates bundled with "
        f"design-hub {__version__}. 'design-hub sync' does not overwrite them without --templates:",
        file=sys.stderr,
    )
    for rel in drifted:
        print(f"  - {rel}", file=sys.stderr)
    print(
        "Merge the bundled changes into each override, run 'design-hub sync --templates' to replace them, "
        "or delete an override to use the bundled template.",
        file=sys.stderr,
    )
    return ok


def _sync_managed(root: Path, changes: list[tuple[str, str, bytes]], *, check: bool, dry_run: bool) -> int:
    if not changes:
        print(f"OK: Framework-managed files are in sync (design-hub {__version__}).")
        return 0

    if check:
        print(
            f"ERROR: {len(changes)} framework-managed file(s) out of sync with design-hub {__version__}:",
            file=sys.stderr,
        )
        for rel, action, _ in changes:
            print(f"  - {rel} ({'missing' if action == 'create' else 'modified'})", file=sys.stderr)
        print("Run 'design-hub sync' to update framework-managed files.", file=sys.stderr)
        return 1

    if dry_run:
        for rel, action, _ in changes:
            print(f"Would {action} {rel}")
        return 0

    for rel, action, content in changes:
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        verb = "Created" if action == "create" else "Updated"
        print(f"{verb} {rel}")

    print(f"Synced {len(changes)} file(s) to design-hub {__version__}.")
    return 0


def main(argv: list[str] | None = None, *, default_root: Path | None = None) -> int:
    root_default = default_root if default_root is not None else Path.cwd()
    parser = argparse.ArgumentParser(
        description="Update framework-managed docs (AGENTS.md, CLAUDE.md, CONTRIBUTING.md, "
        ".markdownlint.json, .github/PULL_REQUEST_TEMPLATE.md, skills/*.md) to match the installed design-hub package. "
        "Entity templates are read from the package unless the hub overrides them in .hub/templates/. "
        "By default sync never overwrites an override and only notes any that differ from the bundled template; "
        "--templates refreshes them and --strict-templates turns the note into an error."
    )
    parser.add_argument("--root", type=Path, default=root_default, help="Hub root (default: current directory).")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if any managed file is out of sync.")
    parser.add_argument("--dry-run", action="store_true", help="Print planned changes without modifying files.")
    parser.add_argument(
        "--templates",
        action="store_true",
        help="Also overwrite existing local .hub/templates/ overrides that differ from the bundled templates "
        "(never creates new template files). With --check, report drifted overrides as errors instead.",
    )
    parser.add_argument(
        "--strict-templates",
        action="store_true",
        help="Treat local .hub/templates/ overrides that differ from the bundled templates as errors (exit 1) "
        "unless this run refreshes them with --templates.",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    try:
        changes = plan_sync(root)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    templates_ok = _sync_templates(
        root,
        refresh=args.templates and not args.check,
        dry_run=args.dry_run,
        strict=args.strict_templates or args.templates,
    )
    rc = _sync_managed(root, changes, check=args.check, dry_run=args.dry_run)
    return rc if rc else (0 if templates_ok else 1)
