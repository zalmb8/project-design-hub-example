#!/usr/bin/env python3
"""Scaffold a new design hub entity from .hub/templates/ and refresh the index.

Usage: python3 scripts/new_entity.py --type cmp --title "Billing Service" [--owner @handle]
           [--parent SYS-001] [--target CMP-001] [--implements CMP-004,CTR-002]
           [--altitude logical] [--root PATH] [--no-index]

Target folders come from x-hub.types in .hub/schema.json, so they cannot drift from the validator.
The rendered frontmatter is checked against .hub/schema.json before anything is written, so a bad
--owner or --parent never leaves a broken file or a stale index behind.

IDs are never reused: the next number is one past the highest ever seen for the prefix, counting
both the files in design/ and every file git history ever added under design/.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))  # find validate.py however this script is launched

ALTITUDES = ["foundation", "context", "logical", "execution"]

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

# C0 controls (tab included), DEL, C1 NEL and the Unicode line/paragraph separators: none of them
# belong in a one-line YAML scalar, and several are line breaks to some YAML or Markdown readers.
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f\x85  ]")
DELIMITER_LINE = re.compile(r"^---[ \t]*\r?\n?$")
ID_PATTERN = re.compile(r"^[A-Z]{3}-[0-9]{3,}$")


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "untitled"


def escape_yaml_double_quoted(text: str) -> str:
    """Escape text for a YAML double-quoted scalar; refuse control characters outright."""
    bad = CONTROL_CHARS.search(text)
    if bad:
        raise ValueError(f"control character U+{ord(bad.group()):04X} is not allowed in {text!r}")
    return text.replace("\\", "\\\\").replace('"', '\\"')


COUNTERS_REL = Path(".hub") / "counters.json"


def load_counters(root: Path) -> dict[str, int]:
    """Read high-water mark ID counters from .hub/counters.json, or {} if absent."""
    path = root / COUNTERS_REL
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"{COUNTERS_REL} is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise TypeError(f"{COUNTERS_REL} must be a JSON object mapping prefix to integer.")
    counters: dict[str, int] = {}
    for k, v in raw.items():
        if not isinstance(k, str) or type(v) is not int or v < 0:
            raise ValueError(f"{COUNTERS_REL} has invalid entry {k!r}: {v!r}")
        counters[k] = v
    return counters


def record_counter(root: Path, prefix: str, number: int) -> None:
    """Advance .hub/counters.json for prefix to at least number."""
    counters = load_counters(root)
    if number > counters.get(prefix, 0):
        counters[prefix] = number
        path = root / COUNTERS_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict(sorted(counters.items())), indent=2) + "\n", encoding="utf-8")


def next_id(design_dir: Path, prefix: str) -> str:
    """One past the highest number ever used for prefix, on disk or in .hub/counters.json."""
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)\b")
    highest = load_counters(design_dir.parent).get(prefix, 0)
    if design_dir.is_dir():
        for p in design_dir.rglob("*.md"):
            m = pattern.match(p.name)
            if m:
                highest = max(highest, int(m.group(1)))
    return f"{prefix}-{highest + 1:03d}"


def parse_ids(raw: str) -> list[str]:
    """Split a comma-separated ID list and reject anything that is not an entity ID."""
    ids = [part.strip() for part in raw.split(",") if part.strip()]
    bad = [i for i in ids if not ID_PATTERN.match(i)]
    if not ids or bad:
        raise ValueError(f"not a valid entity ID list: {raw!r}")
    return ids


def replace_link(frontmatter: str, key: str, value: str) -> str:
    """Set the `key: [...]` list in frontmatter, uncommenting `# key: [...]` if that is all there is.

    Fails if the template has neither form of the link.
    """
    ids = ", ".join(parse_ids(value))
    new, count = re.subn(rf"^([ \t]*{key}:[ \t]*)\[[^\]\r\n]*\]", rf"\g<1>[{ids}]", frontmatter, flags=re.MULTILINE)
    if count == 0:
        new, count = re.subn(rf"^([ \t]*)#[ \t]*{key}:[ \t]*\[[^\]\r\n]*\]", rf"\g<1>{key}: [{ids}]",
                             frontmatter, count=1, flags=re.MULTILINE)
    if count == 0:
        raise ValueError(f"this template has no '{key}:' link to set")
    return new


def set_altitude(frontmatter: str, altitude: str) -> str:
    """Replace the value (and any trailing hint comment) of the top-level altitude line."""
    new, count = re.subn(r"^altitude:[^\r\n]*", f"altitude: {altitude}", frontmatter, count=1, flags=re.MULTILINE)
    if count == 0:
        raise ValueError("this template has no 'altitude:' line to set")
    return new


def split_template(text: str) -> tuple[str, str]:
    """Split text into (frontmatter including both delimiter lines, body). LF and CRLF both work."""
    lines = text.splitlines(keepends=True)
    if not lines or not DELIMITER_LINE.match(lines[0]):
        raise ValueError("Template missing opening '---' delimiter.")
    end = next((i for i in range(1, len(lines)) if DELIMITER_LINE.match(lines[i])), None)
    if end is None:
        raise ValueError("Template missing closing '---' delimiter.")
    return "".join(lines[: end + 1]), "".join(lines[end + 1 :])


def render_template(
    template_text: str,
    entity_id: str,
    title: str,
    today: str,
    owner: str | None,
    parent: str | None,
    target: str | None,
    implements: str | None = None,
    altitude: str | None = None,
) -> str:
    frontmatter, body = split_template(template_text)

    frontmatter = (
        frontmatter.replace("{{ID}}", entity_id)
        .replace("{{TITLE}}", escape_yaml_double_quoted(title))
        .replace("{{DATE}}", today)
    )
    if owner:
        quoted = escape_yaml_double_quoted(owner)
        frontmatter = re.sub(r'^owner:\s*"@handle"', lambda _: f'owner: "{quoted}"', frontmatter, flags=re.MULTILINE)
    if altitude:
        frontmatter = set_altitude(frontmatter, altitude)
    if parent:
        frontmatter = replace_link(frontmatter, "parent", parent)
    if target:
        frontmatter = replace_link(frontmatter, "affects", target)
    if implements:
        frontmatter = replace_link(frontmatter, "implements", implements)

    body = body.replace("{{ID}}", entity_id).replace("{{TITLE}}", title).replace("{{DATE}}", today)
    return frontmatter + body


def find_entity_file(root: Path, entity_id: str, types: dict[str, Any]) -> Path | None:
    """The design/ file for entity_id: the singleton's fixed file, or the one named `<ID>-<slug>.md`."""
    info = types.get(entity_id.split("-")[0], {})
    if "file" in info:
        path = root / info["file"]
        return path if path.is_file() else None
    folder = root / info["path"] if "path" in info else root / "design"
    if not folder.is_dir():
        return None
    matches = sorted(p for p in folder.rglob("*.md") if p.stem == entity_id or p.stem.startswith(entity_id + "-"))
    return matches[0] if matches else None


