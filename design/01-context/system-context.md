---
id: SYS-001
type: sys
title: "System Context"
altitude: context
status: approved
owner: "@handle"
updated: 2026-11-30
links:
  # governed_by: [NFR-001, ADR-001]
  # verified_by: [VER-001]
  # blocked_by: [QST-001]
  # informed_by: [SPK-001, RFC-001, ASM-001]
---

# SYS-001: System Context

## Purpose
<!-- Why this system exists and the core problem it solves. -->
A multi-tenant billing platform that lets each tenant create and track invoices for its own customers. This is the hub's example system; the billing slice (`CMP-001`, `DOM-001`, `EPC-001`) shows how a design flows from context to stories.

## System Boundaries
**In Scope:**

- Invoice creation and lifecycle (`CMP-001`, `DOM-001`).
- Tenant-scoped, authenticated API access (`NFR-001`).

**Out of Scope:**

- Payment card processing.
- Customer identity management.
- PDF rendering and email delivery.

## Context Diagram
```mermaid
flowchart LR
    Client[Tenant API client] --> Billing[CMP-001: Billing Service]
    Billing --> DB[(PostgreSQL)]
```

## Key Actors & External Systems
- **Actors:** <!-- Summarize ACT-XXX roles --> Tenant API clients that create and read invoices (no `ACT` entities yet).
- **External Dependencies:** <!-- Summarize EXT-XXX integrations --> None in the MVP slice.

## Success Metrics
- No cross-tenant data access (`NFR-001`).
- Retried invoice requests with the same `Idempotency-Key` never create duplicates.
