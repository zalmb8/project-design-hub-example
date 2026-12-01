---
id: DOM-001
type: dom
title: "Invoice"
altitude: logical
status: approved
owner: "@handle"
updated: 2026-11-30
links:
  parent: [CMP-001]
  governed_by: [NFR-001]
---

# DOM-001: Invoice

## Overview
Represents a tenant-scoped billing record issued to a customer for a fixed monetary amount.

## Logical Attributes
| Attribute | Logical Type | Required | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `id` | UUID | Yes | Immutable primary identifier |
| `tenant_id` | UUID | Yes | Derived from caller JWT (`NFR-001`) |
| `amount_cents` | Integer | Yes | Must be strictly greater than `0` |
| `currency` | String (ISO-4217) | Yes | 3-letter uppercase code (e.g., `USD`) |
| `status` | Enum | Yes | `draft`, `issued`, `paid`, `void` |
| `idempotency_key` | String | Yes | Unique per `(tenant_id, idempotency_key)` |

## Relationships & Cardinality
- `Tenant` **1 : N** `Invoice` — Every invoice belongs to exactly one tenant.

## Business Invariants
1. `amount_cents` must be strictly greater than `0`.
2. `tenant_id` is immutable after creation.
3. A `void` or `paid` invoice is terminal and cannot transition to any other state.

## State Machine
```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Issued : issue()
    Draft --> Void : void()
    Issued --> Paid : mark_paid()
    Issued --> Void : void()
    Paid --> [*]
    Void --> [*]
```

## Transition Rules
| From | To | Trigger | Guard Condition |
| :--- | :--- | :--- | :--- |
| `Draft` | `Issued` | `issue()` | `amount_cents` greater than `0` and valid `currency` |
| `Issued` | `Paid` | `mark_paid()` | Payment confirmation recorded |
| `Draft` / `Issued` | `Void` | `void()` | Invoice is not already `Paid` |
