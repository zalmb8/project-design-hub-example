# Conceptual Domain Model

The 10,000' view of the problem domain: the core business concepts, how they relate, and where the domain ends. Keep this altitude technology-agnostic; component boundaries and storage choices live under `design/02-logical/`. Terms follow the [glossary](../00-foundations/glossary.md).

## Core Concepts

- **Concept** — <!-- Define each major business concept in plain language. -->

## Relationships

```mermaid
flowchart LR
    ConceptA[Concept A] -- "relates to" --> ConceptB[Concept B]
```

## Domain Rules

1. <!-- Capture business invariants that hold regardless of implementation. -->

## Boundaries

**Inside the domain:** <!-- What capabilities and responsibilities belong to this system. -->

**Outside the domain:** <!-- What is explicitly delegated to external systems or out of scope. -->
