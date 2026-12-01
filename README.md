# Project Design Hub

A **Docs-as-Code, Spec-Driven Development (SDD)** repository for designing systems top-down—from 10,000' system context down to AI-executable implementation stories—with schema-validated frontmatter and one-way dependency links.

## How This Repo Is Organized

Design documents live under `design/` and are separated by altitude so humans and AI agents only load the context they need:

| Directory | Altitude | Contents |
| :--- | :--- | :--- |
| `design/00-foundations/` | `foundation` | Canonical domain `glossary.md` and repo-wide guardrails (`NFR`). |
| `design/01-context/` | `context` | 10,000' view: `system-context.md` (`SYS-001`), actors (`ACT`), external systems (`EXT`), macro flows (`FLW`), and `conceptual-domain.md`. |
| `design/02-logical/` | `logical` | 1,000' view: logical components (`CMP`), interfaces/contracts (`CTR`), and logical data models + state machines (`DOM`). |
| `design/03-execution/` | `execution` | Ground level: epics (`EPC`), AI-executable story specs (`STR`), and verification harnesses (`VER`). |
| `design/governance/` | *(any)* | Cross-cutting questions (`QST`), spikes (`SPK`), proposals (`RFC`), decisions (`ADR`), assumptions (`ASM`), and advisory reviews (`REV`). |

## Key Entrypoints

- **Start here for architecture:** `design/01-context/system-context.md` and `design/00-foundations/glossary.md`
- **ID registry & reverse links:** `INDEX.md` *(auto-generated)*
- **AI agent operating manual:** `AGENTS.md` (and `CLAUDE.md`)
- **Workflow & review rules:** `CONTRIBUTING.md`

## Quick Start

```bash
# Scaffold a new entity from .hub/templates/ with the next sequential ID
make new TYPE=cmp TITLE="Billing Service"

# Validate YAML frontmatter, link integrity, and cross-file status rules
make validate

# Regenerate INDEX.md and .hub/graph.json
make index
```

> **Tooling status:** Until Phase 5 scripts (`Makefile`, `validate.py`, `build_index.py`, `new_entity.py`) are implemented, verify schema and template integrity with:
>
> ```bash
> pip install -r requirements-dev.txt
> python3 tests/test_schema.py
> python3 tests/test_templates.py
> ```
