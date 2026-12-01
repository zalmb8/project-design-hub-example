# Skill: Advisory Review (`REV`)

Run a structured, altitude-aware advisory review against a target design entity and record the findings as a `REV` file under `design/governance/reviews/`.

## Inputs
- **Target ID:** Any design entity ID (e.g., `SYS-001`, `CMP-001`, `CTR-001`, `DOM-001`, `STR-001`).
- **Owner:** Reviewer handle (`@handle` or `@org/team`).
- **Pass Number:** Defaults to `1` (increment if reviewing revisions after a prior `REV`).

## Step 1: Load Scoped Context
Follow `AGENTS.md` Section 3—do not scan the whole repository.

1. Look up the Target ID in `INDEX.md` (or `.hub/graph.json`) to resolve its path, status, altitude, and reverse links.
2. Read the target entity file.
3. Load `design/00-foundations/glossary.md` and any `active` `NFR` files linked via `governed_by` (plus any repo-wide `NFR`s relevant to the target's domain).
4. Load higher-altitude constraints:
   - **If `context` (`SYS`, `ACT`, `EXT`, `FLW`):** Load `design/01-context/system-context.md` and `conceptual-domain.md`.
   - **If `logical` (`CMP`, `CTR`, `DOM`):** Load the target's `parent`, linked `CTR`/`DOM`/`EXT` files, and any `accepted` `ADR`s in `governed_by`.
   - **If `execution` (`EPC`, `STR`, `VER`):** Load the parent `EPC`, all `implements` targets (`CMP`, `CTR`, `DOM`), `governed_by` (`NFR`, `ADR`), and `verified_by` (`VER`).
5. Check `INDEX.md` reverse links (`affected_by`) for any prior `REV` or open `QST` targeting this entity.

## Step 2: Evaluate Against the Altitude Rubric

### All Altitudes
- **Glossary alignment:** Terms match `glossary.md` exactly; no conflated nouns.
- **Guardrail compliance:** No conflicts with `active` `NFR`s or `accepted` `ADR`s.
- **Link integrity:** No dependencies on `superseded`, `deprecated`, or `rejected` entities.
- **Unresolved ambiguity:** Open questions are tracked as `QST` entities, not hand-waved in prose.

### 10,000' Context (`SYS`, `ACT`, `EXT`, `FLW`)
- Clear in-scope vs. out-of-scope boundaries; no premature implementation or tech-stack details.
- Every `FLW` names its participating actors (`involves`) and trust boundaries for sensitive data.
- Every `EXT` documents operational constraints (rate limits, SLAs) and degradation behavior.

### 1,000' Logical (`CMP`, `CTR`, `DOM`)
- Single clear owner per `DOM` (`parent: [CMP-XXX]` or `SYS-001`); no overlapping component ownership.
- Every `CTR` defines request/response schemas, auth, error codes, retryability, and versioning.
- Every `DOM` pairs logical attributes and business invariants with a complete Mermaid state machine and transition guard conditions.
- Failure modes and retry/fallback policies are explicit on every `CMP`.

### Ground Level Execution (`EPC`, `STR`, `VER`)
- **AI-executability:** A coding agent can implement the `STR` without guessing file paths, contract mappings, or error codes.
- **Atomic scope:** `STR` is tightly scoped (ideally 1–3 files/modules) with explicit In Scope / Out of Scope lists.
- **Deterministic verification:** `STR` links to a `VER` harness (or exact test commands) and lists concrete edge cases.

## Step 3: Determine Verdict & Lifecycle Status
- **`verdict: approved`** — Zero blockers; minor suggestions only. Set `status: resolved`.
- **`verdict: changes_requested`** — One or more blockers or material gaps must be fixed before the target moves to `approved`/`ready`. Set `status: open`.
- **`verdict: blocked`** — Cannot complete review due to an unanswered architectural question or missing upstream design. Set `status: open` and recommend opening a `QST`.

*Remember: `validate.py` blocks any target from moving to `approved` or `ready` while an `open` review has `verdict: changes_requested` or `blocked`.*

## Step 4: Scaffold & Write the Review
1. Run `make new` to scaffold the review and auto-update `INDEX.md`:

   ```bash
   make new TYPE=rev TITLE="Review <TARGET-ID> Pass <N>" OWNER="<@handle>" TARGET="<TARGET-ID>"
   ```

2. Edit the generated `REV-XXX` file:
   - Set `altitude` to match the target entity's altitude.
   - Set `**Pass:** <N>` in the body's Review Summary to this review's pass number.
   - Set `status` (`open` or `resolved`) and `verdict` (`approved`, `changes_requested`, or `blocked`) in frontmatter only—do **not** repeat Target or Verdict in the body.
   - Populate **Blockers (`[B1]`)**, **Gaps & Inconsistencies (`[G1]`)**, **Suggestions (`[S1]`)**, and the **Resolution Log**.
   - Never silently edit an `approved` target document during a review.

## Step 5: Verify
Run full repository checks before finishing:

```bash
make check
```
