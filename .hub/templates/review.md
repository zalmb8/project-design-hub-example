---
id: {{ID}}
type: rev
title: "{{TITLE}}"
altitude: logical # foundation | context | logical | execution
status: open # open | resolved
verdict: changes_requested # approved | changes_requested | blocked
owner: "@handle"
updated: {{DATE}}
links:
  affects: [CMP-001] # Target design entity under review
  # informed_by: [SPK-001, ASM-001, QST-001, ADR-001]
---

# {{ID}}: {{TITLE}}

## Review Summary
<!-- Review pass number and overall assessment in 2-3 sentences. Status, verdict and target live in the frontmatter only; do not repeat them here. -->
-

## Blockers (Must Fix)
<!-- Gaps, NFR violations, or contract mismatches that block approval. -->
- **[B1]**

## Gaps & Inconsistencies
<!-- Ambiguities, missing edge cases, or drift from higher-altitude docs that must be resolved AT THIS ALTITUDE (see the advisory-review skill's Altitude Filter for Findings). -->
- **[G1]**

## Suggestions (Non-Blocking)
- **[S1]**

## Deferred to Lower Altitude
<!-- Valid questions whose answer belongs to a lower-altitude entity (data invariants, state transitions, validation rules, UI behavior, setting precedence, interface/query semantics). Name the entity type (and ID if it exists) that must answer each one, and do not propose an answer here. These never affect the verdict. Delete this section if there are none. -->
- **[D1]** <question> → `DOM` (e.g., "Invoice domain model")

## Resolution Log
<!-- B#, G# and S# rows: Open, Fixed, Accepted, Postponed, or Won't Fix. D# rows: Deferred, naming the entity that must answer it in Notes. Upstream deferred items carried into this review (e.g., `REV-001 D1`): Answered, Open (name the G#/B# raised for it), or Deferred (name the new D#). -->
| Finding | Status | Notes / Linked QST or ADR |
| :--- | :--- | :--- |
| B1 | Open | |
| D1 | Deferred | `DOM` (e.g., "Invoice domain model") |
