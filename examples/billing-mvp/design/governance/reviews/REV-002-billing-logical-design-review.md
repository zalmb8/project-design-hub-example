---
id: REV-002
type: rev
title: "Billing Logical Design Review"
altitude: logical
status: resolved
verdict: approved
owner: "@zalmb8"
updated: 2026-12-12
links:
  affects: [CMP-001, CTR-001, DOM-001]
---

# REV-002: Billing Logical Design Review

## Review Summary
- Pass 2. The billing component, its invoice model and the new invoices contract are consistent with `NFR-001` and with each other. The wire format now lives in one place (`CTR-001`) instead of being restated in the component and the story.

## Blockers (Must Fix)
- **[B1]** No contract defined the HTTP interface, so request, response and error shapes were invented at execution altitude.

## Gaps & Inconsistencies
- **[G1]** The component listed a `GET /v1/invoices/{id}` endpoint that no epic, story or contract covers.
- **[G2]** The contract must state that `tenant_id` in the body is rejected, so isolation does not depend on implementation choice (carried forward from `REV-001` D1).

## Suggestions (Non-Blocking)
- **[S1]** Add a read contract (`GET /v1/invoices/{id}`) in a later slice, with cross-tenant reads returning `404` per `NFR-001`.

## Resolution Log
| Finding | Status | Notes / Linked QST or ADR |
| :--- | :--- | :--- |
| B1 | Fixed | `CTR-001` added with an OpenAPI 3.1 spec; `CMP-001` exposes it. |
| G1 | Fixed | Out-of-scope endpoint removed from `CMP-001` Interfaces. |
| G2 | Fixed | `CTR-001` rejects unknown fields, including `tenant_id`, with `422`. |
| S1 | Postponed | Out of scope for the invoicing MVP. |
| REV-001 D1 | Answered | Raised here as G2; `CTR-001` now rejects a body `tenant_id` as an unknown field with `422`. |
