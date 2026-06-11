#!/usr/bin/env python3
"""Cy compiler command-line entry point.

Usage:
    python -m cyc.main run [-O0|-O1|-O2|-O3] <file.cy>
    python -m cyc.main build [-O0|-O1|-O2|-O3] <file.cy> [-o output]
    python -m cyc.main ir [-O0|-O1|-O2|-O3] <file.cy>
"""

from __future__ import annotations

import os
import sys


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def _parse_common_args(args: list[str]) -> tuple[list[str], int]:
    from cyc.optimization import parse_optimization_level

    remaining = []
    opt_level = 0
    for arg in args:
        if arg in ("-O0", "-O1", "-O2", "-O3"):
            opt_level = parse_optimization_level(arg)
        elif arg.startswith("-O"):
            _usage_error(f"invalid optimization level: {arg}")
        else:
            remaining.append(arg)
    return remaining, opt_level


def _usage_error(message: str) -> None:
    print(message, file=sys.stderr)
    print(__doc__, file=sys.stderr)
    sys.exit(1)


def run_file(filepath: str, *, opt_level: int = 0) -> None:
    from cyc.compiler import CompileError, compile_file
    from cyc.support import execute_linked_ir, link_support_into_module

    print(f"Compiling {filepath}...", file=sys.stderr)
    try:
        ir_str = compile_file(filepath, opt_level=opt_level)
        linked_ir = link_support_into_module(ir_str, opt_level=opt_level)
        result = execute_linked_ir(linked_ir, os.path.basename(filepath), opt_level=opt_level)
    except (CompileError, RuntimeError) as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    print(f"exit code: {result}", file=sys.stderr)


def emit_ir(filepath: str, *, opt_level: int = 0) -> None:
    from cyc.compiler import CompileError, compile_file
    from cyc.support import link_support_into_module

    try:
        ir_str = compile_file(filepath, opt_level=opt_level)
        if opt_level:
            ir_str = link_support_into_module(ir_str, opt_level=opt_level)
        print(ir_str)
    except CompileError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def build_file(filepath: str, output: str | None = None, *, opt_level: int = 0) -> None:
    from cyc.compiler import CompileError
    from cyc.support import compile_to_exe

    try:
        exe = compile_to_exe(filepath, output, opt_level=opt_level)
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
        args, opt_level = _parse_common_args(sys.argv[2:])
        if len(args) != 1:
            _usage_error("run expects exactly one input file")
        run_file(args[0], opt_level=opt_level)
        return
    if command == "ir" and len(sys.argv) >= 3:
        args, opt_level = _parse_common_args(sys.argv[2:])
        if len(args) != 1:
            _usage_error("ir expects exactly one input file")
        emit_ir(args[0], opt_level=opt_level)
        return
    if command == "build" and len(sys.argv) >= 3:
        args, opt_level = _parse_common_args(sys.argv[2:])
        output = None
        if "-o" in args:
            idx = args.index("-o")
            if idx + 1 >= len(args):
                _usage_error("build -o expects an output path")
            output = args[idx + 1]
            args = args[:idx] + args[idx + 2:]
        if len(args) != 1:
            _usage_error("build expects exactly one input file")
        build_file(args[0], output, opt_level=opt_level)
        return

    print(f"Unknown command: {command}")
    print(__doc__)
    sys.exit(1)


if __name__ == "__main__":
    main()
