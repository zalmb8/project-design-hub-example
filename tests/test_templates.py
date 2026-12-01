#!/usr/bin/env python3
"""Fill in every template in .hub/templates/ and check the result against .hub/schema.json.

Each template is filled with several tricky titles, escaped the way scripts/new_entity.py
will escape them (" and \\ inside frontmatter only). The ID prefix comes from the
template's own `type:` line. Also fails on trailing whitespace, so markdownlint MD009 stays on.

Needs the jsonschema and pyyaml packages. Run: python3 tests/test_templates.py
Exits 1 if any template fails.
"""
import json, re, sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
validator = Draft202012Validator(json.loads((ROOT / ".hub" / "schema.json").read_text()))

TITLES = ["Billing Service", "Billing: Invoices", "@scale Gateway", "Service #2", 'The "Fast" C:\\ Path']
DATE = "2026-11-30"


def render(template, entity_id, title):
    _, frontmatter, body = template.split("---\n", 2)
    escaped = title.replace("\\", "\\\\").replace('"', '\\"')
    frontmatter = frontmatter.replace("{{TITLE}}", escaped)
    text = "---\n" + frontmatter + "---\n" + body
    return text.replace("{{ID}}", entity_id).replace("{{TITLE}}", title).replace("{{DATE}}", DATE)


def check(path):
    problems = []
    template = path.read_text()
    for n, line in enumerate(template.splitlines(), 1):
        if line != line.rstrip():
            problems.append(f"line {n}: trailing whitespace")
    m = re.search(r"^type:\s*([a-z]{3})\b", template, re.M)
    if not m:
        return problems + ["no `type:` line"]
    entity_id = m.group(1).upper() + "-001"
    for title in TITLES:
        frontmatter = render(template, entity_id, title).split("---\n", 2)[1]
        try:
            doc = yaml.safe_load(frontmatter)
        except yaml.YAMLError as ex:
            problems.append(f"title {title!r}: YAML error: {str(ex).splitlines()[0]}")
            continue
        doc = json.loads(json.dumps(doc, default=str))  # YAML dates -> ISO strings
        if doc.get("title") != title:
            problems.append(f"title {title!r} came back as {doc.get('title')!r}")
        problems += [f"title {title!r}: {e.message}" for e in validator.iter_errors(doc)]
    return problems


templates = sorted((ROOT / ".hub" / "templates").glob("*.md"))
failed = 0
for path in templates:
    problems = check(path)
    failed += bool(problems)
    print(f"{'FAIL' if problems else 'PASS'}  {path.name}")
    for p in problems:
        print(f"      {p}")
print(f"\n{len(templates) - failed}/{len(templates)} templates valid")
sys.exit(1 if failed or not templates else 0)
