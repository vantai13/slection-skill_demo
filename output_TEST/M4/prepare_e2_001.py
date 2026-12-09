"""Create the M4 case E2-001 (lab record + Little CMS 5fc56f3e source + API excerpt).

Written by Claude (09/12/2026) after Codex declined this case.
    /usr/bin/python3 output_TEST/M4/prepare_e2_001.py [--e2 <crashes-e2-31.jsonl>] [--lcms <clone>]
Without --lcms (or if the path is missing) the script clones mm2/Little-CMS and
checks out the pinned commit. The copied source under cases/E2-001/lcms/ is not
tracked by git; rerun this script after cloning the repo.
"""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
CASE = HERE / "cases/E2-001"
COMMIT = "5fc56f3e989041e2e6d31cc6110839aa888ada5b"
DEFAULT_E2 = Path.home() / "inseclab/fuzz-crash-skill-selection/crashes-e2-31.jsonl"
DEFAULT_LCMS = Path.home() / "inseclab/libraries/lcms-m4-reference"
TARGET_STATE = ("Observed library frame cmsOpenIOhandlerFromMem (src/cmsio0.c:291): "
                "heap-buffer-overflow while memmove copies size bytes from Buffer")


def load_record(path, cid="E2-001"):
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record["cid"] == cid:
            return record
    raise SystemExit(f"{cid} not found in {path}")


def copy_source(clone, destination):
    head = subprocess.run(["git", "-C", str(clone), "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=True).stdout.strip()
    if head != COMMIT:
        raise SystemExit(f"{clone} is at {head}, expected {COMMIT}")
    if destination.exists():
        shutil.rmtree(destination)
    for part in ("include", "src"):
        shutil.copytree(clone / part, destination / part)
    shutil.copyfile(clone / "LICENSE", destination / "LICENSE")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--e2", type=Path, default=DEFAULT_E2)
    parser.add_argument("--lcms", type=Path, default=DEFAULT_LCMS)
    args = parser.parse_args()
    record = load_record(args.e2)
    CASE.mkdir(parents=True, exist_ok=True)
    report = {key: record[key] for key in ("cid", "library", "target", "crash_type", "sanitizer", "stack_frames")}
    (CASE / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (CASE / "harness.c").write_text(record["harness_source"], encoding="utf-8")
    shutil.copyfile(HERE / "lcms_api_excerpt.txt", CASE / "lcms_api_excerpt.txt")
    if args.lcms.is_dir():
        copy_source(args.lcms, CASE / "lcms")
    else:
        with tempfile.TemporaryDirectory() as directory:
            clone = Path(directory) / "lcms"
            subprocess.run(["git", "clone", "-q", "https://github.com/mm2/Little-CMS.git", str(clone)], check=True)
            subprocess.run(["git", "-C", str(clone), "checkout", "-q", COMMIT], check=True)
            copy_source(clone, CASE / "lcms")
    case = {
        "cid": "E2-001",
        "skill_id": "M4",
        "artifacts": ["report.json", "harness.c", "lcms_api_excerpt.txt", "lcms/include", "lcms/src"],
        "target_state": TARGET_STATE,
        "source_revision": COMMIT,
        "source_revision_note": "Little CMS snapshot supplied for review; the build revision of the E2 binary is not recorded.",
        "library_source": "lcms/src",
        "public_headers": ["lcms/include/lcms2.h"],
        "api_documentation": "lcms_api_excerpt.txt",
        "harness_source": "harness.c",
        "lib_prefixes": ["/src/lcms"],
        "source_map": {"/src/lcms": "lcms"},
    }
    (CASE / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"case": str(CASE), "files": sorted(p.name for p in CASE.iterdir())}))


if __name__ == "__main__":
    main()
