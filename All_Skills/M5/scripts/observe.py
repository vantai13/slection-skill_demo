"""Run a supplied consumer program on a supplied input file and parse its sanitizer report.

Written by Claude (09/12/2026) after Codex declined this part of the brief.
The program runs without a shell, inside a fresh temporary directory, on a copy
of the input, with a timeout. The script never creates or changes input bytes.
"""

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

from parse_report import parse_report

DEFAULT_ASAN = "detect_leaks=0:abort_on_error=0:symbolize=1"
HEAD_LINES = 25
MAX_FRAMES = 12


def resolve_program(program):
    if "/" in program:
        path = Path(program).resolve()
        if not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError(f"Program is not an executable file: {program}")
        return str(path)
    found = shutil.which(program)
    if not found:
        raise ValueError(f"Program not found on PATH: {program}")
    return found


def report_head(text, lines=HEAD_LINES):
    """Keep the report from the sanitizer ERROR line on: error, access and stack come first."""
    rows = text.splitlines()
    start = next((i for i, row in enumerate(rows) if "Sanitizer:" in row and "ERROR" in row), 0)
    return "\n".join(rows[start:start + lines])


def observe(command, input_path, timeout=30.0, repeat=1, asan_options=DEFAULT_ASAN):
    template = shlex.split(command)
    if not template or "{input}" not in command:
        raise ValueError("The command must name a program and contain {input}")
    input_path = Path(input_path)
    if not input_path.is_file():
        raise ValueError(f"Input file not found: {input_path}")
    program = resolve_program(template[0])
    env = dict(os.environ, ASAN_OPTIONS=asan_options, UBSAN_OPTIONS="print_stacktrace=1")
    runs = []
    with tempfile.TemporaryDirectory(prefix="m5-observe-") as directory:
        copy = Path(directory) / input_path.name
        shutil.copyfile(input_path, copy)
        argv = [program] + [part.replace("{input}", str(copy)) for part in template[1:]]
        for _ in range(repeat):
            try:
                done = subprocess.run(argv, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                                      capture_output=True, timeout=timeout)
                code, timed_out = done.returncode, False
                stdout, stderr = done.stdout, done.stderr
            except subprocess.TimeoutExpired as expired:
                code, timed_out = None, True
                stdout, stderr = expired.stdout or b"", expired.stderr or b""
            stderr_text = stderr.decode("utf-8", errors="replace")
            parsed = parse_report(stderr_text)
            parsed["frames"] = parsed["frames"][:MAX_FRAMES]
            runs.append({
                "exit_code": code if code is not None and code >= 0 else None,
                "signal": -code if code is not None and code < 0 else None,
                "timed_out": timed_out,
                **parsed,
                "stdout_head": "\n".join(stdout.decode("utf-8", errors="replace").splitlines()[:5]),
                "report_head": report_head(stderr_text),
            })
    return {"command": command, "input": str(input_path), "asan_options": asan_options,
            "timeout_seconds": timeout, "repeat": repeat, "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cmd", required=True, help="Command with an {input} placeholder, e.g. './toyview {input}'")
    parser.add_argument("--input", required=True, type=Path, help="Supplied crash input file")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--repeat", type=int, default=1, choices=range(1, 6))
    parser.add_argument("--asan-options", default=DEFAULT_ASAN)
    parser.add_argument("--out", type=Path, help="Also save the JSON here (Claude, 10/12)")
    args = parser.parse_args()
    try:
        result = observe(args.cmd, args.input, args.timeout, args.repeat, args.asan_options)
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}))
        return 1
    print(json.dumps(result))
    if args.out:
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
