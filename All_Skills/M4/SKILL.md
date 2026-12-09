---
name: m4-public-api-reachability
description: Review a documented public API contract and source-backed call paths. Use for ordinary program states and for triage of an observed library stack.
---

# M4 — Public API Reachability Analysis

## 1. Context

M4 asks whether a caller following the documented API contract can reach the
state under review. A harness always calls the public API, so the useful
question is whether the crash state needs a contract violation by the caller.
If every public path needs one, the evidence leans to a harness-side cause; if
a contract-respecting path exists, it leans to the library. M4 is a static,
read-only review of the supplied library source. It needs no crash input.

## 2. Inputs

Use the case manifest, library source, public headers or API documentation, and
the target state or recorded stack. A supplied M3 result may clarify the contract.
If library source is absent, use INSUFFICIENT_INPUT with `library_source` and
one UNKNOWN entry. Report the supplied source snapshot ID or null.

## 3. Review and evidence

1. If a recorded stack is available, run `scripts/stack_frames.py` with
   `--input` and `--lib-prefix`. Use its innermost library frame to locate the
   recorded event. Preserve the manifest's `target_state` when supplied.
2. Run `scripts/check_lines.py` with `--src`, `--map` when needed, and
   `--frames`. Set `line_consistency` from its output, or NOT_CHECKED if no
   stack can be checked. A line match does not verify the build revision.
3. Run `scripts/callpaths.py` with `--src`, `--public-header` and `--target`
   (the target function from step 1), for ordinary states and recorded crashes
   alike. Review the path seen in the stack first, then up to four other public
   paths to the same function. The call text shows arguments such as modes;
   a path whose arguments cannot reach the target branch is PATH_INFEASIBLE.
4. Verify public membership and the code at each edge. Record the continuing
   branch after an early return. Attach a citation and mark each condition
   established or unresolved. Use `caller_argument`, `input_data`,
   `library_state` or `build_config` for `controlled_by`.
5. Use version-matched API documentation, header comments or a supplied M3
   result for caller obligations. Input content and caller obligations such as
   sizes, pointers and call order are separate. Set
   `requires_contract_violation` to yes, no or unknown and cite
   `contract_sources` as available.
6. Assess each path as REACHABLE for compatible established conditions,
   POSSIBLY_REACHABLE for a plausible path with unresolved conditions,
   PATH_INFEASIBLE for contradictory conditions or a required contract
   violation, or UNKNOWN for insufficient evidence.
7. Return the JSON envelope with `cid`, `skill_id`, `execution_status`,
   `inputs_used`, `target_state`, `source_revision`, `line_consistency`,
   `evidence`, `conclusion`, `missing_requirements`, `limitations`,
   `suggested_next_skills` and `cost`. Evidence fields are `public_api`,
   `call_path` (each edge `caller -> callee @ file:line`), `path_conditions`
   (objects with `condition`, `source`, `status` and `controlled_by`),
   `requires_contract_violation`, `contract_sources`, `assessment` and
   `sources`. Cite case-relative artifacts and one-based line ranges.
   `public_api` is the bare function name, e.g. `cmsOpenProfileFromMem`.
   Report SUCCESS when every reviewed path has an assessment other than
   UNKNOWN (an unverified build revision goes into `limitations`), PARTIAL
   when a reviewed path stays UNKNOWN, INSUFFICIENT_INPUT when no path can be
   reviewed, ERROR for a tool failure. See the case workspace's `result.v0.2.schema.json`.

## 4. Advisory follow-ups

Suggest M14 for an unclear location or missing source, M3 for an unknown
contract, M10 for a missing value origin, and M5 for existing observations from
a separate application.
