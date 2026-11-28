# Design

## Context
Use existing transactions, JSON run documents, effect journal, registry and request/worker boundaries.

## Decisions
Store frozen input and digest by logical node, pin inputs before approval, and retain them across retries. New runs use per-step effect identity; legacy journal rows retain their keys and ambiguous cross-step reuse is blocked. Add state_version compare-and-swap to saves. Separate failure finalization from edge routing. Return typed worker dispatch categories and publish sanitized health. Central logging uses an allowlist of metadata, contextvars and one rotating file per PID. Resolve objective sources before Overview discovery and persist the pin.

## Non-goals
No executor redesign, tracing platform, frontend changes, new recovery framework or live credential remediation.

## Risks
Recovery/replanning must invalidate only replaced logical inputs; legacy effects must never replay. Validate focused fixtures and PostgreSQL in an isolated schema if available.
