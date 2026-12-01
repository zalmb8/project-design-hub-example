---
id: VER-001
type: ver
title: "Invoice Lifecycle and Auth Verification"
altitude: execution
status: ready
owner: "@handle"
updated: 2026-11-30
links:
  parent: [EPC-001]
  governed_by: [NFR-001]
---

# VER-001: Invoice Lifecycle and Auth Verification

## Purpose
Proves that `POST /v1/invoices` enforces `DOM-001` invariants, idempotency, and `NFR-001` authentication and tenant isolation.

## Harness & Execution Command
```bash
pytest tests/billing/test_invoices.py -v
```

## Test Matrix / Golden I/O
| Case ID | Input / Precondition | Expected Output / State |
| :--- | :--- | :--- |
| `T1` | Valid JWT, `amount_cents: 2500`, `currency: "USD"`, new `Idempotency-Key` | `201 Created`, `status: "draft"`, persisted under JWT `tenant_id` |
| `T2` | Repeat `T1` with same `Idempotency-Key` | `201 Created` with identical invoice `id`, no duplicate row |
| `T3` | Valid JWT, `amount_cents: 0` | `422 Unprocessable Entity`, no row persisted |
| `T4` | Missing or invalid JWT | `401 Unauthorized` |

## Non-Functional & Edge Checks
- Confirm cross-tenant `GET /v1/invoices/{id}` returns `404 Not Found`.

## Pass Criteria
- Zero test failures from `pytest tests/billing/test_invoices.py -v`.
