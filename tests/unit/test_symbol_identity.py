"""Tests for function symbol identity and capabilities."""

from __future__ import annotations

import copy
import unittest

from cyc.hir.nodes import HirFunction
from cyc.hir.symbol_identity import (
    FunctionCapability,
    FunctionInstanceKind,
    function_abi_symbol_name,
    function_owner_symbol_name,
    set_function_owner,
    set_function_source_name,
)


class FunctionSymbolIdentityTests(unittest.TestCase):
    """Verify that identity fields do not rely on reverse-parsing the final emitted name."""

    def test_entrypoint_capability_is_recorded_at_definition(self) -> None:
        function = HirFunction("main")

        self.assertTrue(
            function.symbol_identity.has(FunctionCapability.ENTRYPOINT)
        )

    def test_deepcopy_preserves_but_isolates_symbol_identity(self) -> None:
        function = HirFunction("print")
        function.symbol_identity.instance_kind = FunctionInstanceKind.VARARGS
        function.symbol_identity.add(FunctionCapability.VARIADIC_PRINT)

        cloned = copy.deepcopy(function)
        cloned.symbol_identity.owner_name = "Console"

        self.assertTrue(
            cloned.symbol_identity.has(FunctionCapability.VARIADIC_PRINT)
        )
        self.assertIsNone(function.symbol_identity.owner_name)

    def test_owner_symbol_is_encoded_from_metadata(self) -> None:
        function = HirFunction("render")
        set_function_owner(function, "Widget")

        self.assertEqual(function_owner_symbol_name(function), "Widget__render")
        self.assertEqual(
            function_abi_symbol_name(
                function,
                origin_module="ui",
                current_module="app",
                externalize_imported=True,
            ),
            "ui__Widget__render",
        )

    def test_generated_owner_qualified_name_is_explicit(self) -> None:
        function = HirFunction("Widget__render__iface_T")
        set_function_owner(
            function,
            "Widget",
            owner_qualified_name=function.name,
        )

        self.assertEqual(
            function_owner_symbol_name(function),
            "Widget__render__iface_T",
        )

    def test_final_abi_override_is_not_reencoded(self) -> None:
        function = HirFunction("render")
        set_function_owner(function, "Widget")
        function.symbol_identity.abi_name_override = "ui__Widget__render"

        self.assertEqual(
            function_abi_symbol_name(
                function,
                origin_module="ui",
                current_module="app",
                externalize_imported=True,
            ),
            "ui__Widget__render",
        )

    def test_source_name_updates_identity(self) -> None:
        function = HirFunction("generated")

        set_function_source_name(function, "source")

        self.assertEqual(function.source_name, "source")
        self.assertEqual(function.symbol_identity.source_name, "source")


if __name__ == "__main__":
    unittest.main()
