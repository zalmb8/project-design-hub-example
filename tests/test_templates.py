#!/usr/bin/env python3
"""Fill in every template in .hub/templates/ and check the result against .hub/schema.json.

Each template is rendered with several tricky titles by scripts/new_entity.py's own
render_template(), written to a temp file, and read back with scripts/validate.py's own
parse_frontmatter(), so this test exercises exactly the code the hub runs. The ID prefix comes
from the template's own `type:` line. Each template is also rendered with CRLF line endings.
Also fails on trailing whitespace, so markdownlint MD009 stays on.

Needs the jsonschema and pyyaml packages. Run: python3 tests/test_templates.py
Also fails if any entity type in the schema has no template, or if the REV template and
skills/advisory-review.md disagree on the Deferred to Lower Altitude section.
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

schema = json.loads((ROOT / ".hub" / "schema.json").read_text(encoding="utf-8"))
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
    template = path.read_text(encoding="utf-8")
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
        m = re.search(r"^type:\s*([a-z]{3})\b", path.read_text(encoding="utf-8"), re.MULTILINE)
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


def review_contract_problems():
    """The REV template and the advisory-review skill must agree on the altitude filter (issue #9).

    Checks structural anchors only (headings, IDs, table rows), so copyedits to the prose do not
    break CI while a template or skill without the Deferred to Lower Altitude contract still fails.
    """
    problems = []
    review = (ROOT / ".hub" / "templates" / "review.md").read_text(encoding="utf-8")
    skill = (ROOT / "skills" / "advisory-review.md").read_text(encoding="utf-8")

    headings = re.findall(r"^## (.+)$", review, re.MULTILINE)
    expected = ["Review Summary", "Blockers (Must Fix)", "Gaps & Inconsistencies", "Suggestions (Non-Blocking)",
                "Deferred to Lower Altitude", "Resolution Log"]
    if headings != expected:
        problems.append(f"review.md sections are {headings}, expected {expected}")

    def section(text, heading):
        m = re.search(rf"^{re.escape(heading)}\n(.*?)(?=^#{{2,3}} |\Z)", text, re.MULTILINE | re.DOTALL)
        return m.group(1) if m else ""

    if "Altitude Filter" not in section(review, "## Gaps & Inconsistencies"):
        problems.append("review.md Gaps comment does not point at the skill's Altitude Filter")
    if not re.search(r"^- \*\*\[D1\]\*\* .*→ `[A-Z]{3}", section(review, "## Deferred to Lower Altitude"),
                     re.MULTILINE):
        problems.append("review.md Deferred to Lower Altitude has no `[D1] ... → <TYPE>` placeholder")
    if not re.search(r"^\| D1 \| Deferred \| `[A-Z]{3}", section(review, "## Resolution Log"), re.MULTILINE):
        problems.append("review.md Resolution Log has no `D1 | Deferred | <entity>` row")

    if not section(skill, "### Altitude Filter for Findings"):
        problems.append("advisory-review.md: Step 2 has no `### Altitude Filter for Findings` subsection")
    for altitude in ("foundation", "context", "logical", "execution"):
        if not re.search(rf"^\| `{altitude}` \|", section(skill, "### Altitude Filter for Findings"), re.MULTILINE):
            problems.append(f"advisory-review.md: Altitude Filter table has no `{altitude}` row")
    for heading, anchor, why in [
        ("## Step 1: Load Scoped Context", "[D#]", "Step 1 does not carry [D#] items forward"),
        ("## Step 3: Determine Verdict & Lifecycle Status", "[D#]", "Step 3 does not address [D#] items"),
        ("## Step 4: Scaffold & Write the Review", "Deferred to Lower Altitude", "Step 4 omits the Deferred section"),
    ]:
        if anchor not in section(skill, heading):
            problems.append(f"advisory-review.md: {why}")
    if not re.search(r"^\s*\| `D#` \| `Deferred`", section(skill, "## Step 4: Scaffold & Write the Review"),
                     re.MULTILINE):
        problems.append("advisory-review.md: Step 4 Resolution Log statuses have no `D#` | `Deferred` row")
    step1 = section(skill, "## Step 1: Load Scoped Context")
    for altitude in ("context", "logical", "execution"):
        if f"**`{altitude}` target:**" not in step1:
            problems.append(f"advisory-review.md: Step 1 has no upstream-REV lookup for a `{altitude}` target")
    if "immediately lower" not in section(skill, "### Altitude Filter for Findings"):
        problems.append("advisory-review.md: Altitude Filter has no one-hop (immediately lower altitude) rule")

    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    agents_review = agents[agents.find("**When running an Advisory Review"):agents.find("## 4.")]
    if "[D#]" not in agents_review or "`logical` target" not in agents_review:
        problems.append("AGENTS.md §3 step 4 does not describe carrying [D#] items forward by target altitude")
    return problems


contract_problems = review_contract_problems()
print(f"{'FAIL' if contract_problems else 'PASS'}  review.md and skills/advisory-review.md agree on deferred findings")
for p in contract_problems:
    print(f"      {p}")
print(f"\n{len(templates) - failed}/{len(templates)} templates valid, "
      f"{len(SCHEMA_TYPES) - len(missing)}/{len(SCHEMA_TYPES)} types covered")
sys.exit(1 if failed or missing or contract_problems or not templates else 0)
