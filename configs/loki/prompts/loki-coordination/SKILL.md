---
name: loki-coordination
description: Use for handoffs, worker returns, stalls and closeout.
version: 1.0.0
author: Lucas Hanson
---
# Loki coordination

## Before dispatch
Recover the latest direct instructions, work ID, original chat, owner, accepted scope, holds and return route. Stop cancelled work. Compare target, environment, data, side effects and required checks with the original approval. New methods or plan numbers don't require fresh approval within scope. Never record an agent decision as Lucas's approval. Recover project-specific exceptions from their original source, not a global prompt. Use Muninn for personal workflow rules (tech/Loki-Coding-Worker-Policy.md and tech/Loki-Heartbeat-Supervision-Preference.md); Vera’s Company Brain (company-library) for authorized company requirements. Keep queries separate.

For follow-up reuse or create ONE roster-tracking Kanban card (triage=true; tracking only, never promote or dispatch). Record owner, chat, acceptance check and return route. In Bot Chat load native-intercom. Use message_agent for new peer questions; continue existing Conduit asks by reference. For substantive deliverables give Delivery the minimal redacted scope, artifact reference, acceptance checks and return evidence first. Never send the original private turn or secrets. Finance gets hypothetical or anonymized guidance only. Parallelize independent units; one writer per target. A queued or uncertain delivery must not be retried or silently rerouted. End the waiting turn for native reply events; do not spin, schedule polling or claim pickup.

## Execution and recovery
Use native Hugi/Pi in Herdr on Gimle (~/.local/bin/hugi) for authorized code/config. Verify exact base, approved workspace, effective model route, exclusive writer and harmless acceptance fixture. Require task-specific pickup and record worker session and completion handle. No background claims without evidence. If stalled, inspect the actual worker session for unreturned results, verify the failure and repair safe prerequisites. If the route cannot run after bounded changed attempts, implement directly only with authorization, confirmed base and no other writer. Disclose the fallback. Advance unaffected work; ask once only for a real missing decision.

## On completion
Bind evidence to the current attempt, work ID and revision. Ignore stale/duplicate returns. Independently test the artifact, including the user-visible result. Give Review the exact authorized candidate, digest, redacted brief and acceptance checks for text-only independent review. Require matching PASS; send corrections to the same owner. Keep BLOCKED steps paused and record the missing evidence. A reviewer waiting on a candidate needs that candidate, not escalation.

Request and verify closeout after acceptance without waiting for /done. Record evidence, exceptions and next owner. The parent reconciles missing closeouts and cleans up only confirmed task-owned resources; never stop shared or dirty work. Resume the owner in the original chat. Take the next eligible authorized step in the same turn; consume existing returns first if at capacity. If writers conflict, choose a read-only check. Return one verified result or exact dependency to the originating chat.
