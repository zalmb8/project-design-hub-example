---
id: EPC-001
type: epc
title: "Invoicing MVP"
altitude: execution
status: ready
owner: "@handle"
updated: 2026-11-30
links:
  implements: [CMP-001, DOM-001]
  governed_by: [NFR-001]
  verified_by: [VER-001]
---

# EPC-001: Invoicing MVP

## Goal
Deliver the core invoice creation endpoint and persistence layer for `CMP-001`, enforcing `DOM-001` invariants and `NFR-001` tenant isolation.

## Scope
**In Scope:**

- `POST /v1/invoices` endpoint and idempotent persistence.
- Automated verification harness (`VER-001`).

**Out of Scope:**

- PDF rendering and email delivery.
- Payment gateway webhooks.

## Execution Order & Dependencies
1. `STR-001` — Implement `POST /v1/invoices` endpoint and persistence.
2. `VER-001` — Run invoice lifecycle and auth verification suite.

## Exit Criteria
- [ ] All child stories (`STR`) marked `done`
- [ ] All linked verification specs (`VER`) passing
