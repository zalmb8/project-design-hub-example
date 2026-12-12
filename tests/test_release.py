#!/usr/bin/env python3
"""Tests for scripts/release.py release enforcement guards.

Run: python3 tests/test_release.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import release

passed = 0
failed = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global passed, failed
    if condition:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        print(f"FAIL  {name}" + (f"  -> {detail}" if detail else ""))


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        text=True,
        capture_output=True,
        check=True,
    )


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "release.py"), *args],
        text=True,
        capture_output=True,
        check=False,
    )


def make_fixture_repo(base: Path, version: str = "0.2.0") -> tuple[Path, Path]:
    """Create a bare origin + local clone with the three version files and tag v<version>."""
    origin = base / "origin.git"
    repo = base / "repo"
    git(base, "init", "--bare", "-b", "main", str(origin))
    git(base, "clone", str(origin), str(repo))
    git(repo, "config", "user.name", "Test User")
    git(repo, "config", "user.email", "test@example.com")

    (repo / "src" / "design_hub").mkdir(parents=True)
    (repo / "pyproject.toml").write_text(
        f'[project]\nname = "design-hub"\nversion = "{version}"\n',
        encoding="utf-8",
    )
    (repo / "setup.py").write_text(
        f'setup(\n    name="design-hub",\n    version="{version}",\n)\n',
        encoding="utf-8",
    )
    (repo / "src" / "design_hub" / "__init__.py").write_text(
        f'__version__ = "{version}"\n',
        encoding="utf-8",
    )
    git(repo, "add", ".")
    git(repo, "commit", "-m", "Initial commit")
    git(repo, "push", "-u", "origin", "main")
    git(repo, "tag", "-a", f"v{version}", "-m", f"v{version}")
    git(repo, "push", "origin", f"v{version}")
    return repo, origin


# 1. Live repo invariants: version parity & current version >= highest v* tag
live_ver = release.assert_version_parity(ROOT)
live_tags = release.list_semver_tags(ROOT)
highest = release.highest_semver_tag(live_tags)
check(
    "live repo version files agree and parse as strict semver",
    bool(release.parse_semver(live_ver)),
    f"version={live_ver!r}",
)
check(
    "live repo version is >= highest v* git tag",
    highest is None or release.parse_semver(live_ver) >= release.parse_semver(highest[1:]),
    f"version={live_ver!r} highest_tag={highest!r}",
)

# 2. Pure semver / monotonicity checks
check("parse_semver accepts 0.3.0", release.parse_semver("0.3.0") == (0, 3, 0))
for bad in ("v0.3.0", "0.3", "01.0.0", "0.3.0-rc1", "abc"):
    ok = False
    try:
        release.parse_semver(bad)
    except ValueError:
        ok = True
    check(f"parse_semver rejects {bad!r}", ok)

for bad_ver, label in [
    ("0.2.0", "same version"),
    ("0.1.9", "downgrade below current"),
]:
    rejected = False
    try:
        release.validate_next_version(bad_ver, current_version="0.2.0", existing_tags=["v0.1.0", "v0.2.0"])
    except ValueError:
        rejected = True
    check(f"validate_next_version rejects {label}", rejected)

rejected_tag = False
try:
    release.validate_next_version(
        "0.2.5",
        current_version="0.2.0",
        existing_tags=["v0.2.0", "v0.3.0"],
    )
except ValueError:
    rejected_tag = True
check("validate_next_version rejects version below highest existing tag", rejected_tag)

# 3. Fixture repo end-to-end: prepare, verify-tag, tag guards
tmp = Path(tempfile.mkdtemp(prefix="design-hub-release-test-"))
try:
    repo, _origin = make_fixture_repo(tmp, "0.2.0")

    # verify-tag succeeds on matching tag on main
    res = run_cli("--root", str(repo), "verify-tag", "v0.2.0", "--base", "origin/main")
    check("verify-tag passes when tag matches files and HEAD is on origin/main", res.returncode == 0, res.stderr)

    # verify-tag fails on mismatched tag
    res = run_cli("--root", str(repo), "verify-tag", "v0.3.0", "--base", "origin/main")
    check("verify-tag fails when tag disagrees with package files", res.returncode == 1, res.stdout)

    # prepare --dry-run succeeds without changing files or branch
    res = run_cli("--root", str(repo), "prepare", "0.3.0", "--dry-run")
    check(
        "prepare --dry-run succeeds and leaves main clean",
        res.returncode == 0
        and release.assert_version_parity(repo) == "0.2.0"
        and git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "main",
        res.stderr or res.stdout,
    )

    # prepare rejects dirty tracked tree
    (repo / "pyproject.toml").write_text(
        (repo / "pyproject.toml").read_text(encoding="utf-8") + "# dirty\n",
        encoding="utf-8",
    )
    res = run_cli("--root", str(repo), "prepare", "0.3.0")
    check("prepare rejects dirty tracked working tree", res.returncode == 1, res.stdout)
    git(repo, "checkout", "--", "pyproject.toml")

    # prepare creates release/v0.3.0 and bumps all 3 files
    res = run_cli("--root", str(repo), "prepare", "0.3.0")
    check(
        "prepare creates release/v0.3.0 and bumps all 3 files in parity",
        res.returncode == 0
        and git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "release/v0.3.0"
        and release.assert_version_parity(repo) == "0.3.0",
        res.stderr or res.stdout,
    )
    git(repo, "add", ".")
    git(repo, "commit", "-m", "Release v0.3.0")

    # verify-tag rejects commit not reachable from origin/main
    res = run_cli("--root", str(repo), "verify-tag", "v0.3.0", "--base", "origin/main")
    check("verify-tag rejects unmerged branch commit", res.returncode == 1, res.stdout)

    # tag refuses to run off main
    res = run_cli("--root", str(repo), "tag", "0.3.0", "--skip-ci-check")
    check("tag refuses when not on main", res.returncode == 1, res.stdout)

    # Simulate PR merge into main, but BEFORE pushing to origin/main
    git(repo, "checkout", "main")
    git(repo, "merge", "--no-ff", "release/v0.3.0", "-m", "Merge release/v0.3.0")
    res = run_cli("--root", str(repo), "tag", "0.3.0", "--skip-ci-check")
    check("tag refuses when local main != origin/main", res.returncode == 1, res.stdout)

    # Push merged main; tag fails for wrong version (0.4.0 != 0.3.0)
    git(repo, "push", "origin", "main")
    res = run_cli("--root", str(repo), "tag", "0.4.0", "--skip-ci-check")
    check("tag refuses when requested version != package files", res.returncode == 1, res.stdout)

    # tag --dry-run succeeds once main == origin/main and files == 0.3.0
    res = run_cli("--root", str(repo), "tag", "0.3.0", "--dry-run", "--skip-ci-check")
    check(
        "tag --dry-run passes once merged to origin/main and creates no tag",
        res.returncode == 0 and "v0.3.0" not in release.list_semver_tags(repo),
        res.stderr or res.stdout,
    )

    # Real tag creates and pushes v0.3.0 to origin
    res = run_cli("--root", str(repo), "tag", "0.3.0", "--skip-ci-check")
    remote_tags = git(repo, "ls-remote", "--tags", "origin", "refs/tags/v0.3.0").stdout.strip()
    check(
        "tag creates and pushes annotated v0.3.0 to origin",
        res.returncode == 0 and "v0.3.0" in release.list_semver_tags(repo) and bool(remote_tags),
        res.stderr or res.stdout,
    )

    # Re-running tag for v0.3.0 is rejected (immutable tag guard)
    res = run_cli("--root", str(repo), "tag", "0.3.0", "--skip-ci-check")
    check("tag refuses duplicate v0.3.0 tag", res.returncode == 1, res.stdout)

    # verify-tag passes after merge + push
    res = run_cli("--root", str(repo), "verify-tag", "v0.3.0", "--base", "origin/main")
    check("verify-tag passes on merged v0.3.0", res.returncode == 0, res.stderr)

    # Drift in one file causes assert_version_parity & verify-tag to fail
    (repo / "setup.py").write_text('setup(\n    name="design-hub",\n    version="0.2.0",\n)\n', encoding="utf-8")
    res = run_cli("--root", str(repo), "verify-tag", "v0.3.0", "--base", "origin/main")
    check("verify-tag catches single-file version drift (setup.py)", res.returncode == 1, res.stdout)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{passed}/{passed + failed} as expected")
sys.exit(1 if failed else 0)
