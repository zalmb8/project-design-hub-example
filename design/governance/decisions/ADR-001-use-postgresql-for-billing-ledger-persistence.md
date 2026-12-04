---
id: ADR-001
type: adr
title: "Use PostgreSQL for Billing Ledger Persistence"
altitude: logical # foundation | context | logical | execution
status: accepted
owner: "@zalmb8"
updated: 2026-12-04
links:
---

# ADR-001: Use PostgreSQL for Billing Ledger Persistence

## Context
<!-- What architectural problem or constraint forced this decision? -->
`CMP-001` must store invoices durably, enforce idempotent creation per tenant, and keep every read and write scoped to one tenant (`NFR-001`). Invoice state changes (`DOM-001`) must never be lost or applied twice.

## Decision Drivers
- Transactional guarantees for invoice state transitions.
- A unique constraint on `(tenant_id, idempotency_key)` to make retries safe.
- Mature tooling and operational familiarity on the team.

## Options Considered
1. **Option A:** PostgreSQL <!-- Pros / Cons --> ACID transactions and unique constraints out of the box; vertical scaling limits are far above MVP volume.
2. **Option B:** DynamoDB <!-- Pros / Cons --> Managed scaling, but idempotency and multi-item transitions need conditional writes and more application code.

## Decision
<!-- State the chosen option clearly in active voice. -->
We use PostgreSQL 16 as the system of record for invoices in `CMP-001`.

## Consequences
- **Positive:** Idempotency and invariants are enforced by the database, not only by application code.
- **Negative / Trade-offs:** The service owns schema migrations and connection pooling.
- **Follow-up Actions:** <!-- Note which design nodes must add `governed_by: [ADR-001]` --> `CMP-001` lists `governed_by: [ADR-001]`.
