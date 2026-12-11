"""Capability validation tests for the MIR lowering composition root."""

from __future__ import annotations

import unittest

from cyc.mir.ir import MirFunction, MirVar
from cyc.mir.lower import MirLowerer
from cyc.mir.lowering_capabilities import (
    MirLoweringCapabilityError,
    validate_mir_lowering_capabilities,
)


class MirLoweringCapabilityTests(unittest.TestCase):
    """Verify that the full composition starts cleanly and fails fast when safety-critical capabilities are missing."""

    def test_complete_lowerer_satisfies_required_capabilities(self) -> None:
        validate_mir_lowering_capabilities(MirLowerer())

    def test_missing_capabilities_fail_with_stable_diagnostic(self) -> None:
        with self.assertRaisesRegex(
            MirLoweringCapabilityError,
            "_canonical_type",
        ):
            validate_mir_lowering_capabilities(object())

    def test_function_context_owns_current_block_and_variables(self) -> None:
        lowerer = MirLowerer()
        function = MirFunction(name="probe")
        block = function.new_block("entry")
        variables = {"value": MirVar(name="%value")}

        lowerer._current_func = function
        lowerer._current_block = block
        lowerer._var_map = variables
        cleanup_entries = []
        lowerer._cleanup_vars = cleanup_entries
        scope_stack = [0]
        lowerer._scope_stack = scope_stack

        self.assertIs(lowerer._function_context.current_block, block)
        self.assertIs(lowerer._function_context.variables, variables)
        self.assertIs(lowerer._cleanup_state.entries, cleanup_entries)
        self.assertIs(lowerer._cleanup_state.scope_stack, scope_stack)


if __name__ == "__main__":
    unittest.main()
