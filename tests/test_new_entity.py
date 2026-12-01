#!/usr/bin/env python3
"""Check scripts/new_entity.py against a temp copy of the hub.

Covers sequential IDs, title escaping, --parent/--target/--owner, singleton SYS-001
protection, and the automatic index refresh. Every file it creates must also pass
scripts/validate.py.

Needs requirements-dev.txt. Run: python3 tests/test_new_entity.py
Exits 1 if any case does not give the expected result.
"""
import json, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from new_entity import TEMPLATES  # noqa: E402
from validate import parse_frontmatter, validate  # noqa: E402

SCRIPT = ROOT / "scripts" / "new_entity.py"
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
    return subprocess.run(cmd, capture_output=True, text=True)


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

print(f"\n{sum(results)}/{len(results)} as expected")
sys.exit(0 if all(results) else 1)
