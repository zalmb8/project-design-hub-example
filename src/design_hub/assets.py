"""Locate and read bundled framework assets (schema, templates, managed docs).

When installed as a wheel, assets live under `design_hub/assets/` inside the package.
When running in editable mode or directly from a framework repo checkout, assets fall
back to the repository root so there is only one canonical copy of every file.
"""

from __future__ import annotations

import importlib.resources as importlib_resources
import json
from pathlib import Path
from typing import Any

MANAGED_ROOT_FILES: tuple[str, ...] = (
    "AGENTS.md",
    "CLAUDE.md",
    "CONTRIBUTING.md",
    ".markdownlint.json",
)


def _repo_checkout_root() -> Path | None:
    """Return the framework repository root if running from a source checkout."""
    candidate = Path(__file__).resolve().parents[2]
    if (candidate / ".hub" / "schema.json").is_file() and (candidate / "AGENTS.md").is_file():
        return candidate
    return None


def _bundled_assets_root() -> Any | None:
    """Return the importlib.resources Traversable for bundled assets if present."""
    try:
        root = importlib_resources.files("design_hub").joinpath("assets")
    except (ImportError, FileNotFoundError, TypeError):
        return None
    schema = root.joinpath(".hub").joinpath("schema.json")
    return root if schema.is_file() else None


def read_asset_bytes(rel_path: str) -> bytes:
    """Read raw bytes of a bundled framework asset (POSIX relative path)."""
    parts = [p for p in rel_path.split("/") if p]
    bundled = _bundled_assets_root()
    if bundled is not None:
        node = bundled
        for part in parts:
            node = node.joinpath(part)
        if node.is_file():
            return node.read_bytes()

    repo_root = _repo_checkout_root()
    if repo_root is not None:
        path = repo_root.joinpath(*parts)
        if path.is_file():
            return path.read_bytes()

    raise FileNotFoundError(f"Bundled framework asset not found: {rel_path}")


def read_asset_text(rel_path: str) -> str:
    """Read UTF-8 text of a bundled framework asset without newline translation."""
    return read_asset_bytes(rel_path).decode("utf-8")


def list_skill_assets() -> list[str]:
    """Return sorted repo-relative POSIX paths for all bundled skills/*.md files."""
    bundled = _bundled_assets_root()
    if bundled is not None:
        skills_dir = bundled.joinpath("skills")
        if skills_dir.is_dir():
            return sorted(
                f"skills/{entry.name}"
                for entry in skills_dir.iterdir()
                if entry.is_file() and entry.name.endswith(".md")
            )

    repo_root = _repo_checkout_root()
    if repo_root is not None:
        skills_dir = repo_root / "skills"
        if skills_dir.is_dir():
            return sorted(f"skills/{p.name}" for p in skills_dir.glob("*.md") if p.is_file())

    return []


def managed_files() -> list[str]:
    """Canonical list of framework-managed files kept in sync by `design-hub sync`."""
    return [*MANAGED_ROOT_FILES, *list_skill_assets()]


def load_schema(root: Path | None = None) -> dict[str, Any]:
    """Load `.hub/schema.json` from `root` if present, else fall back to the bundled schema."""
    if root is not None:
        local = root / ".hub" / "schema.json"
        if local.is_file():
            return json.loads(local.read_text(encoding="utf-8"))
    return json.loads(read_asset_text(".hub/schema.json"))


def load_template(root: Path | None, template_name: str) -> str:
    """Load `.hub/templates/<name>` from `root` if present, else fall back to the bundled template.

    Reads raw bytes and decodes as UTF-8 so CRLF templates keep their exact line endings.
    """
    if root is not None:
        local = root / ".hub" / "templates" / template_name
        if local.is_file():
            return local.read_bytes().decode("utf-8")
    return read_asset_text(f".hub/templates/{template_name}")
