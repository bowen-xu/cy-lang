"""以独立原生程序验证 owned result 的析构所有权事务。"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def owned_result_binaries(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """编译当前运行时源码供故障注入使用。

    Args:
        tmp_path_factory: pytest 管理的临时目录工厂。

    Returns:
        优化级别对应的原生程序路径。
    """
    compiler = shutil.which("clang++") or shutil.which("c++")
    if compiler is None:
        pytest.skip("owned result 原生测试需要 C++ 编译器")
    root = Path(__file__).resolve().parents[2]
    build_directory = tmp_path_factory.mktemp("owned-result-runtime")
    binaries: dict[str, Path] = {}
    for optimization in ("-O0", "-O2"):
        binary = build_directory / f"owned-result{optimization}"
        result = subprocess.run(
            [
                compiler,
                "-std=c++23",
                "-Wall",
                "-Wextra",
                "-Werror",
                optimization,
                "-I",
                str(root / "support"),
                str(root / "tests/fixtures/owned_result_transactions.cpp"),
                str(root / "support/memory.cpp"),
                str(root / "support/eh.cpp"),
                "-o",
                str(binary),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        binaries[optimization] = binary
    return binaries


@pytest.mark.parametrize("optimization", ("-O0", "-O2"))
def test_owned_result_throw_preserves_borrowed_message_until_cleanup(
    owned_result_binaries: dict[str, Path], optimization: str
) -> None:
    """调用方处理借用消息时，析构失败的数据仍有效。"""
    result = subprocess.run(
        [str(owned_result_binaries[optimization])],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
