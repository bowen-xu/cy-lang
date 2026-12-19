"""A compile that leaves the TypeFlow return gate off must not load the TypeFlow engine."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_GATE_ENVIRONMENT = "CY_TYPEFLOW_RETURN_GATE"
_ENGINE_PACKAGE = "typeflow"

_HELLO = """
def main() -> int64:
    print("Hi, Cy!")
    return 0
""".lstrip()


class TypeFlowEngineImportIntegrationTests(unittest.TestCase):
    def _engine_modules_loaded_by(self, *arguments: str) -> list[str]:
        """Return the TypeFlow modules that one compiler command imported."""

        environment = {
            name: value
            for name, value in os.environ.items()
            if name != _GATE_ENVIRONMENT
        }
        result = subprocess.run(
            [sys.executable, "-X", "importtime", "-m", "cyc.main", *arguments],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        modules: list[str] = []
        for line in result.stderr.splitlines():
            if not line.startswith("import time:") or "|" not in line:
                continue
            name = line.split("|")[2].strip()
            if name.split(".")[0] == _ENGINE_PACKAGE:
                modules.append(name)
        return modules

    def _compile_with_gate(self, mode: str) -> list[str]:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "main.cy"
            source.write_text(_HELLO, encoding="utf-8")
            return self._engine_modules_loaded_by(
                "ir", str(source), "--typeflow-return-gate", mode
            )

    def test_a_compile_with_the_gate_off_loads_nothing_from_the_engine(self) -> None:
        self.assertEqual(self._compile_with_gate("off"), [])

    def test_a_compile_with_the_gate_on_loads_the_engine(self) -> None:
        # The control for the test above: the measurement does see the engine when it is used.
        self.assertTrue(self._compile_with_gate("audit"))


if __name__ == "__main__":
    unittest.main()
