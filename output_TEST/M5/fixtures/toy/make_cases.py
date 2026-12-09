"""Build the toy fixture and write the M5 cases T01-T03 with their real sanitizer records.

Written by Claude (09/12/2026). Run from any directory:
    /usr/bin/python3 output_TEST/M5/fixtures/toy/make_cases.py
Needs gcc with AddressSanitizer. Each expected outcome is checked on a real run;
the script stops if a toy outcome differs from the expected answer.
"""

import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
CASES = REPO / "output_TEST/M5/cases"
BUILD = HERE / "build"
sys.path.insert(0, str(REPO / "All_Skills/M5/scripts"))

from compare import compare  # noqa: E402
from observe import observe  # noqa: E402

CFLAGS = ["-fsanitize=address", "-g", "-O0", "-fno-omit-frame-pointer",
          f"-fdebug-prefix-map={HERE}=/src/toy", f"-I{HERE / 'lib'}"]
LIB_PREFIX = "/src/toy/lib"

INPUTS = {
    # Valid header, 2 records of 4 bytes, then 4 trailing bytes that read as 65536.
    "A": b"TOY1" + (2).to_bytes(2, "little") + b"\0\0" + bytes(range(8)) + (65536).to_bytes(4, "little"),
    # Header claims 100 records, only 8 record bytes follow.
    "B": b"TOY1" + (100).to_bytes(2, "little") + b"\0\0" + bytes(range(8)),
    # Same claim of 100 records, and the last byte is 0xFF.
    "C": b"TOY1" + (100).to_bytes(2, "little") + b"\0\0" + bytes(range(7)) + b"\xff",
}

CASE_PLAN = {
    "M5-T01": {"input": "A", "harness": "harness_tail", "expected": "NOT_OBSERVED", "comparison": "NO_CRASH"},
    "M5-T02": {"input": "B", "harness": "harness_load", "expected": "OBSERVED_SAME", "comparison": "SAME"},
    "M5-T03": {"input": "C", "harness": "harness_sum", "expected": "OBSERVED_DIFFERENT", "comparison": "DIFFERENT_CRASH"},
}


def build():
    BUILD.mkdir(exist_ok=True)
    lib = HERE / "lib/toylib.c"
    for name in ("harness_tail", "harness_load", "harness_sum"):
        subprocess.run(["gcc", *CFLAGS, str(lib), str(HERE / "harness/driver.c"),
                        str(HERE / f"harness/{name}.c"), "-o", str(BUILD / name)], check=True)
    subprocess.run(["gcc", *CFLAGS, str(lib), str(HERE / "app/toyview.c"), "-o", str(BUILD / "toyview")], check=True)


def main():
    if not shutil.which("gcc"):
        sys.exit("gcc is required")
    build()
    summary = []
    for cid, plan in CASE_PLAN.items():
        case_dir = CASES / cid
        case_dir.mkdir(parents=True, exist_ok=True)
        data = INPUTS[plan["input"]]
        (case_dir / "input.bin").write_bytes(data)
        original = observe(f"{BUILD / plan['harness']} {{input}}", case_dir / "input.bin")["runs"][0]
        if not original["sanitizer_error"]:
            sys.exit(f"{cid}: the harness run produced no sanitizer report")
        (case_dir / "original_report.txt").write_text(original["report_head"] + "\n", encoding="utf-8")
        record = {key: original[key] for key in ("sanitizer_error", "access", "access_size", "frames")}
        record["source"] = f"{plan['harness']} run on input.bin (gcc ASan, paths mapped to /src/toy)"
        (case_dir / "original_record.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        shutil.copyfile(HERE / f"harness/{plan['harness']}.c", case_dir / "harness.c")
        shutil.copyfile(HERE / "app/toyview.c", case_dir / "toyview.c")
        shutil.copyfile(HERE / "lib/toylib.h", case_dir / "toylib.h")
        shutil.copy2(BUILD / "toyview", case_dir / "toyview")
        # Verify the expected outcome on a real consumer run before writing the case.
        observed = observe(f"{case_dir / 'toyview'} {{input}}", case_dir / "input.bin", repeat=3)
        result = compare(record, observed, [LIB_PREFIX])
        if result["comparison"] != plan["comparison"] or result["assessment"] != plan["expected"]:
            sys.exit(f"{cid}: expected {plan['expected']}, observed {result}")
        case = {
            "cid": cid,
            "skill_id": "M5",
            "artifacts": ["original_report.txt", "original_record.json", "input.bin", "harness.c",
                          "toyview", "toyview.c", "toylib.h"],
            "original_report": "original_report.txt",
            "original_record": "original_record.json",
            "crash_input": "input.bin",
            "harness_source": "harness.c",
            "consumer_program": "toyview",
            "consumer_command": "./toyview {input}",
            "consumer_source": "toyview.c",
            "library_version": "toylib fixture 1.0 (harness build)",
            "consumer_library_version": "toylib fixture 1.0 (same source, same build flags)",
            "lib_prefixes": [LIB_PREFIX],
            "repeat": 3,
            "consumer_observation": None,
        }
        (case_dir / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
        summary.append({"cid": cid, "original": record["sanitizer_error"],
                        "original_frame": next(f["function"] for f in record["frames"]
                                               if (f.get("file") or "").startswith(LIB_PREFIX)),
                        "comparison": result["comparison"], "assessment": result["assessment"],
                        "runs": result["per_run_comparisons"]})
    for row in summary:
        print(json.dumps(row))


if __name__ == "__main__":
    main()
