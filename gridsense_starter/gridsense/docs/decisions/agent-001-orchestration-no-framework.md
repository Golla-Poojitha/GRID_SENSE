# Decision record

**Title:** Agent orchestration: own bounded loop, no agent framework
**Squad / author:** Operations Agent squad
**Status:** accepted

## Context
The agent must choose tools at run time, stay inside budgets, log every step, stop at an approval gate and never let
complaint text change its tools. Graders ask why this is an agent and not a fixed workflow.

## Options considered
1. Agent framework with LLM function-calling (LLM picks tools and arguments).
2. Fixed workflow: always call all six tools in the same order.
3. Own bounded loop: code chooses the next allow-listed tool from observations; LLM used only for extraction and drafting.

## Decision
Option 3. Tool choice depends on what has been observed: the extracted category, whether the feeder is in an active
outage (adds `get_forecast`), whether a cluster exists, meter/billing complaints (adds `get_anomaly_flags`), safety
hazards (crews + knowledge). This is run-time choice from observations (agentic), but the policy is deterministic, so
injected text cannot add tools or change arguments, and behaviour is testable. A framework added dependencies and hidden
prompts without adding a safety property we need.

## Consequences
Easier: testing (66 tests, 35-scenario suite), auditing, no dependency on function-calling quality, works with the
offline stub. Harder: new situations need a code change to the policy. Revisit if complaint types grow beyond what a
small rule set can route, or if a framework offers the same allow-list and budget guarantees.
