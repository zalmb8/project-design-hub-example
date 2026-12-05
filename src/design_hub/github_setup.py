"""Idempotently configure GitHub control-plane governance for a Project Design Hub repo."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from design_hub.new_entity import CONTROL_CHARS

if TYPE_CHECKING:
    Runner = Callable[[list[str], str | None], subprocess.CompletedProcess[str]]

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
HTTPS_GITHUB_RE = re.compile(r"^https?://(?:[^/@]+@)?github\.com/(.+)$", re.IGNORECASE)
SSH_URL_GITHUB_RE = re.compile(r"^ssh://(?:[^/@]+@)?github\.com(?::\d+)?/(.+)$", re.IGNORECASE)
SCP_GITHUB_RE = re.compile(r"^(?:[^/@:]+@)?github\.com:(.+)$", re.IGNORECASE)

DEFAULT_CHECK_CONTEXT = "validate / validate"
DEFAULT_ALLOW_LABEL = "allow-approved-edit"
DEFAULT_RULESET_NAME = "Protect main"
ALLOW_LABEL_COLOR = "d93f0b"
ALLOW_LABEL_DESCRIPTION = "Allow intentional in-place edits to approved/active/accepted design entities"
GITHUB_ACTIONS_INTEGRATION_ID = 15368

MANUAL_REMINDERS: tuple[str, ...] = (
    "Collaborator permissions: any collaborator with triage or write access can apply the override label; only grant collaborator access to trusted maintainers.",
    "Framework tag immutability: add a Tag Ruleset on the framework repository protecting 'refs/tags/v*' so pinned framework tags cannot be moved or deleted.",
    "Strict CI validation: once ready to require an approving REV for every promoted entity, set 'strict: true' in .github/workflows/validate.yml (or pass --strict to design-hub init).",
)


class GitHubSetupError(Exception):
    """Raised when GitHub governance setup cannot be planned or applied."""


def _default_runner(cmd: list[str], input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        input=input_text,
        capture_output=True,
        text=True,
        check=False,
    )


def _validate_non_empty_text(label: str, value: str) -> str:
    cleaned = value.strip()
    if not cleaned or "\n" in cleaned or "\r" in cleaned or CONTROL_CHARS.search(cleaned):
        raise GitHubSetupError(f"{label} must be a non-empty single line without control characters: {value!r}")
    return cleaned


def validate_repo(repo: str) -> str:
    """Validate and return a GitHub 'owner/repo' string."""
    cleaned = repo.strip()
    if not REPO_RE.fullmatch(cleaned) or any(part in (".", "..") for part in cleaned.split("/")):
        raise GitHubSetupError(
            f"--repo must match 'owner/repo' (letters, digits, '.', '_', '-'): {repo!r}"
        )
    return cleaned


def parse_github_remote(remote_url: str) -> str:
    """Extract 'owner/repo' from an HTTPS or SSH GitHub remote URL."""
    url = remote_url.strip()
    path: str | None = None
    for pattern in (HTTPS_GITHUB_RE, SSH_URL_GITHUB_RE, SCP_GITHUB_RE):
        match = pattern.fullmatch(url)
        if match:
            path = match.group(1)
            break

    if path is None:
        raise GitHubSetupError(
            f"Could not parse a GitHub owner/repo from origin remote {remote_url!r}. "
            "Pass --repo OWNER/REPO explicitly."
        )

    path = path.rstrip("/").removesuffix(".git")

    try:
        return validate_repo(path)
    except GitHubSetupError as exc:
        raise GitHubSetupError(
            f"Parsed invalid GitHub owner/repo {path!r} from origin remote {remote_url!r}. "
            "Pass --repo OWNER/REPO explicitly."
        ) from exc


def detect_repo_from_git(root: Path, *, runner: Runner = _default_runner) -> str:
    """Auto-detect GitHub 'owner/repo' from `git remote get-url origin` inside `root`."""
    try:
        proc = runner(["git", "-C", str(root), "remote", "get-url", "origin"], None)
    except OSError as exc:
        raise GitHubSetupError(
            f"Failed to run 'git' to detect origin remote in {root}: {exc}. Pass --repo OWNER/REPO explicitly."
        ) from exc

    if proc.returncode != 0 or not proc.stdout.strip():
        detail = (proc.stderr or proc.stdout).strip()
        suffix = f" ({detail})" if detail else ""
        raise GitHubSetupError(
            f"Could not auto-detect GitHub repo from 'git remote get-url origin' in {root}{suffix}. "
            "Pass --repo OWNER/REPO explicitly."
        )

    return parse_github_remote(proc.stdout.strip())


def build_ruleset_payload(
    *,
    ruleset_name: str = DEFAULT_RULESET_NAME,
    check_context: str = DEFAULT_CHECK_CONTEXT,
    team: bool = False,
) -> dict[str, Any]:
    """Build the GitHub Branch Ruleset REST API payload for `~DEFAULT_BRANCH`."""
    return {
        "name": ruleset_name,
        "target": "branch",
        "enforcement": "active",
        "conditions": {
            "ref_name": {
                "include": ["~DEFAULT_BRANCH"],
                "exclude": [],
            }
        },
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 1 if team else 0,
                    "dismiss_stale_reviews_on_push": True,
                    "require_code_owner_review": bool(team),
                    "require_last_push_approval": False,
                    "required_review_thread_resolution": True,
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": True,
                    "do_not_enforce_on_create": False,
                    "required_status_checks": [
                        {
                            "context": check_context,
                            "integration_id": GITHUB_ACTIONS_INTEGRATION_ID,
                        }
                    ],
                },
            },
        ],
    }


def _run_gh(cmd: list[str], *, runner: Runner, input_text: str | None = None) -> str:
    try:
        proc = runner(cmd, input_text)
    except OSError as exc:
        raise GitHubSetupError(f"Failed to execute {' '.join(cmd)}: {exc}") from exc

    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or f"exit status {proc.returncode}"
        raise GitHubSetupError(f"Command failed ({' '.join(cmd)}): {detail}")
    return proc.stdout


def apply_github_setup(
    *,
    repo: str | None = None,
    root: Path | None = None,
    team: bool = False,
    check_context: str = DEFAULT_CHECK_CONTEXT,
    allow_label: str = DEFAULT_ALLOW_LABEL,
    ruleset_name: str = DEFAULT_RULESET_NAME,
    dry_run: bool = False,
    runner: Runner = _default_runner,
    which_gh: Callable[[str], str | None] = shutil.which,
) -> dict[str, Any]:
    """Plan or idempotently apply GitHub governance configuration for a design hub repository."""
    validated_context = _validate_non_empty_text("--check-context", check_context)
    validated_label = _validate_non_empty_text("--allow-label", allow_label)
    if validated_label.startswith("-"):
        raise GitHubSetupError(f"--allow-label must not start with '-': {allow_label!r}")
    validated_ruleset_name = _validate_non_empty_text("--ruleset-name", ruleset_name)

    resolved_root = (root if root is not None else Path.cwd()).resolve()
    resolved_repo = validate_repo(repo) if repo is not None else detect_repo_from_git(resolved_root, runner=runner)

    ruleset = build_ruleset_payload(
        ruleset_name=validated_ruleset_name,
        check_context=validated_context,
        team=team,
    )

    summary: dict[str, Any] = {
        "repo": resolved_repo,
        "mode": "team" if team else "solo",
        "dry_run": dry_run,
        "ruleset_action": "plan",
        "ruleset_id": None,
        "ruleset": ruleset,
        "label": {
            "name": validated_label,
            "color": ALLOW_LABEL_COLOR,
            "description": ALLOW_LABEL_DESCRIPTION,
        },
        "repo_settings": {
            "delete_branch_on_merge": True,
        },
        "manual_reminders": list(MANUAL_REMINDERS),
    }

    if dry_run:
        return summary

    if which_gh("gh") is None:
        raise GitHubSetupError(
            "GitHub CLI ('gh') is not installed or not on PATH. "
            "Install it from https://cli.github.com/ and run 'gh auth login', "
            "or pass --dry-run to inspect/export the planned configuration."
        )

    # 1. Branch Ruleset (idempotent create-or-update by name, repo-scoped only)
    rulesets_query = f"repos/{resolved_repo}/rulesets?includes_parents=false"
    existing_raw = _run_gh(["gh", "api", rulesets_query], runner=runner)
    try:
        existing_rulesets = json.loads(existing_raw) if existing_raw.strip() else []
    except ValueError as exc:
        raise GitHubSetupError(
            f"Unexpected non-JSON response from 'gh api {rulesets_query}': {exc}"
        ) from exc

    if not isinstance(existing_rulesets, list):
        raise GitHubSetupError(
            f"Expected JSON array from 'gh api {rulesets_query}', got {type(existing_rulesets).__name__}."
        )

    existing_match = next(
        (
            item
            for item in existing_rulesets
            if isinstance(item, dict)
            and item.get("name") == validated_ruleset_name
            and item.get("target", "branch") == "branch"
            and item.get("source_type", "Repository") == "Repository"
            and item.get("id") is not None
        ),
        None,
    )

    payload_json = json.dumps(ruleset)
    if existing_match is not None:
        ruleset_id = existing_match["id"]
        _run_gh(
            ["gh", "api", "-X", "PUT", f"repos/{resolved_repo}/rulesets/{ruleset_id}", "--input", "-"],
            runner=runner,
            input_text=payload_json,
        )
        summary["ruleset_action"] = "updated"
        summary["ruleset_id"] = ruleset_id
    else:
        created_raw = _run_gh(
            ["gh", "api", "-X", "POST", f"repos/{resolved_repo}/rulesets", "--input", "-"],
            runner=runner,
            input_text=payload_json,
        )
        summary["ruleset_action"] = "created"
        if created_raw.strip():
            try:
                created_obj = json.loads(created_raw)
            except ValueError:
                created_obj = None
            if isinstance(created_obj, dict) and created_obj.get("id") is not None:
                summary["ruleset_id"] = created_obj["id"]

    # 2. Override PR Label (idempotent create-or-update via --force; `--` prevents flag injection)
    _run_gh(
        [
            "gh",
            "label",
            "create",
            "--repo",
            resolved_repo,
            "--color",
            ALLOW_LABEL_COLOR,
            "--description",
            ALLOW_LABEL_DESCRIPTION,
            "--force",
            "--",
            validated_label,
        ],
        runner=runner,
    )

    # 3. Auto-delete head branches on merge
    _run_gh(
        [
            "gh",
            "api",
            "-X",
            "PATCH",
            f"repos/{resolved_repo}",
            "-F",
            "delete_branch_on_merge=true",
        ],
        runner=runner,
    )

    return summary


def format_human_summary(summary: dict[str, Any]) -> str:
    """Format a concise human-readable report for `--dry-run` or applied governance setup."""
    repo = summary["repo"]
    mode = summary["mode"]
    ruleset = summary["ruleset"]
    label = summary["label"]
    repo_settings = summary["repo_settings"]

    lines: list[str] = []
    if summary["dry_run"]:
        lines.append(f"[DRY RUN] Planned GitHub governance for {repo} ({mode} mode)")
        lines.append("")
        lines.append(f"1. Branch Ruleset JSON (POST or PUT repos/{repo}/rulesets):")
        lines.append(json.dumps(ruleset, indent=2))
        lines.append("")
        lines.append(
            f"2. Override Label: {label['name']} (color=#{label['color']}, description={label['description']!r})"
        )
        lines.append(
            f"3. Repository Settings: delete_branch_on_merge={str(repo_settings['delete_branch_on_merge']).lower()}"
        )
    else:
        action = summary["ruleset_action"]
        ruleset_id = summary.get("ruleset_id")
        id_suffix = f" (id: {ruleset_id})" if ruleset_id is not None else ""
        lines.append(f"Applied GitHub governance to {repo} ({mode} mode):")
        lines.append(f"  - Branch ruleset '{ruleset['name']}': {action}{id_suffix}")
        lines.append(f"  - Override label '{label['name']}': ensured (color #{label['color']})")
        lines.append("  - Repository setting 'delete_branch_on_merge': enabled")

    lines.append("")
    lines.append("Manual governance items to review:")
    for reminder in summary["manual_reminders"]:
        lines.append(f"  - {reminder}")

    return "\n".join(lines)


def main(argv: list[str] | None = None, *, default_root: Path | None = None) -> int:
    root_default = default_root if default_root is not None else Path.cwd()
    parser = argparse.ArgumentParser(
        description="Idempotently configure GitHub branch ruleset, override label, and repo settings via gh CLI."
    )
    parser.add_argument(
        "--repo",
        help="GitHub repository in OWNER/REPO format (default: auto-detected from git remote 'origin').",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=root_default,
        help="Repository root used for git remote detection (default: current directory).",
    )
    parser.add_argument(
        "--team",
        action="store_true",
        help="Require 1 approving review and CODEOWNERS review (default: solo mode with 0 required approvals).",
    )
    parser.add_argument(
        "--check-context",
        default=DEFAULT_CHECK_CONTEXT,
        help=f"Required GitHub Actions status check context (default: {DEFAULT_CHECK_CONTEXT!r}).",
    )
    parser.add_argument(
        "--allow-label",
        default=DEFAULT_ALLOW_LABEL,
        help=f"PR override label for authorized edits to approved entities (default: {DEFAULT_ALLOW_LABEL!r}).",
    )
    parser.add_argument(
        "--ruleset-name",
        default=DEFAULT_RULESET_NAME,
        help=f"Name of the default-branch ruleset to create or update (default: {DEFAULT_RULESET_NAME!r}).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned ruleset JSON, label, and repo settings without calling gh.",
    )
    parser.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Emit structured JSON summary of the planned or applied configuration.",
    )
    args = parser.parse_args(argv)

    try:
        summary = apply_github_setup(
            repo=args.repo,
            root=args.root,
            team=args.team,
            check_context=args.check_context,
            allow_label=args.allow_label,
            ruleset_name=args.ruleset_name,
            dry_run=args.dry_run,
        )
    except (GitHubSetupError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(summary, indent=2))
    else:
        print(format_human_summary(summary))
    return 0
