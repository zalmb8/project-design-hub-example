#!/usr/bin/env python3
"""Give a design hub entity a new ID and rewrite every reference to it.

Usage: python3 scripts/renumber.py --old CMP-002 --new CMP-003 [--root PATH] [--no-index] [--dry-run]

Use it when two branches each created the same ID: renumber the entity on your branch before
merging. The script
  1. renames design/.../<OLD>-<slug>.md to <NEW>-<slug>.md (and, for a CTR, the OpenAPI/AsyncAPI
     file beside it that shares the old basename, updating its `spec:` field to match);
  2. rewrites every whole-token occurrence of OLD in every .md file under design/ and every
     contract spec file there, frontmatter and prose alike (CMP-001 never touches CMP-0010 or
     CMP-001a), plus every mention of the old file basename (Markdown links to the file);
  3. regenerates INDEX.md and .hub/graph.json with build_index.py.
--dry-run prints the plan and changes nothing; --no-index skips step 3.

It refuses SYS-001 (a singleton), IDs of different types, an OLD that has no file or more than
one, and a NEW that is already taken.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from new_entity import load_counters, record_counter  # noqa: E402
ID_PATTERN = re.compile(r"^[A-Z]{3}-[0-9]{3,}$")
DEFAULT_SPEC_EXTENSIONS = [".openapi.yaml", ".openapi.yml", ".openapi.json",
                           ".asyncapi.yaml", ".asyncapi.yml", ".asyncapi.json"]


def token_pattern(text: str) -> re.Pattern[str]:
    """Match text only as a whole token: no letter, digit or hyphen directly before or after."""
    return re.compile(rf"(?<![A-Za-z0-9-]){re.escape(text)}(?![A-Za-z0-9-])")


def files_for_id(design_dir: Path, entity_id: str) -> list[Path]:
    """Entity .md files named <ID>.md or <ID>-<slug>.md under design/."""
    return sorted(p for p in design_dir.rglob("*.md") if p.stem == entity_id or p.stem.startswith(entity_id + "-"))


def spec_extensions(root: Path) -> list[str]:
    try:
        schema = json.loads((root / ".hub" / "schema.json").read_text(encoding="utf-8"))
        return schema["x-hub"]["contract_specs"]["extensions"] or DEFAULT_SPEC_EXTENSIONS
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_SPEC_EXTENSIONS


def rewrite(text: str, old_id: str, new_id: str, old_stem: str, new_stem: str) -> str:
    """Point every reference at the new ID: file basenames first, then bare ID tokens."""
    text = re.sub(rf"(?<![A-Za-z0-9-]){re.escape(old_stem)}(?![A-Za-z0-9-])", new_stem, text)
    return token_pattern(old_id).sub(new_id, text)


def plan(root: Path, old_id: str, new_id: str) -> tuple[list[tuple[Path, Path]], dict[Path, str]]:
    """Return (renames, new text by current path) or raise ValueError with the reason to refuse."""
    for name, value in (("--old", old_id), ("--new", new_id)):
        if not ID_PATTERN.match(value):
            raise ValueError(f"{name} {value!r} is not an entity ID like CMP-002.")
    if old_id == new_id:
        raise ValueError("--old and --new are the same ID.")
    old_prefix, new_prefix = old_id.split("-")[0], new_id.split("-")[0]
    if old_prefix != new_prefix:
        raise ValueError(f"{old_id} and {new_id} are different entity types; an ID keeps its prefix.")
    if old_prefix == "SYS":
        raise ValueError("SYS-001 is a singleton and cannot be renumbered.")

    design_dir = root / "design"
    if not design_dir.is_dir():
        raise ValueError(f"no design/ folder under {root}.")
    old_files = files_for_id(design_dir, old_id)
    if not old_files:
        raise ValueError(f"{old_id} does not exist under design/.")
    if len(old_files) > 1:
        listed = ", ".join(str(p.relative_to(root)) for p in old_files)
        raise ValueError(f"{old_id} names more than one file ({listed}); renumber on the branch that "
                         "created one of them, before merging, so references stay unambiguous.")
    taken = files_for_id(design_dir, new_id)
    id_line = re.compile(rf"^id:[ \t]*[\"']?{re.escape(new_id)}[\"']?[ \t]*(#.*)?$", re.M)
    taken += [p for p in design_dir.rglob("*.md") if p not in taken and id_line.search(p.read_text(encoding="utf-8"))]
    if taken:
        raise ValueError(f"{new_id} already exists: {', '.join(str(p.relative_to(root)) for p in taken)}.")
    high = load_counters(root).get(new_prefix, 0)
    new_num = int(new_id.split("-")[1])
    if new_num <= high:
        raise ValueError(f"{new_id} is at or below the high-water mark ({new_prefix}-{high:03d}) in "
                         f".hub/counters.json; pick {new_prefix}-{high + 1:03d} or higher so retired/deleted IDs are never reused.")

    old_md = old_files[0]
    old_stem = old_md.stem
    new_stem = new_id + old_stem[len(old_id):]
    renames = [(old_md, old_md.with_name(new_stem + ".md"))]

    exts = spec_extensions(root)
    spec_files = sorted(p for p in design_dir.rglob("*") if p.is_file() and any(p.name.endswith(e) for e in exts))
    if old_prefix == "CTR":
        for spec in spec_files:
            ext = next(e for e in exts if spec.name.endswith(e))
            if spec.parent == old_md.parent and spec.name == old_stem + ext:
                target = spec.with_name(new_stem + ext)
                if target.exists():
                    raise ValueError(f"{target.relative_to(root)} already exists.")
                renames.append((spec, target))

    updates: dict[Path, str] = {}
    for path in sorted(design_dir.rglob("*.md")) + spec_files:
        text = path.read_bytes().decode("utf-8")  # no newline translation: CRLF files stay CRLF
        new_text = rewrite(text, old_id, new_id, old_stem, new_stem)
        if new_text != text:
            updates[path] = new_text
    return renames, updates


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Renumber a design hub entity and rewrite its references.")
    parser.add_argument("--old", required=True, help="Current ID (e.g. CMP-002)")
    parser.add_argument("--new", required=True, help="New ID of the same type (e.g. CMP-003)")
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root path")
    parser.add_argument("--no-index", action="store_true", help="Skip running build_index.py")
    parser.add_argument("--dry-run", action="store_true", help="Print the plan without changing any file")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    try:
        renames, updates = plan(root, args.old.strip(), args.new.strip())
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    prefix = "Would " if args.dry_run else ""
    for src, dst in renames:
        print(f"{prefix}{'rename' if args.dry_run else 'Renamed'} {src.relative_to(root)} -> {dst.relative_to(root)}")
    for path in updates:
        print(f"{prefix}{'update' if args.dry_run else 'Updated'} {path.relative_to(root)}")
    if args.dry_run:
        return 0

    for path, text in updates.items():
        path.write_bytes(text.encode("utf-8"))  # bytes: keep each file's own line endings
    for src, dst in renames:
        src.rename(dst)
    new_prefix, new_num = args.new.strip().split("-")
    record_counter(root, new_prefix, int(new_num))

    if not args.no_index:
        build_index = Path(__file__).resolve().parent / "build_index.py"
        result = subprocess.run([sys.executable, str(build_index), "--root", str(root)], check=False)
        if result.returncode != 0:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