def derive_altitude(root: Path, target_id: str, types: dict[str, Any]) -> str | None:
    """The altitude of target_id: from its file when it has a valid one, else from the schema."""
    path = find_entity_file(root, target_id, types)
    if path is not None:
        from validate import parse_frontmatter

        data, _ = parse_frontmatter(path)
        if data and data.get("altitude") in ALTITUDES:
            return data["altitude"]
    fixed = types.get(target_id.split("-")[0], {}).get("altitude")
    return fixed if fixed in ALTITUDES else None


def frontmatter_errors(rendered: str, schema: dict[str, Any]) -> list[str]:
    """Problems the validator would report on the rendered file's frontmatter, per .hub/schema.json."""
    from jsonschema import Draft202012Validator
    from validate import parse_frontmatter, updated_error

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "entity.md"
        path.write_bytes(rendered.encode("utf-8"))  # bytes: keep line endings exactly as rendered
        data, err = parse_frontmatter(path)
    if err or data is None:
        return [err or "frontmatter did not parse"]
    errors = []
    for e in sorted(Draft202012Validator(schema).iter_errors(data), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in e.path) or "<root>"
        errors.append(f"[{loc}]: {e.message}")
    date_err = updated_error(data.get("updated"))
    if date_err:
        errors.append(f"[updated]: {date_err}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a new design hub entity.")
    parser.add_argument("--type", required=True, choices=sorted(TEMPLATES), help="3-letter entity type")
    parser.add_argument("--title", required=True, help="Human-readable entity title")
    parser.add_argument("--owner", help="Owner handle (e.g. @zach)")
    parser.add_argument("--parent", help="Override default parent ID (e.g. EPC-001)")
    parser.add_argument("--target", help="Override default affects target ID (e.g. CMP-001)")
    parser.add_argument("--implements", help="Override default implements IDs, comma-separated (e.g. CMP-004,CTR-002)")
    parser.add_argument("--altitude", choices=ALTITUDES,
                        help="Altitude for a governance entity (default: the --target's altitude)")
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root path")
    parser.add_argument("--no-index", action="store_true", help="Skip running build_index.py")
    args = parser.parse_args()

    if "\n" in args.title or "\r" in args.title:
        print("ERROR: Title must be a single line.", file=sys.stderr)
        return 1
    if not args.title.strip():
        print("ERROR: Title must not be empty or whitespace only.", file=sys.stderr)
        return 1
    for name in ("title", "owner"):
        value = getattr(args, name)
        if value is not None and CONTROL_CHARS.search(value):
            print(f"ERROR: --{name} must not contain control characters: {value!r}", file=sys.stderr)
            return 1

    try:
        import jsonschema  # noqa: F401
        import yaml  # noqa: F401
    except ImportError as exc:
        print(f"ERROR: missing Python dependency ({exc.name}). Run: pip install -r requirements-dev.txt",
              file=sys.stderr)
        return 1

    root = args.root.resolve()
    design_dir = root / "design"
    template_path = root / ".hub" / "templates" / TEMPLATES[args.type]
    if not template_path.exists():
        print(f"ERROR: Template not found at {template_path}", file=sys.stderr)
        return 1

    prefix = args.type.upper()
    schema = json.loads((root / ".hub" / "schema.json").read_text(encoding="utf-8"))
    types = schema["x-hub"]["types"]
    type_info = types[prefix]

    altitude = args.altitude
    if type_info.get("altitude") != "any":
        if altitude and altitude != type_info["altitude"]:
            print(f"ERROR: {args.type}: altitude is always '{type_info['altitude']}'; "
                  f"--altitude {altitude} does not apply.", file=sys.stderr)
            return 1
        altitude = None  # the template already carries the fixed altitude
    elif altitude is None and args.target:
        try:
            first_target = parse_ids(args.target)[0]
        except ValueError as exc:
            print(f"ERROR: {args.type}: {exc}", file=sys.stderr)
            return 1
        altitude = derive_altitude(root, first_target, types)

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
            altitude=altitude,
        )
    except ValueError as exc:
        print(f"ERROR: {args.type}: {exc}", file=sys.stderr)
        return 1

    problems = frontmatter_errors(rendered, schema)
    if problems:
        print(f"ERROR: {entity_id} would not pass .hub/schema.json; nothing was written:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    if "file" not in type_info:
        record_counter(root, prefix, int(entity_id.split("-")[1]))
    print(f"Created {out_path.relative_to(root)}", flush=True)

    if not args.no_index:
        build_index = Path(__file__).resolve().parent / "build_index.py"
        result = subprocess.run([sys.executable, str(build_index), "--root", str(root)], check=False)
        if result.returncode != 0:
            return result.returncode

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
