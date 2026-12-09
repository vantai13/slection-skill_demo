from copy import deepcopy
import json
from pathlib import Path
from subprocess import CompletedProcess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
import yaml

OUTPUT_TEST = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(OUTPUT_TEST))
import run_dsh
from schema.validate import check_expected, load_json, score

SCHEMA = Draft202012Validator(load_json(OUTPUT_TEST / "schema/result.v0.2.schema.json"))
EXPECTED = load_json(OUTPUT_TEST / "M4/expected.json")
BASELINE = load_json(OUTPUT_TEST / "M4/reference/M4-T01.json")


class ValidatorTests(unittest.TestCase):
    def test_m3_evidence_definition_matches_v01(self):
        old = load_json(OUTPUT_TEST / "result.schema.json")
        Draft202012Validator.check_schema(SCHEMA.schema)
        self.assertEqual(SCHEMA.schema["$defs"]["contract"], old["$defs"]["contract"])

    def test_rejects_wrong_status(self):
        result = dict(BASELINE, execution_status="ERROR")
        with self.assertRaisesRegex(ValueError, "Incorrect execution_status"):
            score("M4", result, SCHEMA, EXPECTED)

    def test_rejects_outside_artifact_line(self):
        result = deepcopy(BASELINE)
        result["evidence"][0]["sources"][0]["locator"] = "500"
        with self.assertRaisesRegex(ValueError, "Line locator outside"):
            score("M4", result, SCHEMA, EXPECTED)

    def test_rejects_unlisted_artifact(self):
        result = deepcopy(BASELINE)
        result["evidence"][0]["sources"][0]["artifact"] = "missing.md"
        with self.assertRaisesRegex(ValueError, "Unlisted, unused or missing"):
            score("M4", result, SCHEMA, EXPECTED)

    def test_rejects_missing_requirement(self):
        result = load_json(OUTPUT_TEST / "M4/reference/M4-T04.json")
        result["missing_requirements"] = ["some_unrelated_requirement"]
        with self.assertRaisesRegex(ValueError, "library_source"):
            score("M4", result, SCHEMA, EXPECTED)

    def test_expected_e2_grade_rejects_reachable_entry(self):
        result = dict(BASELINE, cid="E2-001", line_consistency="LINE_CONSISTENT",
                      evidence=[{"public_api": "cmsOpenProfileFromMem", "assessment": "PATH_INFEASIBLE",
                                "requires_contract_violation": "yes"}])
        check_expected(result, EXPECTED)
        result["evidence"].append({"assessment": "REACHABLE"})
        with self.assertRaisesRegex(ValueError, "forbidden assessment"):
            check_expected(result, EXPECTED)


class RunnerTests(unittest.TestCase):
    def test_workspace_contains_only_manifest_artifacts_and_scoped_skill(self):
        case_dir = OUTPUT_TEST / "M4/cases/M4-T01"
        case = load_json(case_dir / "case.json")
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            patch_path = run_dsh.prepare_workspace(workspace, case_dir, case, "M4", [
                {"id": "skill-filesystem", "config": {"customSkillDirs": ["elsewhere"]}},
            ])
            self.assertTrue((workspace / ".git").is_dir())
            self.assertEqual((workspace / "demo.c").read_bytes(), (case_dir / "demo.c").read_bytes())
            patches = yaml.safe_load(patch_path.read_text())
            self.assertEqual(len(patches), 1)
            self.assertEqual(patches[0]["config"]["customSkillDirs"], [str(workspace / ".dsh/skills")])
            self.assertFalse((workspace / "expected.json").exists())
            self.assertFalse((workspace / "reference").exists())

    def test_rejects_reserved_nested_file_and_symlink(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "example").mkdir()
            expected = root / "example/expected.json"
            expected.write_text("{}")
            with self.assertRaisesRegex(ValueError, "Unsafe workspace artifact"):
                run_dsh.artifact_files(root, ["example"])
            expected.unlink()
            (root / "example/source.c").symlink_to("/outside-the-case/source.c")
            with self.assertRaisesRegex(ValueError, "Unsafe workspace artifact"):
                run_dsh.artifact_files(root, ["example"])

    def test_collects_mock_events_and_passes_reference_to_validator(self):
        events = [
            {"type": "tool_call", "tool": "skill"},
            {"type": "status", "phase": "step_end",
             "usage": {"inputTokens": 12, "outputTokens": 6, "totalTokens": 18}},
            {"type": "final", "text": "```json\n" + json.dumps(BASELINE) + "\n```"},
        ]

        def write_events(command, **kwargs):
            for event in events:
                kwargs["stdout"].write(json.dumps(event) + "\n")
            kwargs["stderr"].write("mock diagnostic\n")
            self.assertIn("workspace-write", command)
            return CompletedProcess(command, 0)

        case_dir = OUTPUT_TEST / "M4/cases/M4-T01"
        case = load_json(case_dir / "case.json")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("run_dsh.subprocess.run", side_effect=write_events) as fake:
                row = run_dsh.run_case(root, case, case_dir, root / "patch.yml", root,
                                       SCHEMA, EXPECTED, run_dsh.prompt_for("M4"))
            self.assertEqual(fake.call_count, 1)
            self.assertEqual(row["status"], "PASS")
            self.assertEqual((row["total_tokens"], row["tool_calls"]), (18, 1))
            self.assertEqual(load_json(root / "M4-T01.result.json"), BASELINE)
            self.assertEqual((root / "M4-T01.stderr.log").read_text(), "mock diagnostic\n")


if __name__ == "__main__":
    unittest.main()
