---
id: VER-001
type: ver
title: "Invoice Lifecycle and Auth Verification"
altitude: execution
status: ready
owner: "@zalmb8"
updated: 2026-12-04
links:
  parent: [EPC-001]
  governed_by: [NFR-001]
---

# VER-001: Invoice Lifecycle and Auth Verification

## Purpose
Proves that `POST /v1/invoices` conforms to `CTR-001` and enforces `DOM-001` invariants, idempotency, and `NFR-001` authentication and tenant isolation.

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
| `T5` | Valid JWT for tenant A, body includes `tenant_id` of tenant B | `422 Unprocessable Entity`, no row persisted for either tenant |
| `T6` | Tenants A and B each send a valid request with the same `Idempotency-Key` | Two distinct `201 Created` invoices with different `id`s, each persisted under its own JWT `tenant_id` |

## Non-Functional & Edge Checks
- Confirm every `POST /v1/invoices` response body validates against the `CTR-001` OpenAPI schema for its status code.
- Confirm no response body exposes `tenant_id` or data from another tenant.

## Pass Criteria
- Zero test failures from `pytest tests/billing/test_invoices.py -v`.
