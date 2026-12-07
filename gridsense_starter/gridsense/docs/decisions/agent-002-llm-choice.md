# Decision record

**Title:** Language model: Groq `openai/gpt-oss-20b`, with an offline deterministic stub
**Squad / author:** Operations Agent squad
**Status:** accepted

## Context
The LLM is used for two narrow jobs: structured extraction and drafting ticket/customer text. CI must run without
secrets or network. The free Gemini tier allowed only 20 requests/day, too few for the benchmark and scenario suite.

## Options considered
1. Gemini Flash (free tier, 20 requests/day per model).
2. Groq `openai/gpt-oss-20b` via the OpenAI-compatible API (free tier, higher limits, fast).
3. Rules only (no LLM).

## Decision
Option 2 for real runs, plus a deterministic keyword stub used when no key is set (tests, CI, offline demo).
`temperature=0`, retry on 429/5xx with Retry-After (max 3), no retry on 401/403. A `User-Agent` header is required
(Groq returned 403 without it). Measured on the 40 held-out complaints: schema validity 100%, hazard recall/precision
100%, category accuracy 62.5% (stub 82.5%). All LLM category errors were outage_feeder -> no_power_single: the label
reflects the feeder state, the text describes one house. Priority uses tool-verified outage/cluster data, so this error
does not lower priority for real feeder outages.

## Consequences
Every call path has a non-LLM fallback (escalate on extraction failure, template plan). The stub keeps CI deterministic.
We did not tune prompts on the held-out set. Revisit category definitions (aligned with SOP-01) using separate data.
