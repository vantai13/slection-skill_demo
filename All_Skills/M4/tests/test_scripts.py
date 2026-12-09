import importlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
CSource = importlib.import_module("c_source").CSource


def run_script(script, *args, expected_code=0):
    process = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *map(str, args)],
                             capture_output=True, text=True, check=False)
    if process.returncode != expected_code:
        raise AssertionError((process.returncode, process.stdout, process.stderr))
    return json.loads(process.stdout)


class StackTest(unittest.TestCase):
    def test_e2_tagging_and_prefix_boundary(self):
        result = run_script("stack_frames.py", "--lib-prefix", "/build/lib/",
                            "--stack", "__asan_read <runtime> | read /build/lib/read.c:12:3 | api /build/library/api.c:4")
        self.assertEqual([f["kind"] for f in result["frames"]], ["runtime", "library", "harness"])
        self.assertEqual(result["innermost_library_frame"]["column"], 3)

    def test_only_primary_asan_frames(self):
        stack = ("ERROR: AddressSanitizer: example\n    #0 0x123 in get /build/lib/read.c:2\n\n"
                 "allocation:\n    #0 0x999 in allocate /build/lib/mem.c:20\n")
        result = run_script("stack_frames.py", "--lib-prefix", "/build/lib", "--stack", stack)
        self.assertEqual([f["function"] for f in result["frames"]], ["get"])


class CallAndLineTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "sample.h").write_text("int CMSEXPORT open_view(int mode);\nint select(void);\n")
        self.source = (
            "int select(void) { return 1; }\n"
            "static int helper(int mode) { return select(); }\n"
            "int CMSEXPORT open_view(int mode) {\n"
            '    /* fake_call(); */ return helper(mode);\n'
            "}\n"
        )
        (self.root / "sample.c").write_text(self.source)
        (self.root / "alternate.c").write_text("static int helper(int x) { return x; }\n")

    def test_function_index_ignores_comments_and_literal_braces(self):
        source = CSource('int unit(void) { /* test(); } */ puts("}"); return 1; }')
        functions = list(source.functions())
        self.assertEqual([func.name for func in functions], ["unit"])
        self.assertEqual([call[0] for call in source.calls(functions[0])], ["puts"])

    def test_call_path_edges_and_direct_public_target(self):
        result = run_script("callpaths.py", "--src", self.root, "--public-header", "sample.h",
                            "--target", "select")
        self.assertEqual([path["public_api"] for path in result["paths"]], ["select", "open_view"])
        self.assertEqual(result["paths"][0]["edges"], [])
        self.assertEqual([edge["line"] for edge in result["paths"][1]["edges"]], [4, 2])
        self.assertEqual(result["paths"][1]["edges"][0]["call_text"], "helper(mode)")

    def test_depth_and_path_limits(self):
        for flag, limit, truncated in (("--max-depth", 1, False), ("--max-paths", 1, True)):
            result = run_script("callpaths.py", "--src", self.root, "--public-header", "sample.h",
                                "--target", "select", flag, limit)
            self.assertEqual(len(result["paths"]), 1)
            self.assertEqual(result["truncated"], truncated)

    def test_lines_match_then_reject_a_mismatch(self):
        frames = self.root / "frames.json"
        stack = [{"function": name, "file": "/snapshot/sample.c", "kind": "library", "line": line}
                 for name, line in [("select", 1), ("helper", 2), ("open_view", 4)]]
        cli = ("check_lines.py", "--src", self.root, "--map", f"/snapshot={self.root}", "--frames", frames)
        frames.write_text(json.dumps({"frames": stack}))
        self.assertEqual(run_script(*cli)["line_consistency"], "LINE_CONSISTENT")
        stack[2]["line"] = 3
        frames.write_text(json.dumps(stack))
        result = run_script(*cli)
        self.assertEqual(result["line_consistency"], "INCONSISTENT")
        self.assertEqual(result["frames"][2]["status"], "MISMATCH")

    def test_lines_report_missing_file(self):
        frames = self.root / "frames.json"
        frames.write_text(json.dumps([{"function": "select", "file": "missing.c", "kind": "library", "line": 1}]))
        result = run_script("check_lines.py", "--src", self.root, "--frames", frames)
        self.assertEqual(result["frames"][0]["status"], "NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
