---
id: CTR-001
type: ctr
title: "Invoices HTTP API"
altitude: logical
status: approved
owner: "@zalmb8"
updated: 2026-12-04
spec: CTR-001-invoices-api.openapi.yaml
links:
  parent: [SYS-001]
  governed_by: [NFR-001]
---

# CTR-001: Invoices HTTP API

## Overview
The public HTTP interface through which a Tenant API Client creates invoices. The billing platform is the producer; tenant-operated clients are the consumers. Transport is JSON over HTTPS (REST). The machine-readable definition is the OpenAPI 3.1 document named in `spec`; this page states the semantics that the schema alone cannot express.

## Interface Definition
- **Protocol:** HTTPS, `application/json` request and response bodies.
- **Operation / Topic:** `POST /v1/invoices` — create a Draft Invoice for the calling tenant.
- **Auth:** `Authorization: Bearer <JWT>`. The token must carry a `tenant_id` claim; the invoice is always created under that tenant (`NFR-001`). Any `tenant_id` sent in the body is rejected as an unknown field.
- **Idempotency:** The `Idempotency-Key` header is required (1-255 printable ASCII characters). Keys are scoped per tenant.

## Request / Event Schema
```json
{
  "amount_cents": 2500,
  "currency": "USD"
}
```

- `amount_cents` — integer, strictly greater than `0`.
- `currency` — ISO-4217 code matching `^[A-Z]{3}$`.
- No other fields are accepted.

## Response / Ack Schema
`201 Created`:

```json
{
  "id": "6f1c2b9e-3d4a-4b8e-9a51-1f2d3c4b5a69",
  "amount_cents": 2500,
  "currency": "USD",
  "status": "draft",
  "created_at": "2026-12-04T10:15:00Z"
}
```

A repeat of a request with the same `Idempotency-Key` from the same tenant returns `201 Created` with the original invoice body; no second invoice is created. The response never includes `tenant_id`.

## Error & Failure Contract
| Code / Condition | Meaning | Retryable |
| :--- | :--- | :--- |
| `400 Bad Request` | `Idempotency-Key` header missing or malformed, or the body is not valid JSON. | No — fix the request. |
| `401 Unauthorized` | Bearer token missing, expired, or failing signature verification. | No — obtain a valid token first. |
| `422 Unprocessable Entity` | Body is well-formed but violates the schema: `amount_cents` not greater than `0`, invalid `currency`, or an unknown field such as `tenant_id`. | No — fix the request. |
| `503 Service Unavailable` | The platform cannot durably record the invoice right now. Nothing was created. | Yes — retry with the **same** `Idempotency-Key`. |

Error bodies use one shape: `{"error": {"code": "<machine_code>", "message": "<human text>"}}`.

## Compatibility & Versioning
- The major version is in the path (`/v1`). Breaking changes (removing or renaming fields, tightening validation, changing status codes) ship only under a new major path.
- Additive changes (new optional response fields) may ship within `v1`; clients must ignore unknown response fields.
- A superseded major version stays available for at least 6 months after its successor is `approved`.
