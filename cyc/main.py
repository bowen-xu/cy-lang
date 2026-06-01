#!/usr/bin/env python3
"""Cy compiler command-line entry point.

Usage:
    python -m cyc.main run <file.cy>
    python -m cyc.main build <file.cy> [-o output]
    python -m cyc.main ir <file.cy>
"""

from __future__ import annotations

import os
import sys


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def run_file(filepath: str) -> None:
    from cyc.compiler import CompileError, compile_file
    from cyc.support import jit_execute, link_support_into_module

    print(f"Compiling {filepath}...", file=sys.stderr)
    try:
        ir_str = compile_file(filepath)
        linked_ir = link_support_into_module(ir_str)
        result = jit_execute(linked_ir, os.path.basename(filepath))
    except (CompileError, RuntimeError) as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    print(f"exit code: {result}", file=sys.stderr)


def emit_ir(filepath: str) -> None:
    from cyc.compiler import CompileError, compile_file

    try:
        print(compile_file(filepath))
    except CompileError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def build_file(filepath: str, output: str | None = None) -> None:
    from cyc.compiler import CompileError
    from cyc.support import compile_to_exe

    try:
        exe = compile_to_exe(filepath, output)
    except (CompileError, RuntimeError) as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    print(f"Built: {exe}")


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    command = sys.argv[1]
    if command == "run" and len(sys.argv) >= 3:
        run_file(sys.argv[2])
        return
    if command == "ir" and len(sys.argv) >= 3:
        emit_ir(sys.argv[2])
        return
    if command == "build" and len(sys.argv) >= 3:
        args = sys.argv[2:]
        output = None
        if "-o" in args:
            idx = args.index("-o")
            output = args[idx + 1]
            args = args[:idx] + args[idx + 2:]
        build_file(args[0], output)
        return

    print(f"Unknown command: {command}")
    print(__doc__)
    sys.exit(1)


if __name__ == "__main__":
    main()
