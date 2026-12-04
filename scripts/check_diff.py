#!/usr/bin/env python3
"""Protected-design diff guard: refuse in-place edits to approved, active or accepted entities.

AGENTS.md section 5 says an `approved` (or `active` NFR, or `accepted` governance) entity is
never silently edited: open a QST/RFC/REV, or supersede it with a new entity. This script
enforces that on a diff. It lists the files under design/ that changed between --base and
--head and, for each entity that was modified, renamed or deleted, reads its frontmatter as it
stood on the base side. If that status is protected, the change is a violation unless it is:

  * the singleton SYS-001, which is revised in place (Decision 2), or
  * a retirement: the file still exists, keeps its id and type, its new status is
    `superseded` or `deprecated`, and nothing but `status` and `updated` changed.

The base side is read at both the merge-base and the tip of --base. An entity counts as
protected if it is protected at either, so a branch cannot edit a file that was still a draft
when it forked but has since been approved on the base branch.

A CTR's OpenAPI/AsyncAPI document (x-hub.contract_specs) is guarded with its CTR: editing or
deleting it is a violation when the CTR is protected, retirement included.

New files, exempt prose anchors (x-hub.exempt_files) and other non-entity files are ignored.

Override: --allow-approved-edit or DESIGN_HUB_ALLOW_APPROVED_EDIT=1 turns violations into
warnings (CI sets the variable when the pull request carries the `allow-approved-edit` label).

Exit codes: 0 clean (or overridden), 1 violations, 2 usage or git error (such as a bad --base).

Examples:
    python3 scripts/check_diff.py                          # main...HEAD
    python3 scripts/check_diff.py --base origin/main       # what CI runs on a pull request
    python3 scripts/check_diff.py --working-tree           # main vs uncommitted working tree
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

try:
    import yaml
except ModuleNotFoundError as exc:
    sys.exit(f"ERROR: Missing Python dependency '{exc.name}'. Install dev dependencies with:\n"
             "  make setup   (or: pip install -r requirements-dev.txt)")

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:  # Reuse the validator's strict loader (duplicate keys are errors) and delimiter rule.
    from validate import DELIMITER, UniqueKeyLoader
except ImportError:  # pragma: no cover - validate.py is always beside this file in the hub
    import re

    DELIMITER = re.compile(r"---[ \t]*")
    UniqueKeyLoader = yaml.SafeLoader  # type: ignore[misc,assignment]

PROTECTED = {"approved", "active", "accepted"}
RETIRED = {"superseded", "deprecated"}
RETIREMENT_FIELDS = {"status", "updated"}
OVERRIDE_ENV = "DESIGN_HUB_ALLOW_APPROVED_EDIT"
DEFAULT_CONTRACT_EXTS = [".openapi.yaml", ".openapi.yml", ".openapi.json",
                         ".asyncapi.yaml", ".asyncapi.yml", ".asyncapi.json"]


class GitError(Exception):
    pass


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(["git", "-C", str(root), *args], check=False, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc


def resolve_commit(root: Path, ref: str, flag: str) -> str:
    proc = git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise GitError(f"{flag} '{ref}' does not name a commit in {root}. "
                       "In CI, check out with fetch-depth: 0 so the base branch is available.")
    return proc.stdout.strip()


def show(root: Path, commit: str | None, path: str) -> str | None:
    """A file's text at a commit, or in the working tree when commit is None; None if absent."""
    if commit is None:
        file = root / path
        return file.read_bytes().decode("utf-8") if file.is_file() else None
    proc = subprocess.run(["git", "-C", str(root), "show", f"{commit}:{path}"], check=False, capture_output=True)
    return proc.stdout.decode("utf-8") if proc.returncode == 0 else None


def split_frontmatter(text: str) -> tuple[dict[str, Any] | None, str]:
    """(frontmatter mapping or None, body). Line endings are normalised so CRLF vs LF is no edit."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not lines or not DELIMITER.fullmatch(lines[0]):
        return None, text
    end = next((i for i in range(1, len(lines)) if DELIMITER.fullmatch(lines[i])), None)
    if end is None:
        return None, text
    try:
        data = yaml.load("\n".join(lines[1:end]) + "\n", Loader=UniqueKeyLoader)
    except yaml.YAMLError:
        data = None
    return (data if isinstance(data, dict) else None), "\n".join(lines[end + 1:])


def changed_files(root: Path, diff_base: str, head: str | None) -> list[tuple[str, str, str | None]]:
    """(status letter, old path, new path or None) for each changed file under design/."""
    args = ["diff", "--name-status", "-M", "-z", diff_base]
    if head is not None:
        args.append(head)
    out = git(root, *args, "--", "design/").stdout
    parts = out.split("\0")
    entries: list[tuple[str, str, str | None]] = []
    i = 0
    while i < len(parts) and parts[i]:
        code = parts[i][0]
        if code in "RC":
            entries.append((code, parts[i + 1], parts[i + 2]))
            i += 3
        else:
            entries.append((code, parts[i + 1], None))
            i += 2
    return entries


def load_xhub(root: Path, base_commits: list[str]) -> dict[str, Any]:
    """Load x-hub from the base commit's .hub/schema.json so a PR cannot exempt itself."""
    for commit in reversed(base_commits):  # prefer base_tip, then merge-base
        text = show(root, commit, ".hub/schema.json")
        if text is not None:
            try:
                return json.loads(text).get("x-hub", {})
            except ValueError:
                continue
    try:
        return json.loads((root / ".hub" / "schema.json").read_text(encoding="utf-8")).get("x-hub", {})
    except (OSError, ValueError):
        return {}


