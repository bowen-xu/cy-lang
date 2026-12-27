"""The output of the compiler does not depend on the hash seed of the compiler process."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Final

__all__: list[str] = ["CompilerOutputReproducibilityTests"]

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]

# Compiles the program and prints the digest of its LLVM IR.
_CHILD: Final[str] = (
    "import hashlib, sys\n"
    "from cyc.compiler import compile_file\n"
    "path = sys.argv[1]\n"
    "ir = compile_file(path, search_paths=[sys.argv[2]], compiled={})\n"
    "print(hashlib.sha256(ir.encode()).hexdigest())\n"
)

# An ``isinstance`` of an except binding compares the type of the exception with every type the
# named one covers: the built-in ones and the user-defined classes derived from it.
_ISINSTANCE_PROGRAM: Final[str] = """
class ReadError(Exception):
    code: int64

class LateError(RuntimeError):
    pass

def main() -> int64:
    try:
        raise ValueError("bad")
    except BaseException as e:
        total: int64 = 0
        if isinstance(e, ValueError):
            total = total + 1
        if isinstance(e, Exception):
            total = total + 10
        if isinstance(e, LateError):
            total = total + 100
        if isinstance(e, ReadError):
            total = total + 1000
        if not isinstance(e, StopIteration):
            total = total + 10000
        return total
    return 0
"""


class CompilerOutputReproducibilityTests(unittest.TestCase):
    """The same program compiles to the same code in compiler processes with other hash seeds."""

    def test_the_ir_does_not_depend_on_the_hash_seed(self) -> None:
        # The order in which a set is walked depends on the hash seed, which differs from
        # process to process. Comparisons emitted in such an order would put a different
        # order of type IDs into the program each time the compiler runs.
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "case.cy"
            _ = source.write_text(_ISINSTANCE_PROGRAM, encoding="utf-8")
            digests = [
                self._digest_in_child_process(source, seed)
                for seed in ("0", "1", "2", "3", "random")
            ]
        self.assertEqual(len(set(digests)), 1, digests)

    @staticmethod
    def _digest_in_child_process(source: Path, seed: str) -> str:
        """Compile ``source`` in a process started with hash seed ``seed`` and digest its IR."""

        environment = {
            **os.environ,
            "PYTHONHASHSEED": seed,
            "PYTHONPATH": os.pathsep.join(path for path in sys.path if path),
        }
        completed = subprocess.run(
            [sys.executable, "-c", _CHILD, str(source), str(source.parent)],
            cwd=_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        if completed.returncode != 0:
            raise AssertionError(completed.stderr[-2000:])
        return completed.stdout.strip()


if __name__ == "__main__":
    unittest.main()
