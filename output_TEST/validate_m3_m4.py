"""Check the pilot result schema and score results against the synthetic cases."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator
import yaml


HERE = Path(__file__).resolve().parent


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def check_metadata(schema):
    for skill_id, entry in {"M3": "contract", "M4": "path"}.items():
        path = HERE.parent / "All_Skills" / skill_id / f"{skill_id}.yaml"
        metadata = yaml.safe_load(path.read_text(encoding="utf-8"))
        required = {"goal", "conditions", "procedure", "evidence", "cost", "relations"}
        if metadata["id"] != skill_id or not required <= metadata.keys():
            raise ValueError(f"{skill_id}: incomplete metadata")
        entry_fields = schema["$defs"][entry]["properties"]
        if metadata["evidence"]["assessment_values"] != entry_fields["assessment"]["enum"]:
            raise ValueError(f"{skill_id}: metadata and result assessment values differ")
        if skill_id == "M3" and metadata["evidence"]["relevance_values"] != entry_fields["crash_relevance"]["enum"]:
            raise ValueError("M3: metadata and result relevance values differ")
        if set(metadata["cost"]["metrics"]) != set(schema["properties"]["cost"]["required"]):
            raise ValueError(f"{skill_id}: metadata and result cost metrics differ")


def valid_location(locator, content):
    match = re.fullmatch(r"(\d+)(?:-(\d+))?", locator)
    if match is None:
        return False
    first, last = match.groups()
    return 1 <= int(first) <= int(last or first) <= len(content.splitlines())


def check_case(case, expected, result):
    cid = case["cid"]
    if result["skill_id"] != case["skill_id"] or result["execution_status"] != expected["status"]:
        raise ValueError(f"{cid}: incorrect skill or execution status")
    if result.get("target_state") != case.get("target_state"):
        raise ValueError(f"{cid}: target changed")
    if not set(expected.get("missing", [])) <= set(result["missing_requirements"]):
        raise ValueError(f"{cid}: expected missing evidence was not reported")
    evidence = result["evidence"]
    actual = Counter(item["assessment"] for item in evidence)
    if actual != Counter(expected["assessments"]):
        raise ValueError(f"{cid}: assessment differs from reference: {dict(actual)}")
    if "crash_relevance" in expected and evidence[0]["crash_relevance"] != expected["crash_relevance"]:
        raise ValueError(f"{cid}: crash relevance differs from reference")

    used = set(result["inputs_used"])
    artifacts = case["artifacts"]
    if not used <= artifacts.keys():
        raise ValueError(f"{cid}: input was not provided")
    for entry in evidence:
        for source in entry["sources"]:
            artifact = source["artifact"]
            if artifact not in used or not valid_location(source["locator"], artifacts[artifact]):
                raise ValueError(f"{cid}: invalid evidence reference {source}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", nargs="?", type=Path, default=HERE / "m3_m4_local_review.jsonl")
    args = parser.parse_args()

    schema = load_json(HERE / "result.schema.json")
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    check_metadata(schema)
    print("Schema and skill metadata: PASS")

    cases = load_json(HERE / "m3_m4_cases.json")
    expected = load_json(HERE / "m3_m4_expected.json")
    results = load_jsonl(args.results)
    for row in results:
        validator.validate(row)
    by_cid = {row["cid"]: row for row in results}
    if len(by_cid) != len(results) or by_cid.keys() != expected.keys() or by_cid.keys() != {case["cid"] for case in cases}:
        raise ValueError("Fixture, reference and output CID sets differ, or duplicate results exist")

    totals = Counter()
    for case in cases:
        cid = case["cid"]
        check_case(case, expected[cid], by_cid[cid])
        totals[case["skill_id"]] += 1
        print(f"{cid}: PASS")
    print(f"Fixture checks: {len(cases)}/{len(cases)} PASS (M3={totals['M3']}, M4={totals['M4']})")



if __name__ == "__main__":
    main()
