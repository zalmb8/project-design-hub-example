---
id: STR-001
type: str
title: "Implement POST /v1/invoices Endpoint"
altitude: execution
status: ready
owner: "@zalmb8"
updated: 2026-12-04
links:
  parent: [EPC-001]
  implements: [CMP-001, CTR-001, DOM-001]
  governed_by: [NFR-001]
  verified_by: [VER-001]
---

# STR-001: Implement POST /v1/invoices Endpoint

## Goal
Implement the idempotent `POST /v1/invoices` endpoint in `CMP-001` that creates a `draft` `DOM-001` invoice scoped to the authenticated tenant. The request, response and error shapes are defined by `CTR-001` and its OpenAPI spec; this story implements them and does not redefine them.

## Scope
**In Scope:**

- Request validation as specified in `CTR-001` (`amount_cents`, `currency`, required `Idempotency-Key` header).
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
1. Extract `tenant_id` from the verified JWT middleware; never accept `tenant_id` from the request body (`CTR-001` rejects it as an unknown field).
2. Validate the body against `CreateInvoiceRequest` in `CTR-001-invoices-api.openapi.yaml`.
3. Insert the invoice with `status = "draft"` using a unique constraint on `(tenant_id, idempotency_key)`. On conflict, return the existing record with `201 Created`.
4. Map failures to the status codes in the `CTR-001` Error & Failure Contract.

## Acceptance Criteria
- [ ] Valid requests create a `draft` invoice scoped to the JWT `tenant_id` and return `201 Created`.
- [ ] Duplicate `(tenant_id, idempotency_key)` requests return the original invoice without creating a second row.
- [ ] Every response matches the `CTR-001` OpenAPI schema for its status code.
- [ ] Invalid `amount_cents` or `currency` returns `422 Unprocessable Entity`.
- [ ] Missing or invalid JWT returns `401 Unauthorized`.

## Edge Cases & Error Handling
Status codes follow the `CTR-001` Error & Failure Contract.

| Scenario | Expected Behavior / Status Code |
| :--- | :--- |
| Missing `Idempotency-Key` header | `400 Bad Request` |
| `amount_cents` is `0` or negative | `422 Unprocessable Entity` |
| Body contains `tenant_id` | `422 Unprocessable Entity`, no row persisted |
| Database unavailable | `503 Service Unavailable` |

## Verification
- Must pass all cases in `VER-001` (`pytest tests/billing/test_invoices.py -v`).
