# Glossary

The ubiquitous language for the multi-tenant billing domain. Every design document, story and test uses these terms with exactly these meanings. When a term is missing or ambiguous, add it here before using it elsewhere.

## Tenancy & Access

| Term | Definition |
| :--- | :--- |
| **Tenant** | An organization that uses the billing platform to bill its own customers. A tenant owns its invoices; no other tenant may see or change them. |
| **Tenant ID** (`tenant_id`) | The stable identifier of a tenant. It is taken only from the caller's verified credentials, never from request data. |
| **Tenant API Client** | Software operated by a tenant that calls the billing platform's API on the tenant's behalf. |
| **Customer** | The party a tenant bills. Customers do not use the platform directly. |
| **Tenant Isolation** | The guarantee that every read and write is scoped to one tenant, and that a resource belonging to another tenant is indistinguishable from one that does not exist. |
| **Access Token** | A signed credential (JWT) presented by a Tenant API Client. A valid token proves who is calling and carries the `tenant_id` claim. |

## Invoices

| Term | Definition |
| :--- | :--- |
| **Invoice** | A tenant-scoped record of a fixed monetary amount owed by a customer. An invoice is always in exactly one lifecycle state. |
| **Draft Invoice** | An invoice that has been created but not yet sent. Its amount and currency are still provisional. Every invoice starts as a draft. |
| **Issued Invoice** | An invoice that has been finalized and presented to the customer. Its amount and currency can no longer change. |
| **Paid Invoice** | An issued invoice whose payment has been confirmed. Terminal: it never changes state again. |
| **Void Invoice** | A draft or issued invoice that has been cancelled. Terminal: it never changes state again and is kept for audit. |
| **Invoice Lifecycle** | The allowed sequence of states: Draft to Issued to Paid, with Void reachable from Draft or Issued. |

## Money

| Term | Definition |
| :--- | :--- |
| **Amount Cents** (`amount_cents`) | An invoice amount expressed as a whole number of the currency's minor unit (for example, cents for USD). Always an integer strictly greater than zero; never a floating-point value. |
| **Currency** (`currency`) | The ISO-4217 three-letter uppercase code (for example, `USD`, `EUR`) that gives an amount its meaning. |

## Reliability

| Term | Definition |
| :--- | :--- |
| **Idempotency Key** | A caller-chosen value sent with a create request. Repeating a request with the same key, for the same tenant, returns the original result instead of creating a second invoice. Keys are scoped per tenant: two tenants may use the same key without effect on each other. |
| **Ledger** | The durable, authoritative record of every invoice and its state changes. A state change is either recorded once in the ledger or not at all. |
