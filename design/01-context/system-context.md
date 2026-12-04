---
id: SYS-001
type: sys
title: "System Context"
altitude: context
status: approved
owner: "@zalmb8"
updated: 2026-12-04
links:
  governed_by: [NFR-001]
  # verified_by: [VER-001]
  # blocked_by: [QST-001]
  # informed_by: [SPK-001, RFC-001, ASM-001]
---

# SYS-001: System Context

## Purpose
<!-- Why this system exists and the core problem it solves. -->
A multi-tenant billing platform that lets each tenant create and track invoices for its own customers. This is the hub's example system: it shows how a design flows from context down to logical design and executable stories. The domain concepts are described in the [conceptual domain model](conceptual-domain.md).

## System Boundaries
**In Scope:**

- Invoice creation and lifecycle (draft, issued, paid, void).
- Tenant-scoped, authenticated API access (`NFR-001`).

**Out of Scope:**

- Payment card processing.
- Customer identity management.
- PDF rendering and email delivery.

## Context Diagram
```mermaid
flowchart LR
    Client[Tenant API Client] -- "Creates and tracks invoices" --> Platform[SYS-001: Billing Platform]
```

## Key Actors & External Systems
- **Actors:** <!-- Summarize ACT-XXX roles --> Tenant API clients that create and read invoices (no `ACT` entities yet).
- **External Dependencies:** <!-- Summarize EXT-XXX integrations --> None in the MVP slice.

## Success Metrics
- No cross-tenant data access (`NFR-001`).
- Retried invoice requests with the same `Idempotency-Key` never create duplicates.
