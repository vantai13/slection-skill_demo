---
name: m5-consumer-program-comparison
description: Run a supplied program that uses the library on the supplied crash input and compare its sanitizer report with the harness crash. Use when the crash input and a consumer program are available.
---

# M5 — Consumer Program Comparison

## 1. Context

A crash seen in a fuzz harness may come from the library or from the harness.
M5 checks whether the same phenomenon appears outside this harness, in a
separate program that uses the library. OBSERVED_SAME supports "not specific to
this harness". NOT_OBSERVED does not prove a harness fault. M5 is a dynamic
skill: it needs the crash input, so on records without input it stops early.

## 2. Inputs and trigger

Read `case.json`. Required: `crash_input` (file), `original_record` or
`original_report` (harness crash), `consumer_program` and `consumer_command`
(with `{input}`). Useful: `harness_source`, `consumer_source`, the library
versions of both builds, `lib_prefixes`, `repeat`.
- No crash input: INSUFFICIENT_INPUT, `missing_requirements` has `crash_input`.
- No consumer program: INSUFFICIENT_INPUT with `consumer_program`.
In both cases write one evidence entry with `comparison: NOT_RUN`,
`assessment: UNKNOWN`, empty `runs`, and suggest M4.

## 3. Steps and evidence

The helper scripts are in this skill's folder, `scripts/` next to this file
(in the workspace: `.dsh/skills/m5-consumer-program-comparison/scripts/`).
1. Read the harness source. Note whether it changes the bytes before calling
   the library (for example, takes a length from the last bytes). Read the
   consumer source: does it read the same bytes from the file? Write this in
   `input_adaptation` ("none" when the bytes are used unchanged). Never build
   or edit an input yourself; if an adapted input is needed and not supplied,
   use INSUFFICIENT_INPUT with `adapted_input_for_consumer`.
2. If only `original_report` text is given, run
   `python3 <scripts>/parse_report.py --report <file> > original_record.json`.
3. Run the consumer program:
   `python3 <scripts>/observe.py --cmd "<consumer_command>" --input <crash_input> --repeat <repeat or 1> --out observed.json`
   Never write or edit `observed.json` yourself; it must come from observe.py.
4. Compare: `python3 <scripts>/compare.py --original <original_record> --observed observed.json --lib-prefix <each prefix>`.
5. Fill one evidence entry: `consumer_program`, `command`, `input_artifact`,
   `input_adaptation`, `library_version_match` (yes, no or unknown from the
   case), `runs` (copy `exit_code`, `signal`, `sanitizer_error`, `top_frames`
   from compare.py), `comparison`, `assessment`, `sources`.
   SAME → OBSERVED_SAME, DIFFERENT_CRASH → OBSERVED_DIFFERENT,
   NO_CRASH → NOT_OBSERVED, TIMEOUT/ERROR or mixed runs → UNKNOWN.
6. `conclusion`: say what the observation supports and its limits. For
   NOT_OBSERVED, name possible reasons (the program may not reach the code,
   uses other options, or the input differs). A version mismatch limits both.
7. Write the result with the helper, not by hand:
   `python3 <scripts>/result_tool.py init` writes `result.json` with the right
   types (arrays stay arrays, `cost` stays null). Replace every `TODO` value with
   one of the listed values; `inputs_used`, `missing_requirements`,
   `limitations` (at least one) and `suggested_next_skills` are arrays of
   strings, `evidence` is an array with one object. Then run
   `python3 <scripts>/result_tool.py check` and fix what it lists until it
   prints OK. `execution_status` is SUCCESS when the comparison ran and
   INSUFFICIENT_INPUT when a required input is missing. Cite only text
   artifacts in `sources`, with one-based line ranges such as
   `{"artifact": "original_report.txt", "locator": "1-4"}`.
8. Your final message is the content of `result.json`, nothing else.

Run only the supplied program on the supplied input. Do not generate, mutate or
search for other inputs, and do not run a fuzzer.

## 4. When information is still missing

No input or no program → M4 (static review of public paths). NOT_OBSERVED →
M3 (caller obligations) or M10 (origin of a caller value). Runs disagree → M1.
