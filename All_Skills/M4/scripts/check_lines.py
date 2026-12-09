"""Check the supplied library stack against a local C source snapshot."""

import argparse
import json
from pathlib import Path
import sys

from c_source import CSource

LIMITATION = "Line consistency supports but does not prove that the snapshot equals the build revision."


def resolve_source(root, name, mappings):
    local = Path(name)
    for prefix, destination in mappings:
        if name == prefix or name.startswith(prefix + "/"):
            local = destination / name[len(prefix):].lstrip("/")
            break
    if not local.is_absolute():
        local = root / local
    resolved = local.resolve()
    return resolved if resolved.is_relative_to(root) and resolved.is_file() else None


def check_frames(root, mappings, frames):
    root = root.resolve()
    checks = []
    source_cache = {}
    for index, frame in enumerate(frames):
        if frame["kind"] != "library":
            continue
        name, line = frame["file"], frame["line"]
        path = resolve_source(root, name, mappings) if name else None
        check = {"function": frame["function"], "file": name, "line": line}
        checks.append(check)
        if path is None or not line:
            check.update(status="NOT_FOUND", detail="No mapped file or line number")
            continue
        check["file"] = path.relative_to(root).as_posix()
        if path not in source_cache:
            src = CSource(path.read_text(encoding="utf-8", errors="replace"))
            source_cache[path] = src, list(src.functions())
        src, functions = source_cache[path]
        if not 1 <= line <= len(src.text.splitlines()):
            check.update(status="NOT_FOUND", detail="Line does not exist")
            continue
        body = next((func for func in functions if func.name == frame["function"]
                     and src.line(func.open_brace) <= line <= src.line(func.close_brace)), None)
        if body is None:
            check.update(status="MISMATCH", detail="Line is outside the named function body")
            continue
        if index and frames[index - 1]["kind"] == "library":
            inner = frames[index - 1]["function"]
            if not any(callee == inner and call_line == line for callee, call_line, _ in src.calls(body)):
                check.update(status="MISMATCH", detail=f"Line has no direct call to {inner}")
                continue
            check["calls_next_inner"] = inner
        check["status"] = "OK"
    consistent = bool(checks) and all(row["status"] == "OK" for row in checks)
    return {"line_consistency": "LINE_CONSISTENT" if consistent else "INCONSISTENT",
            "frames": checks, "limitation": LIMITATION}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", required=True, type=Path)
    parser.add_argument("--map", action="append", default=[], metavar="BUILD_PREFIX=LOCAL_DIR")
    parser.add_argument("--frames", required=True, type=Path)
    args = parser.parse_args()
    try:
        mappings = []
        for item in args.map:
            prefix, sep, dest = item.partition("=")
            if not prefix or not sep or not dest:
                raise ValueError(f"Invalid path mapping: {item}")
            mappings.append((prefix.rstrip("/"), Path(dest).resolve()))
        mappings.sort(key=lambda item: len(item[0]), reverse=True)
        if not args.src.is_dir():
            raise ValueError("Source directory does not exist")
        data = json.loads(args.frames.read_text(encoding="utf-8"))
        result = check_frames(args.src, mappings, data["frames"] if isinstance(data, dict) else data)
        print(json.dumps(result))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"error": str(error)}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
