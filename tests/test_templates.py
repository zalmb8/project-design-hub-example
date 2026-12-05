#!/usr/bin/env python3
"""Fill in every template in .hub/templates/ and check the result against .hub/schema.json.

Each template is rendered with several tricky titles by scripts/new_entity.py's own
render_template(), written to a temp file, and read back with scripts/validate.py's own
parse_frontmatter(), so this test exercises exactly the code the hub runs. The ID prefix comes
from the template's own `type:` line. Each template is also rendered with CRLF line endings.
Also fails on trailing whitespace, so markdownlint MD009 stays on.

Needs the jsonschema and pyyaml packages. Run: python3 tests/test_templates.py
Also fails if any entity type in the schema has no template.
Exits 1 if any template fails or a type is missing.
"""
import json
import re
import sys
import tempfile
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from new_entity import render_template
from validate import parse_frontmatter

schema = json.loads((ROOT / ".hub" / "schema.json").read_text())
validator = Draft202012Validator(schema)
SCHEMA_TYPES = {t["type"] for t in schema["x-hub"]["types"].values()}

TITLES = ["Billing Service", "Billing: Invoices", "@scale Gateway", "Service #2", 'The "Fast" C:\\ Path']
DATE = "2026-11-30"


def parse_rendered(text, tmpdir):
    path = Path(tmpdir) / "entity.md"
    path.write_bytes(text.encode("utf-8"))
    return parse_frontmatter(path)


def check(path, tmpdir):
    problems = []
    template = path.read_text()
    for n, line in enumerate(template.splitlines(), 1):
        if line != line.rstrip():
            problems.append(f"line {n}: trailing whitespace")
    if not template.endswith("\n"):
        problems.append("no newline at end of file")
    m = re.search(r"^type:\s*([a-z]{3})\b", template, re.MULTILINE)
    if not m:
        return problems + ["no `type:` line"]
    entity_id = m.group(1).upper() + "-001"
    variants = [(title, template) for title in TITLES] + [("Billing Service (CRLF)", template.replace("\n", "\r\n"))]
    for title, text in variants:
        try:
            rendered = render_template(text, entity_id, title, DATE, owner=None, parent=None, target=None)
        except ValueError as ex:
            problems.append(f"title {title!r}: render_template failed: {ex}")
            continue
        doc, err = parse_rendered(rendered, tmpdir)
        if err or doc is None:
            problems.append(f"title {title!r}: {err}")
            continue
        if doc.get("title") != title:
            problems.append(f"title {title!r} came back as {doc.get('title')!r}")
        if doc.get("id") != entity_id:
            problems.append(f"title {title!r}: id came back as {doc.get('id')!r}")
        if f"{entity_id}: {title}" not in rendered:
            problems.append(f"title {title!r}: body heading not filled in")
        problems += [f"title {title!r}: {e.message}" for e in validator.iter_errors(doc)]
    return problems


templates = sorted((ROOT / ".hub" / "templates").glob("*.md"))
failed = 0
covered = set()
with tempfile.TemporaryDirectory() as tmpdir:
    for path in templates:
        m = re.search(r"^type:\s*([a-z]{3})\b", path.read_text(), re.MULTILINE)
        if m:
            covered.add(m.group(1))
        problems = check(path, tmpdir)
        failed += bool(problems)
        print(f"{'FAIL' if problems else 'PASS'}  {path.name}")
        for p in problems:
            print(f"      {p}")
missing = sorted(SCHEMA_TYPES - covered)
for t in missing:
    print(f"FAIL  no template for type `{t}`")
print(f"\n{len(templates) - failed}/{len(templates)} templates valid, "
      f"{len(SCHEMA_TYPES) - len(missing)}/{len(SCHEMA_TYPES)} types covered")
sys.exit(1 if failed or missing or not templates else 0)
