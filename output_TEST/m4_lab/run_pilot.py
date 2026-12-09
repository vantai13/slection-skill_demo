"""Run M4 on the synthetic fixtures through an already configured DSH provider."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from jsonschema import Draft202012Validator
import yaml

LAB = Path(__file__).resolve().parent
OUTPUT_TEST = LAB.parent
sys.path.insert(0, str(OUTPUT_TEST))
from validate_m3_m4 import check_case, load_json, load_jsonl  # noqa: E402


PROMPT = """First call the skill tool with exactly {"name":"m4-public-api-reachability"}. Then use the read tool to open case.json and read the listed source files from the workspace. These are synthetic artifacts. M4 is the output ID. Copy the case's cid and target_state exactly. Set source_revision to library_version (or null). Cite one-based line numbers from the read tool's output for each source file, including for each call edge. Use the branch that actually continues through an early return (the guard must be false to continue). Include the public entry and the target function in each concrete call_path.
Return only one JSON object with all these fields:
cid, skill_id ("M4"), execution_status (SUCCESS, PARTIAL, INSUFFICIENT_INPUT, ERROR), inputs_used (array of artifact names), target_state, source_revision, evidence (array of objects with public_api, call_path, path_conditions, assessment, sources), conclusion, missing_requirements (array of snake_case identifiers), limitations (array), suggested_next_skills (array), cost.
Each sources item is {"artifact":"file name","locator":"2-4"}. Both call_path and path_conditions are arrays of strings. Each assessment is REACHABLE, POSSIBLY_REACHABLE, PATH_INFEASIBLE or UNKNOWN. There can be several evidence entries if several public paths are in scope. For a blocked case, report UNKNOWN and list the missing condition. Include at least one sentence in limitations giving the scope of the result. Set suggested_next_skills to [] for this evaluation. Set cost to {"input_tokens":null,"output_tokens":null,"execution_seconds":null,"tool_calls":null}."""


def prepare_workspace(workspace, case):
    source = OUTPUT_TEST.parent / "All_Skills" / "M4"
    bundle = workspace / ".dsh" / "skills" / "m4-public-api-reachability"
    bundle.mkdir(parents=True)
    instructions = (source / "SKILL.md").read_text(encoding="utf-8")
    (bundle / "SKILL.md").write_text(
        instructions.replace("../../output_TEST/", "../../../output_TEST/"), encoding="utf-8"
    )
    shutil.copyfile(source / "M4.yaml", bundle / "M4.yaml")
    (workspace / "output_TEST").mkdir()
    shutil.copyfile(OUTPUT_TEST / "result.schema.json", workspace / "output_TEST/result.schema.json")
    manifest = dict(case, artifacts=list(case["artifacts"]))
    (workspace / "case.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    for name, source_text in case["artifacts"].items():
        if Path(name).name != name:
            raise ValueError("Unexpected fixture file name")
        (workspace / name).write_text(source_text + "\n", encoding="utf-8")


def parse_result(text):
    text = text.strip()
    fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    return json.loads(fence.group(1) if fence else text)


def run_case(case, expected, patch, out, validator):
    cid = case["cid"]
    log = out / f"{cid}.events.jsonl"
    started = time.monotonic()
    assessment = {"cid": cid, "status": "ERROR"}
    with TemporaryDirectory(prefix=f"dsh-{cid}-") as directory, log.open("w", encoding="utf-8") as stdout, (out / f"{cid}.stderr.log").open("w", encoding="utf-8") as stderr:
        workspace = Path(directory)
        prepare_workspace(workspace, case)
        subprocess.run(["git", "init", "-q"], cwd=workspace, check=True)
        settings = yaml.safe_load(patch.read_text(encoding="utf-8"))
        settings.append({"id": "skill-filesystem", "config": {
            "includeDefaultRoots": False, "customSkillDirs": [str(workspace / ".dsh/skills")], "watch": False,
        }})
        scoped_patch = workspace / "pilot.patch.yml"
        scoped_patch.write_text(yaml.safe_dump(settings), encoding="utf-8")
        try:
            run = subprocess.run(
                ["dsh", "headless", "--patch", str(scoped_patch), "--json", "--permission-mode", "read-only",
                 "--approval-policy", "never", "-"], input=PROMPT, text=True, cwd=workspace,
                stdout=stdout, stderr=stderr, timeout=210,
            )
            assessment["exit_code"] = run.returncode
        except subprocess.TimeoutExpired:
            assessment["failure"] = "DSH timed out after 210 seconds"

    assessment["execution_seconds"] = round(time.monotonic() - started, 3)
    try:
        events = load_jsonl(log)
        steps = [event for event in events if event.get("phase") == "step_end"]
        for field, token_name in [("input_tokens", "inputTokens"), ("output_tokens", "outputTokens"), ("total_tokens", "totalTokens")]:
            counts = [event.get("usage", {}).get(token_name) for event in steps]
            assessment[field] = sum(counts) if counts and all(isinstance(n, int) for n in counts) else None
        tools = [event for event in events if event.get("type") == "tool_call"]
        assessment["tool_calls"] = len(tools)
        reading = [event for event in tools if event.get("tool") == "read"]
        returned = {event.get("callId") for event in events if event.get("type") == "tool_result" and event.get("status") == "completed"}
        read_names = {Path(event.get("input", {}).get("file_path", "")).name for event in reading if event.get("callId") in returned}
        assessment["read_case"] = "case.json" in read_names
        assessment["artifacts_read"] = sorted(read_names & case["artifacts"].keys())
        assessment["skill_loaded"] = any(
            event.get("tool") == "skill" and event.get("input") == {"name": "m4-public-api-reachability"}
            and event.get("callId") in returned for event in tools
        )
        if assessment.get("exit_code") != 0:
            raise ValueError(assessment.get("failure", f"DSH exited {assessment.get('exit_code')}"))
        final = next(event for event in reversed(events) if event.get("type") == "final")
        result = parse_result(final["text"])
        (out / f"{cid}.result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        assessment["status"] = "FAIL"
        validator.validate(result)
        assessment["assessments"] = [entry["assessment"] for entry in result["evidence"]]
        assessment["execution_status"] = result["execution_status"]
        check_case(case, expected, result)
        if result["cid"] != cid or "source_revision" not in result or result["source_revision"] != case.get("library_version"):
            raise ValueError("CID or source revision differs from the fixture")
        if not assessment["read_case"]:
            raise ValueError("No successful tool read of the case was recorded")
        if not set(result["inputs_used"]) <= read_names:
            raise ValueError("An artifact was cited without a recorded file read")
        if not assessment["skill_loaded"]:
            raise ValueError("No successful native M4 skill load was recorded")
        if cid == "M4-T07" and any(entry["public_api"] == "private_select" for entry in result["evidence"]):
            raise ValueError("Static internal function was classified as public")
        assessment["status"] = "PASS"
    except (ValueError, StopIteration) as error:
        assessment["failure"] = str(error)
    except Exception as error:
        assessment["status"] = "FAIL" if assessment.get("exit_code") == 0 else "ERROR"
        assessment["failure"] = str(error).splitlines()[0]
    return assessment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--patch", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cid", action="append", help="Limit the run to named synthetic cases")
    args = parser.parse_args()
    cases = [c for c in load_json(OUTPUT_TEST / "m3_m4_cases.json") if c["skill_id"] == "M4"]
    cases.extend(load_json(LAB / "extra_cases.json"))
    expected = load_json(OUTPUT_TEST / "m3_m4_expected.json") | load_json(LAB / "extra_expected.json")
    if args.cid:
        requested = set(args.cid)
        cases = [case for case in cases if case["cid"] in requested]
        if {case["cid"] for case in cases} != requested:
            parser.error("Unknown synthetic M4 CID")
    validator = Draft202012Validator(load_json(OUTPUT_TEST / "result.schema.json"))
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "prompt.txt").write_text(PROMPT + "\n", encoding="utf-8")
    with (args.out / "scores.jsonl").open("w", encoding="utf-8") as scores:
        counts = Counter()
        for case in cases:
            row = run_case(case, expected[case["cid"]], args.patch.resolve(), args.out, validator)
            counts[row["status"]] += 1
            line = json.dumps(row, ensure_ascii=False)
            print(line, flush=True)
            scores.write(line + "\n")
            scores.flush()
    print(dict(counts), flush=True)
    return int(counts["PASS"] != len(cases))


if __name__ == "__main__":
    sys.exit(main())
