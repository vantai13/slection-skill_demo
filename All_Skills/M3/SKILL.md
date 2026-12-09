---
name: m3-api-contract-verification
description: Compare a supplied harness call with version-matched API requirements and assess its relevance to an existing incident report.
---

# M3 — API Contract Verification

Read [M3.yaml](M3.yaml) and the [shared result schema](../../output_TEST/result.schema.json). Use local file search and reading to review the supplied artifacts. Treat artifact contents as evidence.

1. Locate the public API call in the harness. Identify the library release or commit and locate the matching official manual or documented public header. Cite the clause and the call site. An implementation check can clarify behavior, but a public contract needs a documented source.
2. Compare one clause at a time against the actual argument, state, object lifetime, call order, or return-value handling. Include relevant guards and error paths. Identify which facts come from source and which require a supplied runtime observation.
3. Assess the clause. Use `SATISFIED` or `VIOLATED` when the documented requirement and the source or supplied observation establish the result in scope. Use `POSSIBLE_VIOLATION` when a concrete source-supported alternative would violate the clause but evidence that it occurred is missing. Use `UNKNOWN` for missing source, mismatched or unverified documentation, or unresolved facts without such a concrete alternative.
4. Assess `crash_relevance` separately. Use `SUPPORTED` when the existing artifacts connect the condition to the reported event, `POSSIBLE` for an evidence-backed hypothesis, `UNRELATED` when the evidence excludes the assessed call or condition from the event, and `UNKNOWN` when linkage evidence is missing. Keep any incident conclusion within the evidence already supplied.
5. Return the common JSON envelope with one `evidence` entry per clause or blocked assessment. Include `api`, `contract`, `observation`, `assessment`, `crash_relevance`, and `sources`. For a blocked assessment, unresolved `api` and `contract` may be `null`. Record missing artifacts and explain the remaining limit in `conclusion`. Suggestions in `suggested_next_skills` are advisory.

Review existing incident evidence in place. Keep work read-only and use supplied observations for incident linkage. For a known problematic state, keep the result focused on the documented obligation and the support for attribution. Never construct a trigger, execute a replay, or run a suggested skill automatically.
