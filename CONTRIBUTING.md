# Contributing to the Project Design Hub

This guide covers the human-in-the-loop workflow for authoring designs, running advisory reviews, resolving questions, and retiring outdated documents.

## Core Principles

1. **Design top-down:** Establish `01-context/` (`SYS`, `ACT`, `EXT`, `FLW`) before partitioning `02-logical/` (`CMP`, `CTR`, `DOM`), and approve logical designs before generating `03-execution/` (`EPC`, `STR`, `VER`). CI enforces this (`upstream_must_be_live`): an `approved` or `ready` entity fails validation if its `parent` or `implements` target is still `draft` or `in_review`.
2. **Frontmatter is the single source of truth:** Never duplicate `Target`, `Verdict`, or `Status` in the Markdown body.
3. **One-way links only:** Store links on the owning side (see the link table in `AGENTS.md`). Never maintain bidirectional links by hand—tooling computes reverse lookups.
4. **Protect approved designs:** Do not silently edit an `approved` 10,000' or 1,000' document to work around an execution-level ambiguity. Open a `QST`, `RFC`, or `REV` instead.

---

## Authoring Entities

- **Always start from a template:** Use `make new TYPE=<type> TITLE="..."` (or copy from `.hub/templates/`).
- **Quote titles in YAML:** Keep `title: "..."` double-quoted and escape internal `"` and `\` so colons, `@`, and `#` do not break YAML parsing.
- **No empty link arrays:** Omit unused link keys or leave them commented out. Do not leave `parent: []` in frontmatter.
- **Formatting:** Follow `.markdownlint.json` (no trailing spaces / `MD009`).

---

## Advisory Review Loop (`REV`)

Every design tier (`context`, `logical`, `execution`) should pass an advisory review before moving to `approved` or `ready`:

1. Create a `REV` file targeting the design entity via `links.affects: [<TARGET-ID>]`.
2. Record findings in the body under **Blockers**, **Gaps & Inconsistencies**, and **Suggestions**, and set `verdict` in frontmatter (`approved` | `changes_requested` | `blocked`).
3. Keep `status: open` while findings remain unaddressed.
   - **CI Gate:** Any `REV` with `status: open` and `verdict: changes_requested` or `blocked` prevents its `affects` target from moving to `approved` or `ready`.
4. Once all blockers are resolved (or spun off into `QST`/`ADR` items), set the review's `status: resolved`.

---

## Handling Questions (`QST`) & Blockers

- **Raising a question:** Create a `QST` (`status: open`) pointing to the impacted design node via `links.affects`.
- **Blocking work:** If a design node or story cannot proceed, add `blocked_by: [QST-XXX]` (or `SPK-XXX`). For `epc`, `str`, and `ver`, also set `status: blocked`; other types have no `blocked` status.
- **Resolving a question:** Create the answering `ADR`, `SPK`, or `RFC` with `links.answers: [QST-XXX]`, then set the `QST` to `status: resolved`.
  - **CI Gate:** A `resolved` `QST` must have at least one incoming `answers` link.
- **Clearing blockers:** Leave `blocked_by` in place for audit history. A node is no longer considered blocked once every target in `blocked_by` is `resolved` or `accepted` (and its own `status` is updated off `blocked`).

---

## Retiring & Superseding Entities

When replacing an `approved`, `active`, or `accepted` entity:

1. Create the new entity of the **same type** with `links.supersedes: <OLD-ID>`.
2. Retire the old entity using its type's retirement status:
   - **`nfr`:** set `status: deprecated`
   - **`rev`:** close as `status: resolved`
   - **All other types** (`act`, `ext`, `flw`, `cmp`, `ctr`, `dom`, `epc`, `str`, `ver`, `qst`, `spk`, `rfc`, `adr`, `asm`): set `status: superseded`
   - **`sys`:** never retired. `SYS-001` is a singleton, so revise it in place.
3. Update any active downstream `ready` or `approved` docs that still reference the retired ID.

---

## Pull Request Checklist

Before opening a PR that modifies `design/`:

- [ ] `make check` passes (install dependencies once with `pip install -r requirements-dev.txt`). CI runs the same command.
- [ ] `INDEX.md` and `.hub/graph.json` are up to date (`make index`; `make new` refreshes them automatically).
- [ ] Any `approved` or `ready` entity has no open `changes_requested` or `blocked` `REV` pointing to it.
- [ ] Any `resolved` `QST` has an answering `ADR`, `SPK`, or `RFC` linked via `answers`.
