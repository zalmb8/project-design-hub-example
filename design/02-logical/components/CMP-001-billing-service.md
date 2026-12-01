---
id: CMP-001
type: cmp
title: "Billing Service"
altitude: logical
status: approved
owner: "@handle"
updated: 2026-11-30
links:
  parent: [SYS-001]
  governed_by: [NFR-001, ADR-001]
---

# CMP-001: Billing Service

## Purpose & Boundaries
Owns invoice creation, lifecycle state transitions, and ledger persistence. Explicitly does **not** own payment card processing or customer identity management.

## Responsibilities
- Validate and persist new draft invoices scoped to a tenant.
- Enforce legal invoice state transitions defined in `DOM-001`.
- Expose idempotent invoice creation endpoints.

## Tech Stack & Runtime
- **Language / Framework:** Python 3.12 / FastAPI
- **Data Store:** PostgreSQL 16
- **Deployment Unit:** Stateless container service

## Interfaces
- **Exposes:** `POST /v1/invoices` (draft creation), `GET /v1/invoices/{id}`
- **Consumes:** None in MVP slice

## Owned Data & State
- `DOM-001` (`Invoice` aggregate)

## Failure Modes & Resilience
| Dependency / Failure | Expected Behavior | Fallback / Retry Policy |
| :--- | :--- | :--- |
| PostgreSQL unavailable | Return `503 Service Unavailable` | Caller retries with same `Idempotency-Key` |
| Duplicate `Idempotency-Key` | Return original `201` response | No duplicate row created |
