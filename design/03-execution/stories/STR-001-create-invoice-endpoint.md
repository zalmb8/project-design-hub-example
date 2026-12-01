---
id: STR-001
type: str
title: "Implement POST /v1/invoices Endpoint"
altitude: execution
status: ready
owner: "@handle"
updated: 2026-11-30
links:
  parent: [EPC-001]
  implements: [CMP-001, DOM-001]
  governed_by: [NFR-001]
  verified_by: [VER-001]
---

# STR-001: Implement POST /v1/invoices Endpoint

## Goal
Implement the idempotent `POST /v1/invoices` endpoint in `CMP-001` that creates a `draft` `DOM-001` invoice scoped to the authenticated tenant.

## Scope
**In Scope:**

- Request validation (`amount_cents` greater than `0`, 3-letter ISO-4217 `currency`, required `Idempotency-Key` header).
- Tenant extraction from verified JWT (`NFR-001`).
- Idempotent insert into the `invoices` table.

**Out of Scope:**

- Transitioning invoices from `draft` to `issued`.
- Listing or deleting invoices.

## Target Files / Modules
- `src/billing/routes/invoices.py`
- `src/billing/models/invoice.py`
- `tests/billing/test_invoices.py`

## Implementation Details
1. Extract `tenant_id` from the verified JWT middleware; never accept `tenant_id` from the request body.
2. Validate `amount_cents` is an integer strictly greater than `0` and `currency` matches `^[A-Z]{3}$`.
3. Insert the invoice with `status = "draft"` using a unique constraint on `(tenant_id, idempotency_key)`. On conflict, return the existing record with `201 Created`.

## Acceptance Criteria
- [ ] Valid requests create a `draft` invoice scoped to the JWT `tenant_id` and return `201 Created`.
- [ ] Duplicate `(tenant_id, idempotency_key)` requests return the original invoice without creating a second row.
- [ ] Invalid `amount_cents` or `currency` returns `422 Unprocessable Entity`.
- [ ] Missing or invalid JWT returns `401 Unauthorized`.

## Edge Cases & Error Handling
| Scenario | Expected Behavior / Status Code |
| :--- | :--- |
| Missing `Idempotency-Key` header | `400 Bad Request` |
| `amount_cents` is `0` or negative | `422 Unprocessable Entity` |
| Database unavailable | `503 Service Unavailable` |

## Verification
- Must pass all cases in `VER-001` (`pytest tests/billing/test_invoices.py -v`).
