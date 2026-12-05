---
id: {{ID}}
type: ctr
title: "{{TITLE}}"
altitude: logical
status: draft
owner: "@handle"
updated: {{DATE}}
# spec: {{ID}}-<slug>.openapi.yaml
links:
  parent: [SYS-001] # SYS or EXT
  # governed_by: [NFR-001, ADR-001]
  # verified_by: [VER-001]
  # blocked_by: [QST-001]
  # informed_by: [SPK-001, RFC-001, ASM-001]
  # supersedes: CTR-000
---

# {{ID}}: {{TITLE}}

## Overview
<!-- Purpose of this interface, producer/consumer roles, and transport protocol (REST, gRPC, Event, etc.). -->

## Interface Definition
<!-- Endpoint, topic name, or method signature. -->
- **Protocol:**
- **Operation / Topic:**
- **Auth:**

## Request / Event Schema
```json
{
  "id": "uuid",
  "payload": {}
}
```

## Response / Ack Schema
```json
{
  "status": "ok"
}
```

## Error & Failure Contract
| Code / Condition | Meaning | Retryable |
| :--- | :--- | :--- |
| | | |

## Compatibility & Versioning
<!-- Backward-compatibility guarantees and deprecation rules. -->
-
