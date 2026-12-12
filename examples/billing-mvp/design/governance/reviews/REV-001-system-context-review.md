---
id: REV-001
type: rev
title: "System Context Review"
altitude: context
status: resolved
verdict: approved
owner: "@zalmb8"
updated: 2026-12-12
links:
  affects: [SYS-001]
---

# REV-001: System Context Review

## Review Summary
- Pass 2. The first pass found logical-layer detail leaking into the 10,000' view. After revision, `SYS-001` reads as a black-box C4 Level 1 context: one actor, one system, a clear boundary, and measurable success metrics tied to `NFR-001`.

## Blockers (Must Fix)
- **[B1]** The context diagram showed an internal component and its database, which belong at logical altitude.

## Gaps & Inconsistencies
- **[G1]** Purpose and System Boundaries cited component, domain-model and epic IDs, coupling the context layer to lower altitudes.
- **[G2]** `NFR-001` was cited in prose but not linked through `governed_by`.

## Suggestions (Non-Blocking)
- **[S1]** Add `ACT` entities once a second actor type (for example, a tenant administrator) appears.

## Deferred to Lower Altitude
- **[D1]** When a request body carries a `tenant_id`, is the request rejected or is the field ignored? The trust boundary itself is settled here (the glossary takes the tenant only from verified credentials); how the API treats the stray field is interface semantics, so `SYS-001` should not answer it. → `CTR` (Invoices API contract)

## Resolution Log
| Finding | Status | Notes / Linked QST or ADR |
| :--- | :--- | :--- |
| B1 | Fixed | Diagram reduced to Tenant API Client and the billing platform. |
| G1 | Fixed | Lower-altitude IDs removed; prose now points to the conceptual domain model. |
| G2 | Fixed | `governed_by: [NFR-001]` added. |
| S1 | Postponed | Revisit when a new actor is introduced. |
| D1 | Deferred | `CTR` (Invoices API contract) |
