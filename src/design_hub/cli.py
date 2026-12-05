"""Unified `design-hub` CLI entrypoint."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable

from design_hub import (
    __version__,
    build_index,
    check_diff,
    github_setup,
    init_hub,
    new_entity,
    renumber,
    sync,
    validate,
)

SUBCOMMANDS: dict[str, tuple[str, Callable[[list[str]], int]]] = {
    "init": ("Scaffold a new, thin, independent design hub repository", init_hub.main),
    "sync": ("Sync framework-managed docs with the installed design-hub package", sync.main),
    "github-setup": ("Configure GitHub ruleset, override label, and repo settings via gh CLI", github_setup.main),
    "validate": ("Validate design/ entities against the hub schema and graph rules", validate.main),
    "index": ("Regenerate or check INDEX.md and .hub/graph.json", build_index.main),
    "new": ("Scaffold a new design entity with the next unused ID", new_entity.main),
    "renumber": ("Renumber an entity ID and rewrite all references", renumber.main),
    "check-diff": ("Block in-place edits to approved/active/accepted entities", check_diff.main),
}


def _build_parser() -> argparse.ArgumentParser:
    epilog_lines = ["subcommands:"]
    for name, (desc, _) in SUBCOMMANDS.items():
        epilog_lines.append(f"  {name:<14} {desc}")
    epilog_lines.append("")
    epilog_lines.append("Run 'design-hub <subcommand> --help' for subcommand options.")

    parser = argparse.ArgumentParser(
        prog="design-hub",
        description="Project Design Hub CLI for Docs-as-Code, Spec-Driven Development.",
        epilog="\n".join(epilog_lines),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=list(SUBCOMMANDS),
        metavar="COMMAND",
        help="Subcommand to run (init, sync, github-setup, validate, index, new, renumber, check-diff).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "--version"):
        parser = _build_parser()
        parser.parse_args(args)
        parser.print_help()
        return 0

    cmd, rest = args[0], args[1:]
    if cmd not in SUBCOMMANDS:
        parser = _build_parser()
        parser.error(f"invalid choice: {cmd!r} (choose from {', '.join(SUBCOMMANDS)})")

    _, handler = SUBCOMMANDS[cmd]
    # Preserve `design-hub <cmd>` as prog name in subcommand --help output.
    old_argv0 = sys.argv[0]
    sys.argv[0] = f"design-hub {cmd}"
    try:
        return handler(rest)
    finally:
        sys.argv[0] = old_argv0
