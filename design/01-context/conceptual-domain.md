# Conceptual Domain Model

The 10,000' view of the billing domain: the business concepts the platform deals in, how they relate, and where the domain ends. It names no technology and no logical components; those decisions live at lower altitudes. Terms follow the [glossary](../00-foundations/glossary.md).

## Core Concepts

- **Tenant** — an organization billing its own customers through the platform. The tenant is the unit of ownership and isolation.
- **Tenant API Client** — the software a tenant uses to act on the platform. It always acts as exactly one tenant.
- **Customer** — the party a tenant bills. Customers are known to the platform only as the recipient of an invoice.
- **Invoice** — a fixed amount, in one currency, owed by a customer to a tenant. Each invoice moves through a defined lifecycle.
- **Ledger** — the authoritative history of invoices and their state changes.

## Relationships

```mermaid
flowchart LR
    Tenant -- "operates 1..N" --> Client[Tenant API Client]
    Tenant -- "owns 0..N" --> Invoice
    Client -- "creates and manages" --> Invoice
    Invoice -- "billed to 1" --> Customer
    Invoice -- "recorded in" --> Ledger
```

- A tenant owns every invoice it creates; ownership never changes.
- A Tenant API Client acts for one tenant and can only reach that tenant's invoices.
- Each invoice is billed to exactly one customer, for one amount in one currency.
- Every change to an invoice is recorded in the ledger exactly once.

## Invoice Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Issued
    Draft --> Void
    Issued --> Paid
    Issued --> Void
    Paid --> [*]
    Void --> [*]
```

Paid and Void are terminal. An invoice's amount and currency are fixed once it is issued.

## Domain Rules

1. **Isolation first.** A tenant can never observe or affect another tenant's invoices, not even whether they exist.
2. **Positive, exact money.** Amounts are whole minor units of a named currency and always greater than zero.
3. **Safe retries.** A client may repeat a create request with the same idempotency key and get the original result; keys are private to each tenant.
4. **Nothing is lost or doubled.** Every invoice state change is durably recorded once.

## Boundaries

**Inside the domain:** creating invoices and moving them through their lifecycle, for many tenants at once.

**Outside the domain:** collecting payment (card processing, payment gateways), managing customer identities, and rendering or delivering invoice documents (PDF, email).
