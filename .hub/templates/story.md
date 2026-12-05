---
id: {{ID}}
type: str
title: "{{TITLE}}"
altitude: execution
status: draft
owner: "@handle"
updated: {{DATE}}
# repos: [service-repo]
links:
  parent: [EPC-001] # Required for STR
  implements: [CMP-001] # CMP, CTR, or DOM
  # governed_by: [NFR-001, ADR-001]
  # verified_by: [VER-001]
  # blocked_by: [QST-001]
  # informed_by: [SPK-001, ASM-001]
  # supersedes: STR-000
---

# {{ID}}: {{TITLE}}

## Goal
<!-- Concrete outcome of this story in 1-2 sentences. -->

## Scope
**In Scope:**

-

**Out of Scope:**

-

## Target Files / Modules
<!-- Exact paths or modules the agent should create or modify. Use `<repo-alias>:src/...` for multi-repo hubs (.hub/project.yaml), or `src/...` for single-repo hubs. -->
- `<repo-alias>:src/...` (or `src/...` in a single-repo hub)

## Implementation Details
<!-- Deterministic requirements: exact contract mappings, schema changes, or state transitions. -->
1.

## Acceptance Criteria
- [ ]
- [ ]

## Edge Cases & Error Handling
| Scenario | Expected Behavior / Status Code |
| :--- | :--- |
| | |

## Verification
<!-- Reference VER-XXX harness or exact test commands that must pass. -->
-
