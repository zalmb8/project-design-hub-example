---
id: NFR-001
type: nfr
title: "API Authentication and Tenant Isolation"
altitude: foundation
status: active
owner: "@zalmb8"
updated: 2026-12-04
links:
---

# NFR-001: API Authentication and Tenant Isolation

## Rule Statement
All non-public HTTP endpoints must authenticate callers with a signed JWT and scope every database read and write to the caller's `tenant_id` claim.

## Scope
- All internal and external REST/gRPC services under `02-logical/components/`.
- All multi-tenant domain models under `02-logical/domain-models/`.

## Measurable Thresholds
| Metric / Condition | Required Target |
| :--- | :--- |
| Unauthenticated request response | `401 Unauthorized` |
| Cross-tenant resource access | `404 Not Found` (no existence leak) |
| Token signature verification latency | Under 5 ms p99 |

## Enforcement & Verification
- Verified by contract and integration test suites (`VER-XXX`) covering missing, expired, and cross-tenant tokens.

## Exceptions
- Health check endpoints (`/healthz`, `/readyz`) are exempt and must return no tenant data.
