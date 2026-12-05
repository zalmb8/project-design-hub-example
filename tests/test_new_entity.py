#!/usr/bin/env python3
"""Check scripts/new_entity.py against a temp copy of the hub.

Covers sequential IDs (including IDs only git history remembers), title escaping,
--parent/--target/--owner/--altitude, schema checks before anything is written, CRLF templates,
singleton SYS-001 protection, and the automatic index refresh. Every file it creates must also
pass scripts/validate.py. Also covers scripts/renumber.py end to end.

Needs requirements-dev.txt. Run: python3 tests/test_new_entity.py
Exits 1 if any case does not give the expected result.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from new_entity import TEMPLATES, load_counters, next_id, render_template
from validate import parse_frontmatter, validate

SCRIPT = ROOT / "scripts" / "new_entity.py"
RENUMBER = ROOT / "scripts" / "renumber.py"
results = []


def fresh_hub(tmp, with_sys=True):
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(ROOT / ".hub" / "templates", tmp / ".hub" / "templates")
    shutil.copy(ROOT / ".hub" / "schema.json", tmp / ".hub" / "schema.json")
    (tmp / "design").mkdir()
    if with_sys:
        new(tmp, "sys", "System Context", index=False)


def new(tmp, type_, title, *extra, index=False):
    cmd = [sys.executable, str(SCRIPT), "--root", str(tmp), "--type", type_, "--title", title, *extra]
    if not index:
        cmd.append("--no-index")
    return subprocess.run(cmd, check=False, capture_output=True, text=True)


def created(proc, tmp):
    line = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""
    return tmp / line.removeprefix("Created ") if line.startswith("Created ") else None


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"      {detail}")


def hub_errors(tmp):
    errors, _, _ = validate(tmp)
    return errors


with tempfile.TemporaryDirectory() as d:
    tmp = Path(d) / "hub"
    schema_types = {t["type"] for t in json.loads((ROOT / ".hub" / "schema.json").read_text())["x-hub"]["types"].values()}
    check("TEMPLATES covers every schema type", set(TEMPLATES) == schema_types,
          f"missing {sorted(schema_types - set(TEMPLATES))}, extra {sorted(set(TEMPLATES) - schema_types)}")

    # Sequential IDs, including after a gap.
    fresh_hub(tmp)
    a, b = new(tmp, "cmp", "Billing Service"), new(tmp, "cmp", "Ledger")
    pa, pb = created(a, tmp), created(b, tmp)
    check("first and second IDs are CMP-001, CMP-002",
          pa is not None and pa.name == "CMP-001-billing-service.md" and pb is not None and pb.name == "CMP-002-ledger.md",
          f"{a.stdout}{a.stderr}{b.stdout}{b.stderr}")
    (tmp / "design/02-logical/components/CMP-007-old.md").write_text(pa.read_text().replace("CMP-001", "CMP-007"))
    c = new(tmp, "cmp", "After Gap")
    check("next ID follows the highest existing number", created(c, tmp) is not None and created(c, tmp).name.startswith("CMP-008-"),
          c.stdout + c.stderr)
    check("created components pass validate.py", hub_errors(tmp) == [], "; ".join(hub_errors(tmp)))

    # Title escaping: every title must round-trip and the file must validate.
    for title in ['The "Fast" C:\\ Path', "Billing: Invoices", "@scale Gateway", "Service #2"]:
        fresh_hub(tmp)
        p = created(new(tmp, "act", title), tmp)
        fm, err = parse_frontmatter(p) if p else (None, "not created")
        errs = hub_errors(tmp)
        check(f"title round-trips and validates: {title!r}",
              fm is not None and fm.get("title") == title and errs == [] and f": {title}\n" in p.read_text(),
              err or f"got {fm and fm.get('title')!r}; {errs}")

    # --parent, --target, --owner
    fresh_hub(tmp)
    new(tmp, "cmp", "Billing Service")
    p = created(new(tmp, "dom", "Invoice", "--parent", "CMP-001"), tmp)
    check("--parent sets links.parent", p is not None and parse_frontmatter(p)[0]["links"]["parent"] == ["CMP-001"])
    p = created(new(tmp, "rev", "Billing Review", "--target", "CMP-001"), tmp)
    check("--target sets links.affects", p is not None and parse_frontmatter(p)[0]["links"]["affects"] == ["CMP-001"])
    p = created(new(tmp, "adr", "Use Postgres", "--owner", "@acme/platform"), tmp)
    check("--owner sets owner", p is not None and parse_frontmatter(p)[0]["owner"] == "@acme/platform")
    check("entities created with flags pass validate.py", hub_errors(tmp) == [], "; ".join(hub_errors(tmp)))

    new(tmp, "ctr", "Invoice API")
    p = created(new(tmp, "epc", "Invoicing MVP", "--implements", "CMP-001"), tmp)
    check("--implements sets one ID", p is not None and parse_frontmatter(p)[0]["links"]["implements"] == ["CMP-001"])
    p = created(new(tmp, "str", "Create Invoice", "--parent", "EPC-001", "--implements", "CMP-001, CTR-001"), tmp)
    check("--implements takes a comma-separated list",
          p is not None and parse_frontmatter(p)[0]["links"]["implements"] == ["CMP-001", "CTR-001"])
    check("entities created with --implements pass validate.py", hub_errors(tmp) == [], "; ".join(hub_errors(tmp)))
    bad = new(tmp, "cmp", "Gateway", "--implements", "CMP-001")
    check("--implements on a template without implements: fails",
          bad.returncode == 1 and "no 'implements:' link" in bad.stderr, bad.stdout + bad.stderr)
    bad = new(tmp, "str", "Bad IDs", "--parent", "EPC-001", "--implements", "CMP-001], evil: [x")
    check("--implements rejects non-ID values", bad.returncode == 1 and "not a valid entity ID list" in bad.stderr,
          bad.stdout + bad.stderr)
    bad = new(tmp, "epc", "Invoicing MVP", "--parent", "SYS-001")
    check("--parent on a template without parent: fails", bad.returncode == 1 and "no 'parent:' link" in bad.stderr,
          bad.stdout + bad.stderr)
    bad = new(tmp, "cmp", "Gateway", "--target", "CMP-001")
    check("--target on a template without affects: fails", bad.returncode == 1 and "no 'affects:' link" in bad.stderr,
          bad.stdout + bad.stderr)
    bad = new(tmp, "act", "Two\nLines")
    check("multi-line title is rejected", bad.returncode == 1 and "single line" in bad.stderr, bad.stdout + bad.stderr)

    # Singleton SYS-001
    fresh_hub(tmp)
    again = new(tmp, "sys", "Second System")
    check("second SYS is refused", again.returncode == 1 and "Singleton already exists" in again.stderr,
          again.stdout + again.stderr)
    fresh_hub(tmp, with_sys=False)
    (tmp / "design/01-context").mkdir(parents=True)
    (tmp / "design/01-context/system-context.md").write_text("")
    filled = new(tmp, "sys", "System Context")
    check("empty system-context.md placeholder is filled", filled.returncode == 0 and hub_errors(tmp) == [],
          filled.stdout + filled.stderr)

    # Index refresh
    fresh_hub(tmp)
    no_index = new(tmp, "act", "Admin")
    check("--no-index leaves INDEX.md alone", no_index.returncode == 0 and not (tmp / "INDEX.md").exists())
    with_index = new(tmp, "act", "Customer", index=True)
    index = (tmp / "INDEX.md").read_text() if (tmp / "INDEX.md").exists() else ""
    graph = json.loads((tmp / ".hub/graph.json").read_text()) if (tmp / ".hub/graph.json").exists() else {}
    check("default run refreshes INDEX.md and graph.json",
          with_index.returncode == 0 and "ACT-002" in index and "ACT-001" in graph.get("entities", {}),
          with_index.stdout + with_index.stderr)


def git(repo, *args):
    return subprocess.run(["git", "-c", "user.name=Hub Test", "-c", "user.email=hub-test@example.invalid",
                           "-c", "commit.gpgsign=false", *args],
                          cwd=repo, capture_output=True, text=True, check=True)


def design_snapshot(tmp):
    """Every file under the hub (minus .git) mapped to its bytes."""
    return {p.relative_to(tmp): p.read_bytes() for p in sorted(tmp.rglob("*"))
            if p.is_file() and ".git" not in p.relative_to(tmp).parts}


def renumber(tmp, old, new_, *extra):
    return subprocess.run([sys.executable, str(RENUMBER), "--root", str(tmp), "--old", old, "--new", new_, *extra],
                          check=False, capture_output=True, text=True)


with tempfile.TemporaryDirectory() as d:
    tmp = Path(d) / "hub"

    # --- next_id: .hub/counters.json is a high-water mark, so deleted IDs are never reused ---
    fresh_hub(tmp)
    new(tmp, "cmp", "Billing Service")
    new(tmp, "cmp", "Ledger")
    counters = json.loads((tmp / ".hub/counters.json").read_text())
    check("new_entity.py records allocated IDs in .hub/counters.json",
          counters == {"CMP": 2}, str(counters))
    (tmp / "design/02-logical/components/CMP-002-ledger.md").unlink()
    check("next_id skips a deleted ID remembered by .hub/counters.json (no git needed)",
          next_id(tmp / "design", "CMP") == "CMP-003", next_id(tmp / "design", "CMP"))
    p = created(new(tmp, "cmp", "Gateway"), tmp)
    check("new_entity.py allocates CMP-003 after CMP-002 was deleted",
          p is not None and p.name == "CMP-003-gateway.md", str(p))
    check(".hub/counters.json advances to 3",
          json.loads((tmp / ".hub/counters.json").read_text()).get("CMP") == 3)
    (tmp / ".hub/counters.json").write_text(json.dumps({"CMP": 9}) + "\n")
    check("next_id respects a higher .hub/counters.json mark",
          next_id(tmp / "design", "CMP") == "CMP-010", next_id(tmp / "design", "CMP"))
    (tmp / ".hub/counters.json").unlink()
    check("next_id works cleanly when .hub/counters.json does not exist yet",
          next_id(tmp / "design", "CMP") == "CMP-004", next_id(tmp / "design", "CMP"))
    def missing_counters(hub_root, counters):
        id_re = re.compile(r"^([A-Z]{3})-(\d+)\b")
        return [
            p.name for p in sorted((hub_root / "design").rglob("*.md"))
            if (m := id_re.match(p.name)) and m.group(1) != "SYS"
            and counters.get(m.group(1), 0) < int(m.group(2))
        ]

    repo_counters = load_counters(ROOT)
    root_missing = missing_counters(ROOT, repo_counters)
    check("root .hub/counters.json is valid and covers every non-singleton entity in design/",
          (ROOT / ".hub/counters.json").is_file() and "SYS" not in repo_counters and not root_missing,
          f"counters={repo_counters}, missing={root_missing}")
    example_root = ROOT / "examples/billing-mvp"
    example_counters = load_counters(example_root)
    example_missing = missing_counters(example_root, example_counters)
    check("examples/billing-mvp/.hub/counters.json covers every non-singleton entity",
          example_counters.get("CMP", 0) >= 1 and example_counters.get("REV", 0) >= 3
          and "SYS" not in example_counters and not example_missing,
          f"counters={example_counters}, missing={example_missing}")

    # --- --altitude and altitude derived from --target ---
    fresh_hub(tmp)
    new(tmp, "cmp", "Billing Service")

    def altitude_of(proc):
        p = created(proc, tmp)
        return parse_frontmatter(p)[0]["altitude"] if p else f"not created: {proc.stdout}{proc.stderr}"
    got = altitude_of(new(tmp, "rev", "Context Review", "--target", "SYS-001"))
    check("rev --target SYS-001 gets altitude: context", got == "context", got)
    proc = new(tmp, "qst", "Story Question", "--target", "STR-001")
    got = altitude_of(proc)
    check("qst --target STR-001 gets altitude: execution (from the schema)", got == "execution", got)
    if created(proc, tmp):
        created(proc, tmp).unlink()  # STR-001 does not exist here, so the link would be broken
    got = altitude_of(new(tmp, "rev", "Component Review", "--target", "CMP-001"))
    check("rev --target CMP-001 gets altitude: logical", got == "logical", got)
    got = altitude_of(new(tmp, "adr", "Foundation Decision", "--altitude", "foundation"))
    check("--altitude sets a governance entity's altitude", got == "foundation", got)
    got = altitude_of(new(tmp, "rev", "ADR Review", "--target", "ADR-001"))
    check("--target on a governance entity reads the target file's altitude", got == "foundation", got)
    got = altitude_of(new(tmp, "rev", "Override", "--target", "SYS-001", "--altitude", "execution"))
    check("explicit --altitude wins over --target", got == "execution", got)
    got = altitude_of(new(tmp, "spk", "Plain Spike"))
    check("governance entity without --target keeps the template altitude", got == "logical", got)
    p = created(new(tmp, "rev", "Comment Gone", "--target", "SYS-001"), tmp)
    check("derived altitude drops the template's altitude hint comment",
          p is not None and "altitude: context\n" in p.read_text(), p.read_text() if p else "")
    bad = new(tmp, "cmp", "Wrong Altitude", "--altitude", "execution")
    check("--altitude that contradicts a fixed-altitude type fails",
          bad.returncode == 1 and "altitude is always 'logical'" in bad.stderr, bad.stdout + bad.stderr)
    got = altitude_of(new(tmp, "cmp", "Right Altitude", "--altitude", "logical"))
    check("--altitude that matches a fixed-altitude type is accepted", got == "logical", got)
    p = created(new(tmp, "rfc", "Split Billing", "--target", "CMP-001"), tmp)
    fm = parse_frontmatter(p)[0] if p else {}
    check("rfc --target uncomments affects: and derives altitude",
          fm.get("links", {}).get("affects") == ["CMP-001"] and fm.get("altitude") == "logical", str(fm))
    check("entities created with --altitude/--target pass validate.py", hub_errors(tmp) == [],
          "; ".join(hub_errors(tmp)))

    # --- Schema check before anything is written ---
    fresh_hub(tmp)
    new(tmp, "cmp", "Billing Service")
    before = design_snapshot(tmp)
    for label, args in [
        ("bad --owner without @", ["--type", "adr", "--title", "Use Postgres", "--owner", "zach"]),
        ("whitespace-only --title", ["--type", "act", "--title", "   "]),
        ("tab in --title", ["--type", "act", "--title", "Tab\there"]),
        ("control char in --title", ["--type", "act", "--title", "Bell\x07"]),
        ("U+2028 in --title", ["--type", "act", "--title", "Line Sep"]),
        ("U+2029 in --title", ["--type", "act", "--title", "Para Sep"]),
        ("control char in --owner", ["--type", "act", "--title", "Admin", "--owner", "@ok\x1b"]),
        ("--parent of a type the schema forbids", ["--type", "cmp", "--title", "Gateway", "--parent", "EPC-001"]),
    ]:
        proc = subprocess.run([sys.executable, str(SCRIPT), "--root", str(tmp), *args],
                              check=False, capture_output=True, text=True)
        check(f"{label} fails before writing any file or index",
              proc.returncode == 1 and proc.stderr.startswith("ERROR") and design_snapshot(tmp) == before,
              proc.stdout + proc.stderr)
    proc = new(tmp, "adr", "Use Postgres", "--owner", "zach")
    check("schema failure names the field", "[owner]" in proc.stderr and "nothing was written" in proc.stderr,
          proc.stderr)

    # --- CRLF templates ---
    crlf = (ROOT / ".hub/templates/question.md").read_text().replace("\n", "\r\n")
    out = render_template(crlf, "QST-001", "CRLF Question", "2026-12-01", owner="@acme", parent=None,
                          target="STR-001", altitude="execution")
    tmp_md = Path(d) / "crlf.md"
    tmp_md.write_bytes(out.encode())
    fm, err = parse_frontmatter(tmp_md)
    check("render_template handles a CRLF template",
          err is None and fm["id"] == "QST-001" and fm["title"] == "CRLF Question" and fm["owner"] == "@acme"
          and fm["altitude"] == "execution" and fm["links"]["affects"] == ["STR-001"] and "\r\n" in out
          and "\n" not in out.replace("\r\n", ""), err or str(fm))
    fresh_hub(tmp)
    for t in (tmp / ".hub/templates").glob("*.md"):
        t.write_bytes(t.read_text().replace("\n", "\r\n").encode())
    p = created(new(tmp, "act", "CRLF Actor"), tmp)
    check("new_entity.py creates a valid file from CRLF templates", p is not None and hub_errors(tmp) == [],
          "; ".join(hub_errors(tmp)))

    # --- scripts/renumber.py ---
    def renumber_hub():
        fresh_hub(tmp)
        new(tmp, "cmp", "Billing Service")
        new(tmp, "cmp", "Ledger")
        new(tmp, "dom", "Invoice", "--parent", "CMP-001")
        new(tmp, "ctr", "Invoice API")
        new(tmp, "rev", "Billing Review", "--target", "CMP-001")
        ledger = tmp / "design/02-logical/components/CMP-002-ledger.md"
        ledger.write_text(ledger.read_text().replace(
            "## Responsibilities\n-",
            "## Responsibilities\n- Posts entries for CMP-001; see [billing](CMP-001-billing-service.md).\n"
            "- Not CMP-0010, XCMP-001, CMP-001a or CMP-001-legacy.\n- Calls `CMP-001` via CTR-001."))
        ctr = tmp / "design/02-logical/contracts/CTR-001-invoice-api.md"
        ctr.write_text(ctr.read_text().replace("# spec: {{ID}}-<slug>.openapi.yaml",
                                               "spec: CTR-001-invoice-api.openapi.yaml")
                       .replace("# spec: CTR-001-<slug>.openapi.yaml", "spec: CTR-001-invoice-api.openapi.yaml"))
        (ctr.parent / "CTR-001-invoice-api.openapi.yaml").write_text(
            "openapi: 3.1.0\ninfo:\n  title: CTR-001 Invoice API\n  version: '1'\npaths: {}\n")
        return ledger

    ledger = renumber_hub()
    check("renumber fixture validates", hub_errors(tmp) == [], "; ".join(hub_errors(tmp)))
    before = design_snapshot(tmp)
    dry = renumber(tmp, "CMP-001", "CMP-005", "--dry-run")
    check("--dry-run prints the plan and changes nothing",
          dry.returncode == 0 and "Would rename design/02-logical/components/CMP-001-billing-service.md -> "
          "design/02-logical/components/CMP-005-billing-service.md" in dry.stdout
          and "Would update design/02-logical/components/CMP-002-ledger.md" in dry.stdout
          and design_snapshot(tmp) == before and not (tmp / "INDEX.md").exists(), dry.stdout + dry.stderr)

    proc = renumber(tmp, "CMP-001", "CMP-005", "--no-index")
    comp = tmp / "design/02-logical/components"
    moved = comp / "CMP-005-billing-service.md"
    check("renumber renames the entity file", proc.returncode == 0 and moved.exists()
          and not (comp / "CMP-001-billing-service.md").exists(), proc.stdout + proc.stderr)
    check("renumber rewrites the entity's own id and heading",
          moved.exists() and parse_frontmatter(moved)[0]["id"] == "CMP-005" and "# CMP-005: Billing Service"
          in moved.read_text())
    dom = next((tmp / "design/02-logical/domain-models").glob("DOM-001-*.md"))
    rev = next((tmp / "design/governance/reviews").glob("REV-001-*.md"))
    check("renumber rewrites frontmatter links",
          parse_frontmatter(dom)[0]["links"]["parent"] == ["CMP-005"]
          and parse_frontmatter(rev)[0]["links"]["affects"] == ["CMP-005"])
    text = ledger.read_text()
    check("renumber rewrites prose mentions and Markdown links to the file",
          "Posts entries for CMP-005; see [billing](CMP-005-billing-service.md)." in text
          and "Calls `CMP-005` via CTR-001." in text, text)
    check("renumber leaves CMP-0010, XCMP-001, CMP-001a and CMP-001-legacy alone",
          "Not CMP-0010, XCMP-001, CMP-001a or CMP-001-legacy." in text, text)
    check("--no-index skips the index", not (tmp / "INDEX.md").exists())
    check("hub passes validate.py after renumbering a component", hub_errors(tmp) == [], "; ".join(hub_errors(tmp)))
    check("renumber advances .hub/counters.json to 5",
          json.loads((tmp / ".hub/counters.json").read_text()).get("CMP") == 5)
    moved.unlink()
    check("next_id does not reuse a renumbered-then-deleted ID",
          next_id(tmp / "design", "CMP") == "CMP-006", next_id(tmp / "design", "CMP"))
    bad_reuse = renumber(tmp, "CMP-002", "CMP-004")
    check("renumber refuses a --new ID at or below .hub/counters.json high-water mark",
          bad_reuse.returncode == 1 and "high-water mark" in bad_reuse.stderr, bad_reuse.stdout + bad_reuse.stderr)
    # Restore CMP-005 for the contract test below
    renumber_hub()
    renumber(tmp, "CMP-001", "CMP-005", "--no-index")
    ledger = tmp / "design/02-logical/components/CMP-002-ledger.md"

    proc = renumber(tmp, "CTR-001", "CTR-004")
    cdir = tmp / "design/02-logical/contracts"
    new_ctr = cdir / "CTR-004-invoice-api.md"
    fm = parse_frontmatter(new_ctr)[0] if new_ctr.exists() else {}
    check("renumber renames a contract and its spec file and updates spec:",
          proc.returncode == 0 and fm.get("spec") == "CTR-004-invoice-api.openapi.yaml"
          and (cdir / "CTR-004-invoice-api.openapi.yaml").exists()
          and not (cdir / "CTR-001-invoice-api.openapi.yaml").exists()
          and "title: CTR-004 Invoice API" in (cdir / "CTR-004-invoice-api.openapi.yaml").read_text(),
          proc.stdout + proc.stderr + str(fm))
    check("renumber rewrites references to the contract in other files", "via CTR-004." in ledger.read_text())
    index = (tmp / "INDEX.md").read_text() if (tmp / "INDEX.md").exists() else ""
    graph = json.loads((tmp / ".hub/graph.json").read_text()) if (tmp / ".hub/graph.json").exists() else {}
    check("renumber regenerates INDEX.md and graph.json by default",
          "CTR-004" in index and "CTR-001" not in index and "CTR-004" in graph.get("entities", {})
          and "CMP-005" in graph.get("entities", {}), proc.stdout + proc.stderr)
    check("hub passes validate.py after renumbering a contract", hub_errors(tmp) == [], "; ".join(hub_errors(tmp)))

    renumber_hub()
    before = design_snapshot(tmp)
    for label, old, new_id, needle in [
        ("SYS-001", "SYS-001", "SYS-002", "singleton"),
        ("a different prefix", "CMP-002", "CTR-009", "different entity types"),
        ("an ID that is already taken", "CMP-002", "CMP-001", "already exists"),
        ("an ID with no file", "CMP-099", "CMP-100", "does not exist"),
        ("the same ID twice", "CMP-002", "CMP-002", "same ID"),
        ("a malformed ID", "CMP-2", "CMP-003", "not an entity ID"),
    ]:
        proc = renumber(tmp, old, new_id)
        check(f"renumber refuses {label}", proc.returncode == 1 and needle in proc.stderr
              and design_snapshot(tmp) == before, proc.stdout + proc.stderr)
    dup = comp / "CMP-002-ledger-copy.md"
    dup.write_text(ledger.read_text())
    proc = renumber(tmp, "CMP-002", "CMP-007")
    check("renumber refuses an ID that names two files", proc.returncode == 1 and "more than one file" in proc.stderr,
          proc.stdout + proc.stderr)
    dup.unlink()
    (comp / "CMP-001-billing-service.md").rename(comp / "billing.md")
    proc = renumber(tmp, "CMP-002", "CMP-001")
    check("renumber refuses a new ID already used in another file's id:",
          proc.returncode == 1 and "already exists" in proc.stderr, proc.stdout + proc.stderr)

print(f"\n{sum(results)}/{len(results)} as expected")
sys.exit(0 if all(results) else 1)
