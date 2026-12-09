"""Validate result envelopes, expected assessments and case citations."""

import argparse
from collections import Counter
import json
from pathlib import Path, PurePosixPath
import re
import sys

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

HERE = Path(__file__).resolve().parent
OUTPUT_TEST = HERE.parent


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def safe_relative(name):
    path = PurePosixPath(name)
    if not path.parts or path.is_absolute() or ".." in path.parts or path.as_posix() != name or "\\" in name:
        raise ValueError(f"Invalid relative path: {name!r}")
    return path


def case_path(root, name):
    path = safe_relative(name)
    candidate = root
    for part in path.parts:
        candidate /= part
        if candidate.is_symlink():
            raise ValueError(f"Symlink is outside the case layout: {name!r}")
    return candidate


def case_context(skill, cid, cases_root):
    if skill == "M3" and cases_root is None:
        for case in load_json(OUTPUT_TEST / "m3_m4_cases.json"):
            if case["skill_id"] == skill and case["cid"] == cid:
                return None, case
        raise ValueError(f"Unknown CID: {cid}")
    root = case_path(cases_root or OUTPUT_TEST / skill / "cases", cid)
    if "/" in cid:
        raise ValueError(f"Invalid CID: {cid!r}")
    return root, load_json(case_path(root, "case.json"))


def covers(root, declared_name, file_name):
    if declared_name == file_name:
        return True
    return (case_path(root, declared_name).is_dir()
            and declared_name in str_parents(file_name))


def str_parents(name):
    return {str(parent) for parent in safe_relative(name).parents}


def check_source(source, root, case, used):
    name = source["artifact"]
    if root is None:
        content = case["artifacts"].get(name) if name in used else None
        if content is None:
            raise ValueError(f"Unlisted or unused cited artifact: {name!r}")
    else:
        candidate = case_path(root, name)
        if not any(covers(root, item, name) for item in used) or not candidate.is_file():
            raise ValueError(f"Unlisted, unused or missing cited artifact: {name!r}")
        content = candidate.read_text(encoding="utf-8")
    match = re.fullmatch(r"([1-9][0-9]*)(?:-([1-9][0-9]*))?", source["locator"])
    if not match:
        raise ValueError(f"Invalid line locator: {source['locator']!r}")
    start, end = match.groups()
    if not int(start) <= int(end or start) <= len(content.splitlines()):
        raise ValueError(f"Line locator outside artifact: {source}")


def check_expected(result, expected):
    cid = result["cid"]
    if cid not in expected:
        raise ValueError(f"CID missing from expected results: {cid}")
    target = expected[cid]
    for field, key in (("execution_status", "status"), ("line_consistency", "line_consistency"),
                       ("target_state", "target_state")):
        if key in target and result.get(field) != target[key]:
            raise ValueError(f"Incorrect {field}: {result.get(field)}")
    missing = set(target.get("missing", [])) - set(result["missing_requirements"])
    if missing:
        raise ValueError(f"Missing requirements not reported: {sorted(missing)}")
    evidence = result["evidence"]
    assessments = Counter(entry["assessment"] for entry in evidence)
    if "assessments" in target and assessments != Counter(target["assessments"]):
        raise ValueError(f"Incorrect per-entry assessments: {dict(assessments)}")
    if assessments.keys() & set(target.get("forbidden_assessments", [])):
        raise ValueError("Result includes a forbidden assessment")
    if "crash_relevance" in target and (not evidence or evidence[0]["crash_relevance"] != target["crash_relevance"]):
        raise ValueError("Incorrect crash relevance")
    if "entries" in target:
        fields = tuple(target["entries"][0]) if target["entries"] else ()
        wanted = Counter(tuple(entry[key] for key in fields) for entry in target["entries"])
        actual = Counter(tuple(entry.get(key) for key in fields) for entry in evidence)
        if actual != wanted:
            raise ValueError(f"Incorrect evidence entries: {dict(actual)}")
    if "required_entry" in target:
        constraints = target["required_entry"]
        if not any(all(entry.get(field) in allowed for field, allowed in constraints.items()) for entry in evidence):
            raise ValueError("No evidence entry meets the required assessment and API constraints")


def score(skill, result, schema, expected, cases_root=None):
    schema.validate(result)
    if result["skill_id"] != skill:
        raise ValueError(f"Expected skill {skill}, received {result['skill_id']}")
    if expected is not None:
        check_expected(result, expected)
    root, case = case_context(skill, result["cid"], cases_root)
    if (case.get("cid"), case.get("skill_id")) != (result["cid"], skill):
        raise ValueError("Case manifest identity does not match result")
    if skill == "M4":
        for field in ("target_state", "source_revision"):
            if result[field] != case.get(field):
                raise ValueError(f"Result differs from the case {field}")
    used = set(result["inputs_used"])
    declared = case["artifacts"]
    for name in used:
        if root is None:
            provided = name in declared
        else:
            provided = any(covers(root, item, name) for item in declared) and case_path(root, name).exists()
        if not provided:
            raise ValueError(f"Unlisted or missing input artifact: {name!r}")
    for entry in result["evidence"]:
        refs = entry["sources"] + entry.get("contract_sources", [])
        refs += [condition["source"] for condition in entry.get("path_conditions", [])]
        for source in refs:
            check_source(source, root, case, used)
    return {
        "cid": result["cid"],
        "status": "PASS",
        "execution_status": result["execution_status"],
        "assessments": [entry["assessment"] for entry in result["evidence"]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill", choices=("M3", "M4", "M5"))
    parser.add_argument("results", type=Path, help="JSONL file of result envelopes")
    parser.add_argument("--expected", type=Path)
    args = parser.parse_args()
    path = HERE / "result.v0.2.schema.json"
    schema = Draft202012Validator(load_json(path))
    expected_path = args.expected or (OUTPUT_TEST / "m3_m4_expected.json" if args.skill == "M3"
                                      else OUTPUT_TEST / args.skill / "expected.json")
    try:
        expected = load_json(expected_path)
        stream = args.results.open(encoding="utf-8")
    except (OSError, ValueError) as error:
        print(json.dumps({"cid": None, "status": "FAIL", "failure": str(error)}))
        return 1
    seen = set()
    failures = 0
    with stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            cid = None
            try:
                result = json.loads(line)
                cid = result.get("cid") if isinstance(result, dict) else None
                row = score(args.skill, result, schema, expected)
                if cid in seen:
                    raise ValueError(f"Duplicate result CID: {cid}")
                seen.add(cid)
            except (ValueError, OSError, KeyError, TypeError, ValidationError) as error:
                row = {"cid": cid, "line": number, "status": "FAIL", "failure": str(error).splitlines()[0]}
                failures += 1
            print(json.dumps(row, ensure_ascii=False))
    if not seen and not failures:
        print(json.dumps({"cid": None, "status": "FAIL", "failure": "No result rows"}))
        failures += 1
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
