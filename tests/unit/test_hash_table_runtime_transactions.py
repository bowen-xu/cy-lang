"""Verify callback failure transactions in the hash runtime with a standalone native binary, without replacing Cy EH integration."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def hash_runtime_binaries(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Provide a native test binary compiled directly from the current support sources.

    Args:
        tmp_path_factory: Temporary build directory factory managed by pytest.

    Returns:
        Executable path corresponding to each optimization level; does not load existing LLJIT binaries.
    """
    compiler = shutil.which("clang++") or shutil.which("c++")
    if compiler is None:
        pytest.skip("hash runtime 原生故障注入需要 C++ 编译器")
    root = Path(__file__).resolve().parents[2]
    build_directory = tmp_path_factory.mktemp("hash-runtime")
    binaries: dict[str, Path] = {}
    for optimization in ("-O0", "-O2"):
        binary = build_directory / f"transactions{optimization}"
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
                str(root / "tests/fixtures/hash_table_transactions.cpp"),
                str(root / "support/hash_table.cpp"),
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
@pytest.mark.parametrize("container", ("dict", "set"))
@pytest.mark.parametrize("scenario", ("hash", "equality", "remove", "success"))
def test_callback_failure_preserves_hash_container_state(
    hash_runtime_binaries: dict[str, Path],
    optimization: str,
    container: str,
    scenario: str,
) -> None:
    """Check exception propagation, original data, callback-visible state, retries, and destructor counts."""
    result = subprocess.run(
        [str(hash_runtime_binaries[optimization]), container, scenario],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
