"""Allow running the CLI with `python -m design_hub`."""

from __future__ import annotations

from design_hub.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
