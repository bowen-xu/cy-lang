"""Tests for resolving the TypeFlow return gate mode without loading the engine."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

from cyc import typeflow_return_gate
from typeflow import cy_bridge, cy_bridge_context

ROOT = Path(__file__).resolve().parents[2]

_RESOLVE_DEFAULT_MODE = """
import sys
from cyc.typeflow_return_gate import normalize_cy_typeflow_return_gate_mode

assert normalize_cy_typeflow_return_gate_mode(None) == "off"
engine = [name for name in sys.modules if name.split(".")[0] == "typeflow"]
assert not engine, engine
"""


class TypeFlowReturnGateTests(unittest.TestCase):
    def test_resolving_the_default_mode_loads_nothing_from_the_engine(self) -> None:
        gate_environment = typeflow_return_gate.CY_TYPEFLOW_RETURN_GATE_ENV
        environment = {
            name: value
            for name, value in os.environ.items()
            if name != gate_environment
        }

        _ = subprocess.run(
            [sys.executable, "-c", _RESOLVE_DEFAULT_MODE],
            cwd=ROOT,
            env=environment,
            check=True,
        )

    def test_the_bridge_publishes_the_definitions_of_the_compiler(self) -> None:
        self.assertIs(
            cy_bridge.normalize_cy_typeflow_return_gate_mode,
            typeflow_return_gate.normalize_cy_typeflow_return_gate_mode,
        )
        self.assertIs(
            cy_bridge.CyTypeFlowBridgeError, typeflow_return_gate.CyTypeFlowBridgeError
        )
        self.assertIs(
            cy_bridge_context.CyTypeFlowBridgeError,
            typeflow_return_gate.CyTypeFlowBridgeError,
        )
        self.assertEqual(
            cy_bridge_context.CY_TYPEFLOW_RETURN_GATE_ENV,
            typeflow_return_gate.CY_TYPEFLOW_RETURN_GATE_ENV,
        )
        self.assertEqual(
            cy_bridge_context.CY_TYPEFLOW_RETURN_GATE_MODES,
            typeflow_return_gate.CY_TYPEFLOW_RETURN_GATE_MODES,
        )

    def test_the_error_keeps_the_name_the_bridge_publishes(self) -> None:
        self.assertEqual(
            cy_bridge_context.CyTypeFlowBridgeError.__module__,
            "typeflow.cy_bridge_context",
        )


if __name__ == "__main__":
    unittest.main()
