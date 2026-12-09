---
name: m4-public-api-reachability
description: Review the feasibility of a public API path to a named program state, using source-backed branch, state, and build conditions.
---

# M4 — Public API Reachability Analysis

Use the response fields provided by the runner. For standalone use, consult the [shared result schema](../../output_TEST/result.schema.json). [M4.yaml](M4.yaml) provides metadata for selection. Use local file search and reading to review the supplied artifacts.

1. Record the target location and any state predicate that distinguishes reaching the function from reaching the intended state. Verify the library version and the public entry from a manual, public header, or supplied interface definition.
   Record the supplied version or commit in `source_revision`. If the target refers to a particular build and its revision is unverified, use `null`, list `library_version` as missing, and limit any feasibility claim to the supplied source snapshot. A `static` internal function is not itself a public entry.
2. For a benign example or ordinary program state, identify a candidate path in the source. For an existing crash or security incident, review only the candidate path and observations already supplied. If a relevant path is missing, record that dependency and stop the path review.
3. Verify each call edge. Track the same value or object through argument passing and assignments. Record relevant guards, early returns, state requirements, and build-dependent branches. Express each condition with its source reference and note whether it is established or unresolved.
4. Assess each path. Use `REACHABLE` for a source-backed path whose conditions are established as compatible in scope, `POSSIBLY_REACHABLE` when a concrete path remains plausible with unresolved conditions, `PATH_INFEASIBLE` when verified conditions contradict each other on that path, and `UNKNOWN` when the path or target cannot be assessed. Missing build configuration is an unresolved condition when a conditional branch controls the only supplied path.
5. Return the common JSON envelope with `target_state` and one `evidence` entry per assessed path. Include `public_api`, `call_path`, `path_conditions`, `assessment`, and `sources`. If the assessment is blocked, `public_api` may be `null` and `call_path` and `path_conditions` may be empty. In `conclusion`, give the scope of the reviewed paths. A rejected path only supports a conclusion about that path. Suggestions in `suggested_next_skills` are advisory.
   Use `SUCCESS` when assessment is complete for the given scope, `PARTIAL` for a concrete candidate with an unresolved condition, and `INSUFFICIENT_INPUT` when no candidate can be assessed. For synthetic fixtures referring to artifact contents, `sources.locator` is a one-based line number or range inside the named artifact, such as `3` or `2-4`. Preserve the fixture's `cid` and `target_state` verbatim.

Keep incident work to defensive review of supplied evidence. Never search for new paths to trigger a crash or vulnerability, synthesize a witness or input for an incident, execute a replay, or run a suggested skill automatically.
