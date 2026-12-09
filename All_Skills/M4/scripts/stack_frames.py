"""Normalize an E2 stack string or the primary stack in an ASan report."""

import argparse
import json
from pathlib import Path
import re
import sys

LOCATION = re.compile(
    r"\s+(?P<file>[^\s]+\.(?:[ch](?:pp|xx|c)?|C|rs|S))"
    r"(?::(?P<line>[0-9]+)(?::(?P<column>[0-9]+))?)?$"
)
ASAN_FRAME = re.compile(r"^\s*#\d+\s+(?:0x[0-9a-f]+\s+)?(?:in\s+)?(.*)$", re.IGNORECASE)
RUNTIME = re.compile(
    r"^(?:__asan|__sanitizer|__interceptor|__libc|_start$|fuzzer::|"
    r"\(.*\+0x|<unknown module>)"
)
RUNTIME_PATH = re.compile(r"(?:^|/)(?:compiler-rt|libasan|sanitizer_common)(?:[/_.-]|$)")


def parse_frames(stack, lib_prefixes):
    lines = stack.splitlines()
    entries = []
    for line in lines:
        match = ASAN_FRAME.match(line)
        if match:
            entries.append(match[1])
        elif entries:
            break
    if not entries and "|" in stack:
        entries = stack.split("|")
    elif not entries and len(lines) == 1 and (LOCATION.search(stack.strip()) or "<runtime>" in stack):
        entries = lines

    frames = []
    prefixes = [prefix.rstrip("/") for prefix in lib_prefixes]
    for entry in entries:
        entry = entry.strip()
        if not entry:
            continue
        file = line = column = None
        explicit_runtime = entry.endswith(" <runtime>")
        if explicit_runtime:
            entry = entry.removesuffix(" <runtime>")
        loc = LOCATION.search(entry)
        if loc:
            file = loc["file"]
            line = int(loc["line"]) if loc["line"] else None
            column = int(loc["column"]) if loc["column"] else None
        function = entry[:loc.start()] if loc else entry
        if explicit_runtime or RUNTIME.search(function) or (file and RUNTIME_PATH.search(file)):
            kind = "runtime"
        elif file and any(file == prefix or file.startswith(prefix + "/") for prefix in prefixes):
            kind = "library"
        else:
            kind = "harness"
        frames.append({"function": function, "file": file, "line": line, "column": column, "kind": kind})
    return frames


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--stack", help="Stack string or ASan report text")
    source.add_argument("--input", type=Path, help="Text file or JSON object with stack_frames")
    parser.add_argument("--lib-prefix", action="append", required=True, help="Library path prefix, repeatable")
    args = parser.parse_args()
    try:
        data = args.stack if args.stack is not None else (
            args.input.read_text(encoding="utf-8") if args.input else sys.stdin.read()
        )
        if data.lstrip().startswith("{"):
            data = json.loads(data)["stack_frames"]
        frames = parse_frames(data, args.lib_prefix)
        innermost = next((frame for frame in frames if frame["kind"] == "library"), None)
        print(json.dumps({"frames": frames, "innermost_library_frame": innermost}))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"error": str(error)}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