REMEDY = ("Approved designs are not edited in place (AGENTS.md section 5): open a QST, RFC or REV, "
          "or create a new entity with `supersedes` and retire this one. If this edit is "
          f"intentionally authorized, rerun with --allow-approved-edit (or {OVERRIDE_ENV}=1, "
          "set in CI by the `allow-approved-edit` pull request label).")


def check(root: Path, base: str, head: str | None) -> tuple[list[str], list[str]]:
    """(violations, notes) for the design/ changes between base and head (None = working tree)."""
    base_tip = resolve_commit(root, base, "--base")
    head_commit = resolve_commit(root, head, "--head") if head is not None else None
    notes: list[str] = []
    mb = git(root, "merge-base", base_tip, head_commit or "HEAD", check=False)
    if mb.returncode == 0 and mb.stdout.strip():
        diff_base = mb.stdout.strip()
    else:
        diff_base = base_tip
        notes.append(f"no merge-base between '{base}' and '{head or 'the working tree'}'; "
                     f"diffing against '{base}' directly.")
    base_commits = [diff_base] if diff_base == base_tip else [diff_base, base_tip]

    xhub = load_xhub(root, base_commits)
    exempt = set(xhub.get("exempt_files", []))
    contract_exts = xhub.get("contract_specs", {}).get("extensions", DEFAULT_CONTRACT_EXTS)

    def protected_base(path: str) -> tuple[str, dict[str, Any], str] | None:
        """(status, frontmatter, body) on the base side if protected at any base commit."""
        found = None
        for commit in base_commits:
            text = show(root, commit, path)
            if text is None:
                continue
            fm, body = split_frontmatter(text)
            if fm and str(fm.get("status")) in PROTECTED:
                if fm.get("type") == "sys" or fm.get("id") == "SYS-001":
                    return None
                found = found or (str(fm["status"]), fm, body)
        return found

    violations: list[str] = []
    for code, old, new in changed_files(root, diff_base, head):
        if code == "A" or old in exempt:
            continue
        verb = {"M": "modified", "D": "deleted", "R": f"renamed to {new} and"}.get(code, "changed")
        spec_verb = {"R": f"renamed to {new}"}.get(code, verb)
        if code == "C":
            continue  # a copy leaves the original untouched; the copy is a new file
        spec_ext = next((e for e in contract_exts if old.endswith(e)), None)
        if spec_ext:
            ctr = old[: -len(spec_ext)] + ".md"
            prot = protected_base(ctr)
            if prot:
                violations.append(
                    f"{old}: contract document of {prot[1].get('id', ctr)} (status '{prot[0]}') was "
                    f"{spec_verb} in place. " + REMEDY)
            continue
        if not old.endswith(".md"):
            continue
        prot = protected_base(old)
        if not prot:
            continue
        status, base_fm, base_body = prot
        eid = base_fm.get("id", old)
        if code != "D":
            head_text = show(root, head_commit, new or old)
            head_fm, head_body = split_frontmatter(head_text or "")
            if head_fm and retirement_ok(base_fm, base_body, head_fm, head_body):
                continue
            if head_fm and str(head_fm.get("status")) in RETIRED and head_fm.get("id") == eid:
                violations.append(
                    f"{old}: {eid} (status '{status}') is being retired as '{head_fm.get('status')}', "
                    "but more than status/updated changed. A retirement may change only `status` "
                    "and `updated`; put revised content in the superseding entity. " + REMEDY)
                continue
        violations.append(f"{old}: {eid} (status '{status}') was {verb} in place. " + REMEDY)
    return violations, notes


def retirement_ok(base_fm: dict[str, Any], base_body: str, head_fm: dict[str, Any], head_body: str) -> bool:
    if str(head_fm.get("status")) not in RETIRED:
        return False
    if head_fm.get("id") != base_fm.get("id") or head_fm.get("type") != base_fm.get("type"):
        return False
    strip = lambda fm: {k: v for k, v in fm.items() if k not in RETIREMENT_FIELDS}
    return strip(head_fm) == strip(base_fm) and head_body == base_body


def env_override() -> bool:
    return os.environ.get(OVERRIDE_ENV, "").strip().lower() in {"1", "true", "yes"}


def main(argv: list[str] | None = None) -> int:
    default_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", default="main", help="ref the change is compared against (default: main)")
    parser.add_argument("--head", default="HEAD",
                        help="ref holding the change (default: HEAD); pass \"\" for the working tree")
    parser.add_argument("--working-tree", action="store_true",
                        help="compare --base with the working tree instead of a commit (same as --head \"\")")
    parser.add_argument("--root", type=Path, default=default_root, help="repository root (default: this repo)")
    parser.add_argument("--allow-approved-edit", action="store_true",
                        help=f"report violations as warnings and exit 0 (also: {OVERRIDE_ENV}=1)")
    args = parser.parse_args(argv)
    head = None if args.working_tree or args.head == "" else args.head

    try:
        violations, notes = check(args.root.resolve(), args.base, head)
    except GitError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    for note in notes:
        print(f"NOTE: {note}")

    target = f"{args.base}...{head or 'working tree'}"
    if not violations:
        print(f"Protected-design diff guard passed ({target}).")
        return 0
    if args.allow_approved_edit or env_override():
        for v in violations:
            print(f"WARNING: {v}")
        print(f"Protected-design diff guard: {len(violations)} in-place edit(s) of protected entities "
              f"allowed by explicit override ({target}).")
        return 0
    for v in violations:
        print(f"ERROR: {v}")
    print(f"Protected-design diff guard failed: {len(violations)} violation(s) ({target}).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
