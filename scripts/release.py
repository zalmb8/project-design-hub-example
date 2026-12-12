#!/usr/bin/env python3
"""Enforced release tooling for the Project Design Hub framework.

Replaces manual double-checking with mechanical guards:
  - `prepare <X.Y.Z>`: verifies clean main == origin/main, strict monotonic semver above all
    existing v* tags (local and remote), creates `release/v<X.Y.Z>`, and updates pyproject.toml,
    setup.py, and src/design_hub/__init__.py in sync.
  - `tag <X.Y.Z>`: verifies clean main == origin/main, all three version files match <X.Y.Z>,
    the tag is strictly newer than existing v* tags and unused locally/remotely, and the
    `validate` CI check succeeded on HEAD before creating and pushing the annotated tag.
  - `verify-tag <vX.Y.Z>`: run by `.github/workflows/release.yml` on tag push to block GitHub
    Release publication unless the tag matches all three package version files and sits on main.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
TAG_RE = re.compile(r"^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")

PYPROJECT_REL = "pyproject.toml"
SETUP_REL = "setup.py"
INIT_REL = "src/design_hub/__init__.py"

PYPROJECT_VER_RE = re.compile(r'(?m)^(version\s*=\s*")([^"]+)(")')
SETUP_VER_RE = re.compile(r'(?m)^(\s*version=")([^"]+)(",)')
INIT_VER_RE = re.compile(r'(?m)^(__version__\s*=\s*")([^"]+)(")')

REQUIRED_CI_CHECK = "validate"


def parse_semver(text: str) -> tuple[int, int, int]:
    """Parse strict X.Y.Z semantic version (no leading 'v', no leading zeros)."""
    if text.startswith("v") and SEMVER_RE.match(text[1:]):
        raise ValueError(f"Invalid version {text!r}: omit the leading 'v' (use {text[1:]!r}).")
    m = SEMVER_RE.match(text)
    if not m:
        raise ValueError(f"Invalid semantic version {text!r}: expected X.Y.Z (e.g. 0.3.0).")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def parse_tag(tag: str) -> str:
    """Parse strict vX.Y.Z tag and return X.Y.Z."""
    m = TAG_RE.match(tag)
    if not m:
        raise ValueError(f"Invalid release tag {tag!r}: expected vX.Y.Z (e.g. v0.3.0).")
    return f"{m.group(1)}.{m.group(2)}.{m.group(3)}"


def read_versions(root: Path) -> dict[str, str]:
    """Read package versions from pyproject.toml, setup.py, and src/design_hub/__init__.py."""
    specs = (
        (PYPROJECT_REL, PYPROJECT_VER_RE),
        (SETUP_REL, SETUP_VER_RE),
        (INIT_REL, INIT_VER_RE),
    )
    versions: dict[str, str] = {}
    for rel, pattern in specs:
        path = root / rel
        if not path.is_file():
            raise FileNotFoundError(f"Missing version file: {path}")
        text = path.read_text(encoding="utf-8")
        m = pattern.search(text)
        if not m:
            raise ValueError(f"Could not find version declaration in {rel}.")
        versions[rel] = m.group(2)
    return versions


def assert_version_parity(root: Path) -> str:
    """Ensure all three package version files declare the same valid semver string."""
    versions = read_versions(root)
    unique = set(versions.values())
    if len(unique) != 1:
        summary = ", ".join(f"{k}={v!r}" for k, v in versions.items())
        raise ValueError(f"Version mismatch across package files: {summary}")
    version = next(iter(unique))
    parse_semver(version)
    return version


def write_version(root: Path, new_version: str) -> list[str]:
    """Update pyproject.toml, setup.py, and src/design_hub/__init__.py to new_version."""
    parse_semver(new_version)
    specs = (
        (PYPROJECT_REL, PYPROJECT_VER_RE),
        (SETUP_REL, SETUP_VER_RE),
        (INIT_REL, INIT_VER_RE),
    )
    updated: list[str] = []
    for rel, pattern in specs:
        path = root / rel
        text = path.read_text(encoding="utf-8")
        new_text, count = pattern.subn(rf"\g<1>{new_version}\g<3>", text, count=1)
        if count != 1:
            raise ValueError(f"Expected 1 version declaration in {rel}, replaced {count}.")
        path.write_text(new_text, encoding="utf-8")
        updated.append(rel)

    verified = assert_version_parity(root)
    if verified != new_version:
        raise RuntimeError(f"Post-write verification failed: expected {new_version}, got {verified}.")
    return updated


def highest_semver_tag(tags: list[str]) -> str | None:
    """Return the highest vX.Y.Z tag from a list of tag names, or None."""
    valid = [t for t in tags if TAG_RE.match(t)]
    if not valid:
        return None
    return max(valid, key=lambda t: parse_semver(t[1:]))


def validate_next_version(
    new_version: str,
    *,
    current_version: str,
    existing_tags: list[str],
    require_above_current: bool = True,
) -> None:
    """Verify new_version is valid semver, unused as a tag, and strictly monotonic."""
    new_tuple = parse_semver(new_version)
    current_tuple = parse_semver(current_version)
    if require_above_current and new_tuple <= current_tuple:
        raise ValueError(
            f"New version {new_version} must be strictly greater than current version {current_version}."
        )
    tag = f"v{new_version}"
    if tag in existing_tags:
        raise ValueError(f"Release tag {tag} already exists (release tags are immutable).")
    highest = highest_semver_tag(existing_tags)
    if highest is not None and new_tuple <= parse_semver(highest[1:]):
        raise ValueError(
            f"New version {new_version} must be strictly greater than the highest existing tag {highest}."
        )


def _run_git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(
        ["git", *args],
        cwd=str(root),
        text=True,
        capture_output=True,
        check=False,
    )
    if check and res.returncode != 0:
        detail = (res.stderr or res.stdout).strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {detail}")
    return res


def list_semver_tags(root: Path) -> list[str]:
    """Return all local vX.Y.Z tags sorted ascending."""
    res = _run_git(root, "tag", "-l", "v*")
    tags = [line.strip() for line in res.stdout.splitlines() if TAG_RE.match(line.strip())]
    return sorted(tags, key=lambda t: parse_semver(t[1:]))


def _check_clean_tracked_tree(root: Path) -> None:
    res = _run_git(root, "status", "--porcelain", "--untracked-files=no")
    if res.stdout.strip():
        raise ValueError(
            "Working tree has uncommitted changes to tracked files. Commit or stash them first:\n"
            + res.stdout.rstrip()
        )


def _current_branch(root: Path) -> str:
    return _run_git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def _rev_parse(root: Path, ref: str) -> str:
    return _run_git(root, "rev-parse", ref).stdout.strip()


def _check_remote_tag_absent(root: Path, tag: str) -> None:
    res = _run_git(root, "ls-remote", "--tags", "origin", f"refs/tags/{tag}")
    if res.stdout.strip():
        raise ValueError(f"Release tag {tag} already exists on origin (release tags are immutable).")


def _check_ci_green_on_head(root: Path, head_sha: str) -> None:
    if not shutil.which("gh"):
        raise RuntimeError(
            "GitHub CLI (`gh`) is required to verify CI passed on HEAD "
            "(pass --skip-ci-check only if you have verified CI separately)."
        )
    res = subprocess.run(
        ["gh", "api", f"repos/{{owner}}/{{repo}}/commits/{head_sha}/check-runs"],
        cwd=str(root),
        text=True,
        capture_output=True,
        check=False,
    )
    if res.returncode != 0:
        detail = (res.stderr or res.stdout).strip()
        raise RuntimeError(f"Could not query GitHub check runs for {head_sha[:12]}: {detail}")
    payload = json.loads(res.stdout)
    runs = payload.get("check_runs", [])
    matching = [r for r in runs if r.get("name") == REQUIRED_CI_CHECK]
    if not matching:
        raise ValueError(
            f"No '{REQUIRED_CI_CHECK}' CI check run found on {head_sha[:12]}. "
            "Wait for CI to run on main before tagging."
        )
    latest = max(matching, key=lambda r: r.get("id", 0))
    status = latest.get("status")
    conclusion = latest.get("conclusion")
    if status != "completed" or conclusion != "success":
        raise ValueError(
            f"CI check '{REQUIRED_CI_CHECK}' on {head_sha[:12]} is not green "
            f"(status={status!r}, conclusion={conclusion!r})."
        )


def cmd_prepare(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    version = args.version
    tag = f"v{version}"
    branch_name = f"release/{tag}"

    parse_semver(version)
    _check_clean_tracked_tree(root)
    current = assert_version_parity(root)

    if not args.offline:
        _run_git(root, "fetch", "origin", "main", "--tags")
        _check_remote_tag_absent(root, tag)

    if not args.no_branch:
        branch = _current_branch(root)
        if branch != "main":
            raise ValueError(
                f"Must run `prepare` from branch 'main' (currently on {branch!r}), "
                "or pass --no-branch."
            )
        if not args.offline:
            head_sha = _rev_parse(root, "HEAD")
            origin_main_sha = _rev_parse(root, "origin/main")
            if head_sha != origin_main_sha:
                raise ValueError(
                    f"Local main ({head_sha[:12]}) does not match origin/main ({origin_main_sha[:12]}). "
                    "Run `git pull --ff-only origin main` first."
                )
        existing_branch = _run_git(root, "rev-parse", "--verify", f"refs/heads/{branch_name}", check=False)
        if existing_branch.returncode == 0:
            raise ValueError(f"Local branch {branch_name!r} already exists.")

    tags = list_semver_tags(root)
    validate_next_version(version, current_version=current, existing_tags=tags, require_above_current=True)

    if args.dry_run:
        if not args.no_branch:
            print(f"Would create branch: {branch_name}")
        print(f"Would bump version {current} -> {version} in: {PYPROJECT_REL}, {SETUP_REL}, {INIT_REL}")
        return 0

    if not args.no_branch:
        _run_git(root, "checkout", "-b", branch_name)
    updated = write_version(root, version)
    print(f"Bumped version {current} -> {version} in: {', '.join(updated)}")
    print("Next steps:")
    print("  1. make check")
    print(f"  2. git add {' '.join(updated)} && git commit -m \"Release {tag}\"")
    print(f"  3. git push -u origin {branch_name} && gh pr create --title \"Release {tag}\"")
    print(f"  4. After CI passes and the PR merges to main: make release-tag VERSION={version}")
    return 0


def cmd_tag(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    version = args.version
    tag = f"v{version}"

    parse_semver(version)
    _check_clean_tracked_tree(root)

    branch = _current_branch(root)
    if branch != "main":
        raise ValueError(f"Must tag from branch 'main' (currently on {branch!r}).")

    if not args.offline:
        _run_git(root, "fetch", "origin", "main", "--tags")
        head_sha = _rev_parse(root, "HEAD")
        origin_main_sha = _rev_parse(root, "origin/main")
        if head_sha != origin_main_sha:
            raise ValueError(
                f"Local main ({head_sha[:12]}) does not match origin/main ({origin_main_sha[:12]}). "
                "Run `git pull --ff-only origin main` first."
            )
        _check_remote_tag_absent(root, tag)
    else:
        head_sha = _rev_parse(root, "HEAD")

    current = assert_version_parity(root)
    if current != version:
        raise ValueError(
            f"Package files declare version {current}, not {version}. "
            f"Merge the `release/{tag}` version bump PR into main before tagging."
        )

    tags = list_semver_tags(root)
    validate_next_version(version, current_version=current, existing_tags=tags, require_above_current=False)

    if not args.offline and not args.skip_ci_check:
        _check_ci_green_on_head(root, head_sha)

    message = args.message or f"{tag}: Project Design Hub framework release"
    if args.dry_run:
        print(f"Verified HEAD ({head_sha[:12]}) on main matches version {version} and passed release guards.")
        print(f"Would run: git tag -a {tag} -m {message!r}")
        if not args.offline:
            print(f"Would run: git push origin {tag}")
        return 0

    _run_git(root, "tag", "-a", tag, "-m", message)
    if not args.offline:
        _run_git(root, "push", "origin", tag)
        print(f"Created and pushed annotated tag {tag} at {head_sha[:12]}.")
        print("GitHub Actions (`.github/workflows/release.yml`) will verify the tag and publish the Release.")
    else:
        print(f"Created local annotated tag {tag} at {head_sha[:12]} (--offline; not pushed).")
    return 0


def cmd_verify_tag(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    version = parse_tag(args.tag)
    current = assert_version_parity(root)
    if current != version:
        raise ValueError(
            f"Tag {args.tag} does not match package version {current} "
            f"({PYPROJECT_REL}, {SETUP_REL}, {INIT_REL})."
        )
    if not args.skip_ancestor_check:
        res = _run_git(root, "merge-base", "--is-ancestor", "HEAD", args.base, check=False)
        if res.returncode != 0:
            raise ValueError(
                f"Tagged commit HEAD is not reachable from {args.base}. "
                "Release tags must point to commits merged into main."
            )
    print(f"OK: tag {args.tag} matches package version {current}"
          + ("" if args.skip_ancestor_check else f" and is on {args.base}.")
          )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Enforced release helper for design-hub.")
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root (default: auto-detected).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Create release/vX.Y.Z branch and bump all three version files.")
    p_prep.add_argument("version", help="Target semantic version without leading 'v' (e.g. 0.3.0).")
    p_prep.add_argument("--dry-run", action="store_true", help="Validate and print plan without changing git/files.")
    p_prep.add_argument("--offline", action="store_true", help="Skip git fetch and remote tag checks.")
    p_prep.add_argument("--no-branch", action="store_true", help="Update files on the current branch.")
    p_prep.set_defaults(func=cmd_prepare)

    p_tag = sub.add_parser("tag", help="Verify main, parity, tags, and CI, then create and push vX.Y.Z.")
    p_tag.add_argument("version", help="Target semantic version without leading 'v' (e.g. 0.3.0).")
    p_tag.add_argument("-m", "--message", default=None, help="Annotated tag message.")
    p_tag.add_argument("--dry-run", action="store_true", help="Run all checks without creating/pushing the tag.")
    p_tag.add_argument("--offline", action="store_true", help="Skip fetch/push/remote checks (local tag only).")
    p_tag.add_argument("--skip-ci-check", action="store_true", help="Skip querying GitHub Actions check status.")
    p_tag.set_defaults(func=cmd_tag)

    p_verify = sub.add_parser("verify-tag", help="Verify a release tag matches package files and sits on main.")
    p_verify.add_argument("tag", help="Release tag with leading 'v' (e.g. v0.3.0).")
    p_verify.add_argument("--base", default="origin/main", help="Base ref the tagged commit must be on.")
    p_verify.add_argument("--skip-ancestor-check", action="store_true", help="Skip main ancestry check.")
    p_verify.set_defaults(func=cmd_verify_tag)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
