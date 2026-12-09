import importlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
compare = importlib.import_module("compare").compare
parse_report = importlib.import_module("parse_report").parse_report

REPORT = """Synthetic report fixture
ERROR: AddressSanitizer: heap-buffer-overflow on address 0x123
READ of size 4 at address 0x123 thread T0
    #0 0x123 in __asan_memcpy /demo/library/libasan.cpp:5
    #1 0x456 in example_read /demo/library/record.c:12:3

allocated by thread T0 here:
    #0 0x789 in allocate /demo/library/memory.c:50
"""
ORIGINAL = {
    "crash_type": "heap-buffer-overflow",
    "stack_frames": "__asan_memcpy <runtime> | example_read /demo/library/record.c:12:3",
}
PREFIX = ["/demo/library/"]


def run_cli(script, *args):
    result = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *map(str, args)],
                            capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


class ReportsTest(unittest.TestCase):
    def test_primary_report_and_access_size(self):
        result = parse_report(REPORT)
        self.assertEqual((result["sanitizer_error"], result["access"], result["access_size"]),
                         ("heap-buffer-overflow", "READ", 4))
        self.assertEqual([f["function"] for f in result["frames"]], ["__asan_memcpy", "example_read"])
        self.assertEqual(result["frames"][1]["line"], 12)

    def test_cli_normalization_and_same(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            report, orig, observed = [root / name for name in ("report.txt", "orig.json", "observed.json")]
            report.write_text(REPORT)
            orig.write_text(json.dumps(ORIGINAL))
            observation = run_cli("parse_report.py", "--report", report, "--exit-code", 1)
            observed.write_text(json.dumps(observation))
            result = run_cli("compare.py", "--original", orig, "--observed", observed, "--lib-prefix", PREFIX[0])
        self.assertEqual(result["comparison"], "SAME")
        self.assertEqual(result["assessment"], "OBSERVED_SAME")

    def test_different_type_or_function(self):
        for report in (REPORT.replace("heap-buffer-overflow", "stack-buffer-overflow"),
                       REPORT.replace("example_read", "different_read")):
            outcome = compare(ORIGINAL, parse_report(report), PREFIX)
            self.assertEqual(outcome["assessment"], "OBSERVED_DIFFERENT")

    def test_process_outcomes_and_leak_only_report(self):
        leak = parse_report("ERROR: LeakSanitizer: detected memory leaks")
        rows = [({"exit_code": 0}, "NO_CRASH"), (dict(leak, exit_code=1), "NO_CRASH"),
                ({"exit_code": 1}, "ERROR"), ({"timed_out": True}, "TIMEOUT"),
                ({"signal": 11}, "ERROR"), ({"runs": []}, "NOT_RUN")]
        for run, expected in rows:
            with self.subTest(expected=expected, run=run):
                self.assertEqual(compare(ORIGINAL, run, PREFIX)["comparison"], expected)

    def test_same_error_with_unresolved_library_frame_is_unknown(self):
        observed = parse_report(REPORT.replace("/demo/library/record.c", "/demo/libraryish/record.c"))
        self.assertEqual(compare(ORIGINAL, observed, PREFIX)["assessment"], "UNKNOWN")

    def test_mixed_runs_keep_their_outcomes(self):
        result = compare(ORIGINAL, {"runs": [parse_report(REPORT), {"exit_code": 0}]}, PREFIX)
        self.assertTrue(result["mixed_outcomes"])
        self.assertEqual(result["per_run_comparisons"], ["SAME", "NO_CRASH"])
        self.assertEqual(result["assessment"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
