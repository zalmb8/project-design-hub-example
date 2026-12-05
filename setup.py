"""Setuptools build hook that bundles canonical framework assets into design_hub/assets/.

On setuptools >= 61, all package metadata comes from pyproject.toml (PEP 621).
On older setuptools (< 61, such as stock macOS Python 3.9 venvs used with
--no-build-isolation), equivalent fallback metadata is passed so editable and
wheel installs still work cleanly without network access.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import setuptools
from setuptools import find_packages, setup
from setuptools.command.build_py import build_py as _build_py

ROOT = Path(__file__).resolve().parent

SINGLE_ASSETS = (
    ".hub/schema.json",
    ".hub/project.schema.json",
    ".hub/templates/project.yaml",
    ".github/PULL_REQUEST_TEMPLATE.md",
    "AGENTS.md",
    "CLAUDE.md",
    "CONTRIBUTING.md",
    ".markdownlint.json",
    ".gitattributes",
)
GLOB_ASSETS = (
    ".hub/templates/*.md",
    "skills/*.md",
)


def _iter_asset_relpaths() -> list[str]:
    rels: list[str] = []
    for rel in SINGLE_ASSETS:
        if (ROOT / rel).is_file():
            rels.append(rel)
    for pattern in GLOB_ASSETS:
        for path in sorted(ROOT.glob(pattern)):
            if path.is_file():
                rels.append(path.relative_to(ROOT).as_posix())
    return rels


class BuildPyWithAssets(_build_py):
    """Copy framework root assets into build_lib/design_hub/assets/ during package builds."""

    def run(self) -> None:
        super().run()
        if not getattr(self, "editable_mode", False):
            self._copy_framework_assets()

    def _copy_framework_assets(self) -> list[str]:
        dest_root = Path(self.build_lib) / "design_hub" / "assets"
        if dest_root.exists():
            shutil.rmtree(dest_root)
        copied: list[str] = []
        for rel in _iter_asset_relpaths():
            src = ROOT / rel
            dst = dest_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(str(dst))
        return copied

    def get_outputs(self, include_bytecode: int = 1) -> list[str]:
        outputs = list(super().get_outputs(include_bytecode=include_bytecode))
        if getattr(self, "editable_mode", False):
            return outputs
        dest_root = Path(self.build_lib) / "design_hub" / "assets"
        for rel in _iter_asset_relpaths():
            candidate = str(dest_root / rel)
            if candidate not in outputs:
                outputs.append(candidate)
        return outputs


def _setuptools_supports_pep621() -> bool:
    parts = setuptools.__version__.split(".")
    try:
        return (int(parts[0]), int(parts[1])) >= (61, 0)
    except (IndexError, ValueError):
        return False


if __name__ == "__main__":
    if _setuptools_supports_pep621():
        setup(cmdclass={"build_py": BuildPyWithAssets})
    else:
        setup(
            name="design-hub",
            version="0.1.0",
            description="Docs-as-Code, Spec-Driven Development CLI and schema framework for Project Design Hubs",
            packages=find_packages(where="src"),
            package_dir={"": "src"},
            python_requires=">=3.9",
            install_requires=["jsonschema>=4.18", "pyyaml>=6.0"],
            entry_points={"console_scripts": ["design-hub=design_hub.cli:main"]},
            cmdclass={"build_py": BuildPyWithAssets},
        )
