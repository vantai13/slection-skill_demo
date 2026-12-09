"""Compare an original sanitizer record with collected consumer observations."""

import argparse
import json
from pathlib import Path
import re
import sys

from parse_report import parse_frames

RUNTIME = re.compile(r"^(?:__asan|__sanitizer|__interceptor|__libc|__msan|__tsan|_start$|fuzzer::)")
RUNTIME_PATH = re.compile(r"(?:^|/)(?:compiler-rt|libasan|sanitizer_common)(?:[/_.-]|$)")
ASSESSMENT = {
    "SAME": "OBSERVED_SAME", "DIFFERENT_CRASH": "OBSERVED_DIFFERENT",
    "NO_CRASH": "NOT_OBSERVED", "TIMEOUT": "UNKNOWN", "ERROR": "UNKNOWN",
    "NOT_RUN": "UNKNOWN",
}


def frames_of(record):
    if "frames" in record:
        return record["frames"]
    return parse_frames(record.get("stack_frames", "").split("|"))


def library_function(record, prefixes):
    for frame in frames_of(record):
        file = frame.get("file")
        function = frame["function"]
        if frame.get("runtime") or frame.get("kind") == "runtime" or RUNTIME.search(function):
            continue
        if file and RUNTIME_PATH.search(file):
            continue
        if prefixes:
            if file and any(file == prefix or file.startswith(prefix + "/") for prefix in prefixes):
                return function
        elif frame.get("kind") == "library":
            return function
    return None


def error_type(record):
    return record.get("sanitizer_error") or record.get("crash_type")


def compare_run(original, observed, prefixes):
    if observed.get("timed_out"):
        return "TIMEOUT"
    observed_error = error_type(observed)
    if observed_error is None:
        if observed.get("signal") or observed.get("error"):
            return "ERROR"
        exit_code = observed.get("exit_code")
        if exit_code == 0:
            return "NO_CRASH"
        if observed.get("leak_reported") and exit_code is not None and exit_code > 0:
            return "NO_CRASH"
        return "ERROR"

    original_error = error_type(original)
    if original_error is None:
        return "ERROR"
    if original_error != observed_error:
        return "DIFFERENT_CRASH"
    original_frame = library_function(original, prefixes)
    observed_frame = library_function(observed, prefixes)
    if not original_frame or not observed_frame:
        return "ERROR"
    return "SAME" if original_frame == observed_frame else "DIFFERENT_CRASH"


def compare(original, observed, prefixes):
    prefixes = [prefix.rstrip("/") for prefix in prefixes]
    runs = observed.get("runs", [observed])
    outcomes = [compare_run(original, run, prefixes) for run in runs]
    unique = set(outcomes)
    comparison = outcomes[0] if len(unique) == 1 else "ERROR" if outcomes else "NOT_RUN"
    return {
        "comparison": comparison, "assessment": ASSESSMENT[comparison],
        "per_run_comparisons": outcomes,
        "runs": [{
            "exit_code": run.get("exit_code"), "signal": run.get("signal"),
            "sanitizer_error": error_type(run),
            "top_frames": [frame["function"] for frame in frames_of(run)[:5]],
        } for run in runs],
        "mixed_outcomes": len(unique) > 1,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", required=True, type=Path)
    parser.add_argument("--observed", required=True, type=Path)
    parser.add_argument("--lib-prefix", action="append", default=[])
    args = parser.parse_args()
    try:
        original = json.loads(args.original.read_text(encoding="utf-8"))
        observed = json.loads(args.observed.read_text(encoding="utf-8"))
        if not isinstance(original, dict) or not isinstance(observed, dict):
            raise ValueError("Expected JSON record objects")
        result = compare(original, observed, args.lib_prefix)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(json.dumps({"error": str(error)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
