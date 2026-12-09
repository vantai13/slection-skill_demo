"""Parse sanitizer diagnostics from an already collected report."""

import argparse
import json
from pathlib import Path
import re
import sys

DIAGNOSTIC = re.compile(r"(?:ERROR|WARNING):\s*(?:Address|Memory|Thread)Sanitizer:\s*([^\s:]+)")
ACCESS = re.compile(r"\b(READ|WRITE) of size (\d+)\b")
FRAME = re.compile(r"^\s*#\d+\s+(?:0x[0-9a-f]+\s+)?(?:in\s+)?(.+)$", re.IGNORECASE)
POSITION = re.compile(r"\s+(\S+\.(?:c|h|cc|hpp|cpp|cxx|C|S))(?::(\d+)(?::(\d+))?)?$")


def parse_frames(entries):
    frames = []
    for text in entries:
        text = text.strip()
        if not text:
            continue
        runtime = text.endswith(" <runtime>")
        if runtime:
            text = text.removesuffix(" <runtime>")
        location = POSITION.search(text)
        function = text[:location.start()] if location else text
        file, line, column = location.groups() if location else (None, None, None)
        frames.append({
            "function": function, "file": file, "line": int(line) if line else None,
            "column": int(column) if column else None, "runtime": runtime,
        })
    return frames


def parse_report(report):
    match = DIAGNOSTIC.search(report)
    access = ACCESS.search(report, match.end()) if match else None
    entries = []
    for line in report[match.end():].splitlines() if match else []:
        frame = FRAME.match(line)
        if frame:
            entries.append(frame[1])
        elif entries:
            break
    return {
        "sanitizer_error": match[1] if match else None,
        "access": access[1] if access else None,
        "access_size": int(access[2]) if access else None,
        "frames": parse_frames(entries),
        "leak_reported": "LeakSanitizer:" in report,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, type=Path, help="Existing report collected by the lab")
    parser.add_argument("--exit-code", type=int)
    parser.add_argument("--signal", type=int)
    parser.add_argument("--timed-out", action="store_true")
    args = parser.parse_args()
    try:
        result = parse_report(args.report.read_text(encoding="utf-8", errors="replace"))
    except OSError as error:
        print(json.dumps({"error": str(error)}))
        return 1
    result.update(exit_code=args.exit_code, signal=args.signal, timed_out=args.timed_out)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
