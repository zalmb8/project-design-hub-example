#!/usr/bin/env python3
"""Scaffold a new design hub entity from .hub/templates/ and refresh the index.

Usage: python3 scripts/new_entity.py --type cmp --title "Billing Service" [--owner @handle]
           [--parent SYS-001] [--target CMP-001] [--implements CMP-004,CTR-002] [--root PATH] [--no-index]

Target folders come from x-hub.types in .hub/schema.json, so they cannot drift from the validator.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Template file for each entity type. tests/test_new_entity.py checks this covers every schema type.
TEMPLATES: dict[str, str] = {
    "nfr": "nfr.md",
    "sys": "system-context.md",
    "act": "actor.md",
    "ext": "external-dependency.md",
    "flw": "flow.md",
    "cmp": "component.md",
    "ctr": "contract.md",
    "dom": "domain-model.md",
    "epc": "epic.md",
    "str": "story.md",
    "ver": "verification.md",
    "qst": "question.md",
    "spk": "spike.md",
    "rfc": "proposal.md",
    "adr": "adr.md",
    "asm": "assumption.md",
    "rev": "review.md",
}


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "untitled"


def escape_yaml_double_quoted(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def next_id(design_dir: Path, prefix: str) -> str:
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)\b")
    highest = 0
    for path in design_dir.rglob("*.md"):
        m = pattern.match(path.stem)
        if m:
            highest = max(highest, int(m.group(1)))
    return f"{prefix}-{highest + 1:03d}"


ID_PATTERN = re.compile(r"^[A-Z]{3}-[0-9]{3,}$")


def parse_ids(raw: str) -> list[str]:
    """Split a comma-separated ID list and reject anything that is not an entity ID."""
    ids = [part.strip() for part in raw.split(",") if part.strip()]
    bad = [i for i in ids if not ID_PATTERN.match(i)]
    if not ids or bad:
        raise ValueError(f"not a valid entity ID list: {raw!r}")
    return ids


def replace_link(frontmatter: str, key: str, value: str) -> str:
    """Replace the uncommented `key: [...]` list in frontmatter, or fail if the template has none."""
    ids = ", ".join(parse_ids(value))
    new, count = re.subn(rf"^(\s*{key}:\s*)\[[^\]]*\]", rf"\g<1>[{ids}]", frontmatter, flags=re.M)
    if count == 0:
        raise ValueError(f"this template has no '{key}:' link to set")
    return new


def render_template(
    template_text: str,
    entity_id: str,
    title: str,
    today: str,
    owner: str | None,
    parent: str | None,
    target: str | None,
    implements: str | None = None,
) -> str:
    if not template_text.startswith("---\n"):
        raise ValueError("Template missing opening '---' delimiter.")
    end = template_text.find("\n---\n", 4)
    if end == -1:
        raise ValueError("Template missing closing '---' delimiter.")

    frontmatter = template_text[: end + 5]
    body = template_text[end + 5 :]

    frontmatter = (
        frontmatter.replace("{{ID}}", entity_id)
        .replace("{{TITLE}}", escape_yaml_double_quoted(title))
        .replace("{{DATE}}", today)
    )
    if owner:
        frontmatter = re.sub(
            r'^owner:\s*"@handle"', lambda _: f'owner: "{escape_yaml_double_quoted(owner)}"', frontmatter, flags=re.M
        )
    if parent:
        frontmatter = replace_link(frontmatter, "parent", parent)
    if target:
        frontmatter = replace_link(frontmatter, "affects", target)
    if implements:
        frontmatter = replace_link(frontmatter, "implements", implements)

    body = body.replace("{{ID}}", entity_id).replace("{{TITLE}}", title).replace("{{DATE}}", today)
    return frontmatter + body


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a new design hub entity.")
    parser.add_argument("--type", required=True, choices=sorted(TEMPLATES), help="3-letter entity type")
    parser.add_argument("--title", required=True, help="Human-readable entity title")
    parser.add_argument("--owner", help="Owner handle (e.g. @zach)")
    parser.add_argument("--parent", help="Override default parent ID (e.g. EPC-001)")
    parser.add_argument("--target", help="Override default affects target ID (e.g. CMP-001)")
    parser.add_argument("--implements", help="Override default implements IDs, comma-separated (e.g. CMP-004,CTR-002)")
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root path")
    parser.add_argument("--no-index", action="store_true", help="Skip running build_index.py")
    args = parser.parse_args()

    if "\n" in args.title or "\r" in args.title:
        print("ERROR: Title must be a single line.", file=sys.stderr)
        return 1

    root = args.root.resolve()
    design_dir = root / "design"
    template_path = root / ".hub" / "templates" / TEMPLATES[args.type]
    if not template_path.exists():
        print(f"ERROR: Template not found at {template_path}", file=sys.stderr)
        return 1

    prefix = args.type.upper()
    type_info = json.loads((root / ".hub" / "schema.json").read_text(encoding="utf-8"))["x-hub"]["types"][prefix]

    if "file" in type_info:  # singleton (SYS-001)
        out_path = root / type_info["file"]
        if out_path.exists() and out_path.read_text(encoding="utf-8").strip():
            print(f"ERROR: Singleton already exists at {out_path.relative_to(root)}", file=sys.stderr)
            return 1
        entity_id = f"{prefix}-001"
    else:
        entity_id = next_id(design_dir, prefix)
        out_path = root / type_info["path"] / f"{entity_id}-{slugify(args.title)}.md"

    today = datetime.date.today().strftime("%Y-%m-%d")
    try:
        rendered = render_template(
            template_path.read_text(encoding="utf-8"),
            entity_id=entity_id,
            title=args.title,
            today=today,
            owner=args.owner,
            parent=args.parent,
            target=args.target,
            implements=args.implements,
        )
    except ValueError as exc:
        print(f"ERROR: {args.type}: {exc}", file=sys.stderr)
        return 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    print(f"Created {out_path.relative_to(root)}", flush=True)

    if not args.no_index:
        build_index = Path(__file__).resolve().parent / "build_index.py"
        result = subprocess.run([sys.executable, str(build_index), "--root", str(root)], check=False)
        if result.returncode != 0:
            return result.returncode

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
