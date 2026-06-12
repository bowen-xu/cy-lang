#!/usr/bin/env python3
"""Cy compiler command-line entry point.

Usage:
    python -m cyc.main run [-O0|-O1|-O2|-O3] [--profile] [--profile-dir DIR] [--profile-snapshots off|summary|full] <file.cy>
    python -m cyc.main build [-O0|-O1|-O2|-O3] [--profile] [--profile-dir DIR] [--profile-snapshots off|summary|full] <file.cy> [-o output]
    python -m cyc.main ir [-O0|-O1|-O2|-O3] [--profile] [--profile-dir DIR] [--profile-snapshots off|summary|full] <file.cy>
"""

from __future__ import annotations

import os
import sys


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def _parse_common_args(args: list[str]):
    from cyc.optimization import parse_optimization_level
    from cyc.profiler import CompilerProfileConfig

    remaining = []
    opt_level = 0
    profile_enabled = os.environ.get("CY_PROFILE") == "1"
    profile_dir = os.environ.get("CY_PROFILE_DIR", ".cy-profile")
    profile_snapshots = os.environ.get("CY_PROFILE_SNAPSHOTS", "summary")
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("-O0", "-O1", "-O2", "-O3"):
            opt_level = parse_optimization_level(arg)
        elif arg.startswith("-O"):
            _usage_error(f"invalid optimization level: {arg}")
        elif arg == "--profile":
            profile_enabled = True
        elif arg == "--profile-dir":
            i += 1
            if i >= len(args):
                _usage_error("--profile-dir expects a directory")
            profile_dir = args[i]
        elif arg.startswith("--profile-dir="):
            profile_dir = arg.split("=", 1)[1]
        elif arg == "--profile-snapshots":
            i += 1
            if i >= len(args):
                _usage_error("--profile-snapshots expects off, summary, or full")
            profile_snapshots = args[i]
        elif arg.startswith("--profile-snapshots="):
            profile_snapshots = arg.split("=", 1)[1]
        else:
            remaining.append(arg)
        i += 1
    if profile_snapshots not in {"off", "summary", "full"}:
        _usage_error("--profile-snapshots expects off, summary, or full")
    profile_config = CompilerProfileConfig(
        enabled=profile_enabled,
        output_dir=profile_dir,
        snapshots=profile_snapshots,
    )
    return remaining, opt_level, profile_config


def _usage_error(message: str) -> None:
    print(message, file=sys.stderr)
    print(__doc__, file=sys.stderr)
    sys.exit(1)


def run_file(filepath: str, *, opt_level: int = 0, profile_config=None) -> None:
    from cyc.compiler import CompileError, compile_file
    from cyc.profiler import create_compiler_profiler
    from cyc.support import execute_linked_ir, link_support_into_module

    profiler = create_compiler_profiler(
        command="run",
        filepath=filepath,
        opt_level=opt_level,
        config=profile_config,
    )
    print(f"Compiling {filepath}...", file=sys.stderr)
    try:
        ir_str = compile_file(filepath, opt_level=opt_level, profiler=profiler)
        linked_ir = link_support_into_module(ir_str, opt_level=opt_level, profiler=profiler)
        result = execute_linked_ir(linked_ir, os.path.basename(filepath), opt_level=opt_level, profiler=profiler)
    except (CompileError, RuntimeError) as e:
        profiler.finish(status="error", error=str(e))
        print(str(e), file=sys.stderr)
        sys.exit(1)
    profiler.finish()

    print(f"exit code: {result}", file=sys.stderr)


def emit_ir(filepath: str, *, opt_level: int = 0, profile_config=None) -> None:
    from cyc.compiler import CompileError, compile_file
    from cyc.profiler import create_compiler_profiler
    from cyc.support import link_support_into_module

    profiler = create_compiler_profiler(
        command="ir",
        filepath=filepath,
        opt_level=opt_level,
        config=profile_config,
    )
    try:
        ir_str = compile_file(filepath, opt_level=opt_level, profiler=profiler)
        if opt_level:
            ir_str = link_support_into_module(ir_str, opt_level=opt_level, profiler=profiler)
        profiler.finish()
        print(ir_str)
    except CompileError as e:
        profiler.finish(status="error", error=str(e))
        print(str(e), file=sys.stderr)
        sys.exit(1)


def build_file(filepath: str, output: str | None = None, *, opt_level: int = 0, profile_config=None) -> None:
    from cyc.compiler import CompileError
    from cyc.profiler import create_compiler_profiler
    from cyc.support import compile_to_exe

    profiler = create_compiler_profiler(
        command="build",
        filepath=filepath,
        opt_level=opt_level,
        config=profile_config,
    )
    try:
        exe = compile_to_exe(filepath, output, opt_level=opt_level, profiler=profiler)
    except (CompileError, RuntimeError) as e:
        profiler.finish(status="error", error=str(e))
        print(str(e), file=sys.stderr)
        sys.exit(1)
    profiler.finish()
    print(f"Built: {exe}")


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    command = sys.argv[1]
    if command == "run" and len(sys.argv) >= 3:
        args, opt_level, profile_config = _parse_common_args(sys.argv[2:])
        if len(args) != 1:
            _usage_error("run expects exactly one input file")
        run_file(args[0], opt_level=opt_level, profile_config=profile_config)
        return
    if command == "ir" and len(sys.argv) >= 3:
        args, opt_level, profile_config = _parse_common_args(sys.argv[2:])
        if len(args) != 1:
            _usage_error("ir expects exactly one input file")
        emit_ir(args[0], opt_level=opt_level, profile_config=profile_config)
        return
    if command == "build" and len(sys.argv) >= 3:
        args, opt_level, profile_config = _parse_common_args(sys.argv[2:])
        output = None
        if "-o" in args:
            idx = args.index("-o")
            if idx + 1 >= len(args):
                _usage_error("build -o expects an output path")
            output = args[idx + 1]
            args = args[:idx] + args[idx + 2:]
        if len(args) != 1:
            _usage_error("build expects exactly one input file")
        build_file(args[0], output, opt_level=opt_level, profile_config=profile_config)
        return

    print(f"Unknown command: {command}")
    print(__doc__)
    sys.exit(1)


if __name__ == "__main__":
    main()
