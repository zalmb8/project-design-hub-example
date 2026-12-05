#!/usr/bin/env python3
"""Check scripts/check_diff.py (protected-design diff guard) against throwaway git repositories.

Each case builds a repo with the real .hub/schema.json, commits a base design/ tree on `main`,
applies a change on a `feature` branch (or leaves it in the working tree) and runs the guard as
a subprocess, asserting its exit code and, where it matters, a substring of its output.

Needs requirements-dev.txt and git. Run: python3 tests/test_check_diff.py
Exits 1 if any case does not give the expected result.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check_diff.py"

CMP = "design/02-logical/components/CMP-001-billing.md"
NFR = "design/00-foundations/guardrails/NFR-001-auth.md"
ADR = "design/governance/decisions/ADR-001-postgres.md"
SYS = "design/01-context/system-context.md"
GLOSSARY = "design/00-foundations/glossary.md"
CTR = "design/02-logical/contracts/CTR-001-invoice-api.md"
CTR_SPEC = "design/02-logical/contracts/CTR-001-invoice-api.openapi.yaml"


def doc(eid, typ, status, body="Body text.\n", updated="2026-11-30", extra=""):
    return (f"---\nid: {eid}\ntype: {typ}\ntitle: \"{eid} title\"\naltitude: logical\n"
            f"status: {status}\nowner: \"@team\"\nupdated: {updated}\n{extra}---\n\n# {eid}\n\n{body}")


BASE_FILES = {
    CMP: doc("CMP-001", "cmp", "approved"),
    NFR: doc("NFR-001", "nfr", "active"),
    ADR: doc("ADR-001", "adr", "accepted"),
    SYS: doc("SYS-001", "sys", "approved"),
    GLOSSARY: "# Glossary\n\n- **Invoice**: a bill.\n",
    CTR: doc("CTR-001", "ctr", "approved", extra="spec: CTR-001-invoice-api.openapi.yaml\n"),
    CTR_SPEC: "openapi: 3.1.0\ninfo:\n  title: Invoice API\n  version: 1.0.0\npaths: {}\n",
    "design/02-logical/components/CMP-002-draft.md": doc("CMP-002", "cmp", "draft"),
    "design/02-logical/components/CMP-003-review.md": doc("CMP-003", "cmp", "in_review"),
    "design/governance/questions/QST-001-open.md": doc("QST-001", "qst", "open"),
}


def run(cmd, cwd, env=None, check=True):
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=env, check=False)
    if check and proc.returncode != 0:
        raise RuntimeError(f"{cmd} failed: {proc.stderr}")
    return proc


def git(repo, *args):
    return run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                "-c", "commit.gpgsign=false", *args], repo)


def write(repo, files):
    for rel, text in files.items():
        path = repo / rel
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def make_repo(tmp):
    repo = Path(tmp) / "hub"
    (repo / ".hub").mkdir(parents=True)
    shutil.copy(ROOT / ".hub" / "schema.json", repo / ".hub" / "schema.json")
    git(repo, "init", "-q", "-b", "main")
    write(repo, BASE_FILES)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "feature")
    return repo


def guard(repo, *args, env_extra=None):
    env = {k: v for k, v in os.environ.items() if k != "DESIGN_HUB_ALLOW_APPROVED_EDIT"}
    env.update(env_extra or {})
    return run([sys.executable, str(SCRIPT), "--root", str(repo), *args], repo, env=env, check=False)


def change(files=None, renames=(), commit=True):
    def apply(repo):
        for old, new in renames:
            git(repo, "mv", old, new)
        write(repo, files or {})
        if commit:
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "--allow-empty", "-m", "change")
    return apply


def retire(eid, typ, status, new_status, extra="", body="Body text.\n"):
    return doc(eid, typ, new_status, body=body, updated="2026-12-04", extra=extra)


# (name, change, guard args, env, expected exit, expected output substring or None)
CASES = [
    ("approved CMP body edited in place", change({CMP: doc("CMP-001", "cmp", "approved", body="New body.\n")}),
     [], None, 1, "CMP-001 (status 'approved') was modified in place"),
    ("approved CMP frontmatter edited in place",
     change({CMP: doc("CMP-001", "cmp", "approved", updated="2026-12-04")}), [], None, 1, "CMP-001"),
    ("active NFR deleted", change({NFR: None}), [], None, 1, "NFR-001 (status 'active') was deleted"),
    ("accepted ADR edited", change({ADR: doc("ADR-001", "adr", "accepted", body="Changed.\n")}),
     [], None, 1, "ADR-001 (status 'accepted')"),
    ("approved CMP renamed", change(renames=[(CMP, "design/02-logical/components/CMP-001-renamed.md")]),
     [], None, 1, "renamed to design/02-logical/components/CMP-001-renamed.md"),
    ("draft entity edited", change({"design/02-logical/components/CMP-002-draft.md":
                                    doc("CMP-002", "cmp", "approved", body="Rewritten.\n")}), [], None, 0, None),
    ("in_review entity edited", change({"design/02-logical/components/CMP-003-review.md":
                                        doc("CMP-003", "cmp", "in_review", body="Rewritten.\n")}),
     [], None, 0, None),
    ("open QST edited", change({"design/governance/questions/QST-001-open.md":
                                doc("QST-001", "qst", "open", body="More detail.\n")}), [], None, 0, None),
    ("new approved entity added", change({"design/02-logical/components/CMP-004-new.md":
                                          doc("CMP-004", "cmp", "approved")}), [], None, 0, None),
    ("SYS-001 revised in place", change({SYS: doc("SYS-001", "sys", "approved", body="Revised.\n")}),
     [], None, 0, None),
    ("approved CMP retired as superseded", change({CMP: retire("CMP-001", "cmp", "approved", "superseded")}),
     [], None, 0, None),
    ("active NFR retired as deprecated", change({NFR: retire("NFR-001", "nfr", "active", "deprecated")}),
     [], None, 0, None),
    ("retirement that also edits the body",
     change({CMP: retire("CMP-001", "cmp", "approved", "superseded", body="Sneaky edit.\n")}),
     [], None, 1, "being retired as 'superseded'"),
    ("retirement that also edits other frontmatter",
     change({CMP: retire("CMP-001", "cmp", "approved", "superseded", extra="links:\n  governed_by: [NFR-001]\n")}),
     [], None, 1, "being retired"),
    ("retirement that changes the id",
     change({CMP: doc("CMP-009", "cmp", "superseded")}), [], None, 1, "modified in place"),
    ("exempt glossary edited", change({GLOSSARY: "# Glossary\n\n- **Invoice**: a bill sent.\n"}),
     [], None, 0, None),
    ("approved CTR spec document edited", change({CTR_SPEC: BASE_FILES[CTR_SPEC] + "components: {}\n"}),
     [], None, 1, "contract document of CTR-001"),
    ("override flag", change({CMP: doc("CMP-001", "cmp", "approved", body="New body.\n")}),
     ["--allow-approved-edit"], None, 0, "allowed by explicit override"),
    ("override env var", change({NFR: None}), [], {"DESIGN_HUB_ALLOW_APPROVED_EDIT": "1"}, 0, "WARNING:"),
    ("override env var set to 0 does not override", change({NFR: None}), [],
     {"DESIGN_HUB_ALLOW_APPROVED_EDIT": "0"}, 1, None),
    ("missing --base ref", change({CMP: doc("CMP-001", "cmp", "approved", body="New body.\n")}),
     ["--base", "no-such-branch"], None, 2, "does not name a commit"),
    ("uncommitted working-tree edit", change({ADR: doc("ADR-001", "adr", "accepted", body="WIP.\n")}, commit=False),
     ["--working-tree"], None, 1, "ADR-001"),
    ("working tree via --head \"\"", change({ADR: doc("ADR-001", "adr", "accepted", body="WIP.\n")}, commit=False),
     ["--head", ""], None, 1, "ADR-001"),
    ("committed head ignores clean working tree", change({}), [], None, 0, "passed"),
]


def case_unrelated_history(tmp):
    """No merge-base (an orphan branch): falls back to a two-dot diff and still catches the edit."""
    repo = make_repo(tmp)
    git(repo, "checkout", "-q", "--orphan", "orphan")
    write(repo, {CMP: doc("CMP-001", "cmp", "approved", body="Orphan body.\n")})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "orphan")
    proc = guard(repo)
    return proc, 1, "no merge-base"


def case_approved_on_base_after_fork(tmp):
    """A draft approved on main after the branch forked is still protected for that branch."""
    repo = make_repo(tmp)
    draft = "design/02-logical/components/CMP-002-draft.md"
    git(repo, "checkout", "-q", "main")
    write(repo, {draft: doc("CMP-002", "cmp", "approved")})
    git(repo, "commit", "-q", "-am", "approve CMP-002")
    git(repo, "checkout", "-q", "feature")
    write(repo, {draft: doc("CMP-002", "cmp", "draft", body="Edited after approval.\n")})
    git(repo, "commit", "-q", "-am", "edit")
    return guard(repo), 1, "CMP-002 (status 'approved')"


def case_self_exemption_in_schema_is_ignored(tmp):
    """A PR cannot bypass the guard by adding a protected file to exempt_files or stripping contract extensions."""
    repo = make_repo(tmp)
    schema_path = repo / ".hub" / "schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    schema["x-hub"]["exempt_files"].append(CMP)
    schema["x-hub"]["contract_specs"]["extensions"] = []
    schema_path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    write(repo, {
        CMP: doc("CMP-001", "cmp", "approved", body="Sneaky self-exempt edit.\n"),
        CTR_SPEC: BASE_FILES[CTR_SPEC] + "components: {}\n",
    })
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "try to self-exempt")
    proc = guard(repo)
    ok_both = "CMP-001 (status 'approved')" in proc.stdout and "contract document of CTR-001" in proc.stdout
    return proc, 1, "CMP-001 (status 'approved')" if ok_both else "BOTH_VIOLATIONS_EXPECTED"


def main():
    failures = 0
    results = []
    for name, apply, args, env, want_code, want_text in CASES:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            apply(repo)
            proc = guard(repo, *args, env_extra=env)
            results.append((name, proc, want_code, want_text))
    for fn in (case_unrelated_history, case_approved_on_base_after_fork, case_self_exemption_in_schema_is_ignored):
        with tempfile.TemporaryDirectory() as tmp:
            proc, want_code, want_text = fn(tmp)
            results.append((fn.__name__[len("case_"):].replace("_", " "), proc, want_code, want_text))

    for name, proc, want_code, want_text in results:
        output = proc.stdout + proc.stderr
        ok = proc.returncode == want_code and (want_text is None or want_text in output)
        if ok:
            print(f"PASS  {name}")
        else:
            failures += 1
            print(f"FAIL  {name}: exit {proc.returncode} (want {want_code}), "
                  f"want text {want_text!r}\n{output}")
    print(f"\n{len(results) - failures}/{len(results)} cases passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
