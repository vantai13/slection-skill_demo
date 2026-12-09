"""List bounded direct-call paths for source navigation in a C snapshot."""

import argparse
from collections import defaultdict, deque
import json
from pathlib import Path
import sys

from c_source import CSource

LIMITATION = (
    "Heuristic direct calls only. Macros, function pointers, and preprocessor "
    "configuration may change the compiled graph. Path presence does not establish feasibility."
)


def find_paths(root, headers, target, max_depth, max_paths):
    public_names = set()
    for header in headers:
        path = header if header.is_absolute() else root / header
        public_names.update(CSource(path.read_text(encoding="utf-8")).declarations())
    definitions = {}
    globals_by_name = defaultdict(list)
    for path in sorted(root.rglob("*.c")):
        if not path.resolve().is_relative_to(root):
            continue
        file = path.relative_to(root).as_posix()
        source = CSource(path.read_text(encoding="utf-8", errors="replace"))
        for func in source.functions():
            key = (file, func.name)
            definitions[key] = (source, func)
            if not func.internal:
                globals_by_name[func.name].append(key)

    public = {key for name in public_names for key in globals_by_name[name]}
    callers = defaultdict(list)
    for caller, (source, func) in definitions.items():
        file, name = caller
        for callee, line, call_text in source.calls(func):
            local = (file, callee)
            targets = [local] if local in definitions else globals_by_name.get(callee, [])
            for callee_key in targets:
                callers[callee_key].append((caller, {
                    "caller": name, "callee": callee, "file": file,
                    "line": line, "call_text": call_text,
                }))

    queue = deque((key, (key,), []) for key in definitions if key[1] == target)
    paths = []
    truncated = False
    while queue:
        current, seen, edges = queue.popleft()
        if current in public:
            if len(paths) == max_paths:
                truncated = True
                break
            paths.append({"public_api": current[1], "edges": edges})
        if len(edges) < max_depth:
            for caller, edge in callers[current]:
                if caller not in seen:
                    queue.append((caller, (*seen, caller), [edge, *edges]))
    return {
        "target": target, "paths": paths, "truncated": truncated,
        "max_depth": max_depth, "max_paths": max_paths, "limitation": LIMITATION,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, required=True)
    parser.add_argument("--public-header", type=Path, action="append", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--max-depth", type=int, default=6)
    parser.add_argument("--max-paths", type=int, default=20)
    args = parser.parse_args()
    try:
        if not args.src.is_dir() or args.max_depth < 0 or args.max_paths < 1:
            raise ValueError("Expected a source directory, nonnegative depth, and positive path limit")
        result = find_paths(args.src.resolve(), args.public_header, args.target,
                            args.max_depth, args.max_paths)
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
