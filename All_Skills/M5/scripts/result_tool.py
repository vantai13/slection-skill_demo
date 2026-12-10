"""Start and check the result JSON of an M4 or M5 case.

Written by Claude (10/12/2026): small models guess field types (objects for
arrays, invented status values), so the skill writes a typed skeleton first and
checks it against the schema before answering.
    python3 <scripts>/result_tool.py init    # write result.json from case.json
    python3 <scripts>/result_tool.py check   # print OK or the fields to fix
Fields the model must decide hold "TODO: <allowed values>".
"""

import argparse
import json
import os
from pathlib import Path
import sys

CHOICES = {
    "execution_status": "SUCCESS|PARTIAL|INSUFFICIENT_INPUT|ERROR",
    "line_consistency": "LINE_CONSISTENT|INCONSISTENT|NOT_CHECKED",
    "requires_contract_violation": "yes|no|unknown",
    "m4_assessment": "REACHABLE|POSSIBLY_REACHABLE|PATH_INFEASIBLE|UNKNOWN",
    "library_version_match": "yes|no|unknown",
    "comparison": "SAME|DIFFERENT_CRASH|NO_CRASH|TIMEOUT|ERROR|NOT_RUN",
    "m5_assessment": "OBSERVED_SAME|OBSERVED_DIFFERENT|NOT_OBSERVED|UNKNOWN",
}
SHAPES = {
    "source (sources, contract_sources)": {"artifact": "demo.c", "locator": "3-5"},
    "M4 path_conditions item": {"condition": "mode == 1 passes the guard", "source": {"artifact": "demo.c", "locator": "3"},
                                "status": "established|unresolved",
                                "controlled_by": "caller_argument|input_data|library_state|build_config"},
    "M4 call_path item": "open_view -> record @ demo.c:4",
    "M5 runs item": {"exit_code": 1, "signal": None, "sanitizer_error": "heap-buffer-overflow", "top_frames": ["toy_load"]},
}


def todo(name):
    return f"TODO: {CHOICES[name]}"


def skeleton(case):
    skill = case.get("skill_id")
    result = {
        "cid": case.get("cid"),
        "skill_id": skill,
        "execution_status": todo("execution_status"),
        "inputs_used": [name for name in case.get("artifacts", []) if isinstance(name, str)],
    }
    if skill == "M4":
        result |= {"target_state": case.get("target_state"), "source_revision": case.get("source_revision"),
                   "line_consistency": todo("line_consistency")}
        entry = {"public_api": "TODO: bare public function name", "call_path": [], "path_conditions": [],
                 "requires_contract_violation": todo("requires_contract_violation"), "contract_sources": [],
                 "assessment": todo("m4_assessment"), "sources": []}
    else:
        entry = {"consumer_program": case.get("consumer_program"), "command": case.get("consumer_command"),
                 "input_artifact": case.get("crash_input"), "input_adaptation": "TODO: none, or how the harness changes the bytes",
                 "library_version_match": todo("library_version_match"), "runs": [],
                 "comparison": todo("comparison"), "assessment": todo("m5_assessment"), "sources": []}
    result |= {"evidence": [entry], "conclusion": "TODO: one or two sentences", "missing_requirements": [],
               "limitations": ["TODO: at least one limitation"], "suggested_next_skills": [],
               "cost": {"input_tokens": None, "output_tokens": None, "execution_seconds": None, "tool_calls": None}}
    return result


def todos(value, path="$"):
    if isinstance(value, str) and value.startswith("TODO"):
        yield f"{path}: still {value!r}"
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from todos(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from todos(item, f"{path}[{index}]")


def schema_errors(result, schema_path):
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        system = "/usr/bin/python3"
        if os.path.exists(system) and os.path.realpath(sys.executable) != os.path.realpath(system):
            os.execv(system, [system, *sys.argv])  # the system Python usually has jsonschema
        return ["jsonschema is not installed; only TODO checks ran"]
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(result), key=lambda e: list(e.absolute_path))
    out = []
    for error in errors[:15]:
        where = "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in error.absolute_path)
        if error.validator == "type":
            names = {"dict": "object", "list": "array", "str": "string", "NoneType": "null", "int": "integer"}
            got = names.get(type(error.instance).__name__, type(error.instance).__name__)
            message = f"must be {error.validator_value}, got {got}"
        elif error.validator == "enum":
            message = f"must be one of {error.validator_value}, got {error.instance!r}"
        else:
            message = error.message[:200]
        out.append(f"{where}: {message}")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["init", "check"])
    parser.add_argument("--case", type=Path, default=Path("case.json"))
    parser.add_argument("--result", type=Path, default=Path("result.json"))
    parser.add_argument("--schema", type=Path, default=Path("result.v0.2.schema.json"))
    parser.add_argument("--force", action="store_true", help="overwrite an existing result.json on init")
    args = parser.parse_args()
    case = json.loads(args.case.read_text(encoding="utf-8"))
    if args.action == "init":
        if args.result.exists() and not args.force:
            sys.exit(f"{args.result} exists; edit it, or pass --force to start again")
        args.result.write_text(json.dumps(skeleton(case), indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {args.result}. Replace every TODO value, keep the types, then run check.")
        print("Item shapes:\n" + json.dumps(SHAPES, indent=2))
        return 0
    try:
        result = json.loads(args.result.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"Cannot read {args.result} as one JSON object: {error}")
        return 1
    problems = list(todos(result))
    if isinstance(result, dict):
        for field in ("cid", "skill_id"):
            if result.get(field) != case.get(field):
                problems.append(f"$.{field}: must be {case.get(field)!r}")
    if args.schema.is_file():
        problems += schema_errors(result, args.schema)
    else:
        problems.append(f"schema file {args.schema} not found; types not checked")
    if problems:
        print("Fix these fields in result.json, then run check again:")
        print("\n".join(problems))
        return 1
    print("OK. Reply with the content of result.json as your final message.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
