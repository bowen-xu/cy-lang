"""Compare reported fibonacci benchmark times for Cy and C++."""

from __future__ import annotations

import argparse
import re
import statistics
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TIME_RE = re.compile(r"执行时间\s+([0-9.]+)\s*秒")


def _run(cmd: list[str]) -> str:
    result = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, check=True)
    return result.stdout


def _reported_time(output: str) -> float:
    match = TIME_RE.search(output)
    if not match:
        raise RuntimeError(f"Could not parse reported time from output:\n{output}")
    return float(match.group(1))


def _samples(cmd: list[str], runs: int) -> list[float]:
    return [_reported_time(_run(cmd)) for _ in range(runs)]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--cy-opt", default="-O3")
    args = parser.parse_args()

    if args.runs <= 0:
        raise SystemExit("--runs must be positive")

    with tempfile.TemporaryDirectory(prefix="cy-fibonacci-") as tmp:
        cpp_exe = Path(tmp) / "fibonacci"
        _run(["clang++", "-O2", "fibonacci.cpp", "-o", str(cpp_exe)])
        cpp = _samples([str(cpp_exe)], args.runs)
        cy = _samples(["./cy", "run", args.cy_opt, "fibonacci.cy"], args.runs)

    cpp_best = min(cpp)
    cy_best = min(cy)
    ratio = cy_best / cpp_best if cpp_best else float("inf")

    print(f"C++ -O2 reported times: {cpp}")
    print(f"Cy {args.cy_opt} reported times: {cy}")
    print(f"C++ best: {cpp_best:.6f}s")
    print(f"Cy best: {cy_best:.6f}s")
    print(f"Cy/C++ best ratio: {ratio:.3f}x")
    print(f"C++ median: {statistics.median(cpp):.6f}s")
    print(f"Cy median: {statistics.median(cy):.6f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
