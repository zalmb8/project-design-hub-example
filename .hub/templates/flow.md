---
id: {{ID}}
type: flw
title: "{{TITLE}}"
altitude: context
status: draft
owner: "@handle"
updated: {{DATE}}
links:
  parent: [SYS-001]
  # involves: [ACT-001]
  # consumes: [CTR-001, EXT-001]
  # governed_by: [NFR-001, ADR-001]
  # verified_by: [VER-001]
  # blocked_by: [QST-001]
  # informed_by: [SPK-001, RFC-001, ASM-001]
  # supersedes: FLW-000
---

# {{ID}}: {{TITLE}}

## Trigger & Outcome
- **Trigger:**
- **Happy-Path Outcome:**

## Sequence Diagram
```mermaid
sequenceDiagram
    participant A as ACT-001
    participant S as SYS-001
    participant E as EXT-001
    A->>S: Request
    S->>E: Downstream call
    E-->>S: Response
    S-->>A: Result
```

## Data Movement & Trust Boundaries
<!-- Note sensitive data (PII, tokens, financial records) crossing boundaries. -->
-

## Failure Paths
| Step / Failure | Recovery or Compensation |
| :--- | :--- |
| | |
