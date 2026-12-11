"""Verify example index entries against LLJIT or native executable exit codes."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

__all__: list[str] = ["main"]

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
INDEX: Final[Path] = ROOT / "examples" / "README.md"
EXAMPLE_DIRS: Final[tuple[str, ...]] = ("algorithms", "data_structures", "patterns")
ROW_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^\| `((?:algorithms|data_structures|patterns)/[^`]+\.cy)` "
    + r"\| [^|]* \| ([^|]*) \|$"
)
EXPECTED_PATTERN: Final[re.Pattern[str]] = re.compile(r"(?:returns|返回) (-?\d+)")
EXIT_PATTERN: Final[re.Pattern[str]] = re.compile(r"^exit code: (-?\d+)$", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class _Example:
    """Store an indexed example path and its verifiable expected return value."""

    path: Path
    expected: int | None


def _parse_index(index_text: str) -> tuple[_Example, ...]:
    examples: list[_Example] = []
    seen: set[Path] = set()
    for line in index_text.splitlines():
        row = ROW_PATTERN.fullmatch(line)
        if row is None:
            continue
        path = Path(row.group(1))
        if path in seen:
            raise ValueError(f"示例索引重复：{path}")
        seen.add(path)
        status = row.group(2).strip()
        is_passing = status.startswith(("Pass", "通过"))
        expected_match = EXPECTED_PATTERN.search(status)
        if is_passing and expected_match is None:
            raise ValueError(f"通过示例缺少预期返回值：{path}")
        expected = (
            int(expected_match.group(1)) if is_passing and expected_match else None
        )
        examples.append(_Example(path=path, expected=expected))
    return tuple(examples)


def _validate_inventory(examples: tuple[_Example, ...]) -> None:
    listed = {example.path for example in examples}
    discovered = {
        path.relative_to(ROOT / "examples")
        for directory in EXAMPLE_DIRS
        for path in (ROOT / "examples" / directory).glob("*.cy")
    }
    missing = sorted(discovered - listed)
    stale = sorted(listed - discovered)
    if missing or stale:
        raise ValueError(f"示例索引不一致：未列出={missing}，文件不存在={stale}")


def _check_example(example: _Example, timeout: float) -> str | None:
    if example.expected is None:
        return None
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "cyc.main",
                "run",
                str(ROOT / "examples" / example.path),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"{example.path}: 超过 {timeout:g} 秒"
    match = EXIT_PATTERN.search(result.stderr)
    actual = int(match.group(1)) if match else None
    if result.returncode != 0 or actual != example.expected:
        return (
            f"{example.path}: 预期 {example.expected}，实际 {actual}，"
            f"进程退出码 {result.returncode}\n{result.stderr[:1000]}"
        )
    return None


def _check_build(example: _Example, timeout: float) -> str | None:
    if example.expected is None:
        return None
    with tempfile.TemporaryDirectory(prefix="cy-example-build-") as directory:
        executable = Path(directory) / "program"
        try:
            build = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "build",
                    str(ROOT / "examples" / example.path),
                    "-o",
                    str(executable),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            if build.returncode != 0:
                return f"{example.path}: 构建失败 {build.returncode}\n{build.stderr[:1000]}"
            result = subprocess.run(
                [str(executable)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return f"{example.path}: 构建或执行超过 {timeout:g} 秒"
    # OS process exit codes preserve only the low 8 bits of main's return value.
    expected_exit = example.expected % 256
    if result.returncode != expected_exit:
        return (
            f"{example.path}: 预期进程退出码 {expected_exit}，实际 {result.returncode}"
        )
    return None


def main(argv: Sequence[str] | None = None) -> int:
    """Verify examples marked as passing in the index and report the number of examples without verified expected values.

    Args:
        argv: Optional command-line arguments; reads current process arguments when `None`.

    Returns:
        0 if the index is complete and all passing examples return their expected values, otherwise 1.
    """

    parser = argparse.ArgumentParser(description="核对示例索引与实际返回值")
    _ = parser.add_argument(
        "--timeout", type=float, default=None, help="每个阶段的秒数上限"
    )
    _ = parser.add_argument(
        "--build", action="store_true", help="构建并执行原生可执行文件"
    )
    args = parser.parse_args(argv)
    build_mode = cast(bool, args.build)
    requested_timeout = cast(float | None, args.timeout)
    timeout = (
        requested_timeout
        if requested_timeout is not None
        else (60.0 if build_mode else 20.0)
    )
    if timeout <= 0:
        parser.error("--timeout 必须大于 0")

    try:
        examples = _parse_index(INDEX.read_text(encoding="utf-8"))
        _validate_inventory(examples)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1

    checker = _check_build if build_mode else _check_example
    failures = [
        failure for example in examples if (failure := checker(example, timeout))
    ]
    checked = sum(example.expected is not None for example in examples)
    skipped = len(examples) - checked
    for failure in failures:
        print(failure, file=sys.stderr)
    mode = "原生构建" if build_mode else "LLJIT"
    print(
        f"{mode} 示例结果：检查 {checked}，失败 {len(failures)}，未核对预期值 {skipped}"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
