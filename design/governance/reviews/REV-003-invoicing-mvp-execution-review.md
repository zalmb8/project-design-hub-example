---
id: REV-003
type: rev
title: "Invoicing MVP Execution Review"
altitude: execution
status: resolved
verdict: approved
owner: "@zalmb8"
updated: 2026-12-04
links:
  affects: [EPC-001, STR-001, VER-001]
---

# REV-003: Invoicing MVP Execution Review

## Review Summary
- Pass 2. The epic, its story and the verification harness now share one scope: creating invoices through `POST /v1/invoices` as defined by `CTR-001`. Every acceptance criterion in `STR-001` maps to a case in `VER-001`.

## Blockers (Must Fix)
- **[B1]** `VER-001` checked a cross-tenant `GET /v1/invoices/{id}`, an endpoint outside the epic's scope, leaving `POST` tenant isolation untested.

## Gaps & Inconsistencies
- **[G1]** `EPC-001` and `STR-001` did not implement the contract they depend on.
- **[G2]** No case proved that the same `Idempotency-Key` used by two tenants stays isolated.

## Suggestions (Non-Blocking)
- **[S1]** Generate the `VER-001` schema assertions from the `CTR-001` OpenAPI file so the two cannot drift.

## Resolution Log
| Finding | Status | Notes / Linked QST or ADR |
| :--- | :--- | :--- |
| B1 | Fixed | Replaced with `T5` (body `tenant_id` rejected) and `T6` (per-tenant idempotency keys). |
| G1 | Fixed | `implements: [CMP-001, CTR-001, DOM-001]` on both entities. |
| G2 | Fixed | Covered by `T6`. |
| S1 | Accepted | Left to the implementer of `STR-001`. |
