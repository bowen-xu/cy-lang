"""Tests for HIR explicit metadata models."""

from __future__ import annotations

import copy
import unittest

from cyc.hir.metadata import HirVariantMethodCase
from cyc.hir.nodes import (
    HirBinOp,
    HirCall,
    HirFor,
    HirFunction,
    HirImport,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirPrimitiveType,
    HirVarDecl,
    PrimitiveKind,
)


class HirMetadataTests(unittest.TestCase):
    """Verify default isolation, deepcopy behavior, and stable field visibility."""

    def test_provenance_is_explicit_and_isolated_per_node(self) -> None:
        left = HirFunction("left")
        right = HirFunction("right")

        left.provenance.origin_module_name = "left_module"

        self.assertEqual("left_module", left.provenance.origin_module_name)
        self.assertIsNone(right.provenance.origin_module_name)

    def test_import_and_module_metadata_are_explicit(self) -> None:
        imported = HirModule("dependency")
        import_decl = HirImport("dependency")
        module = HirModule("main", imports=[import_decl], body=[import_decl])

        import_decl.import_metadata.resolved_modules = (imported,)
        module.module_metadata.resolved_import_modules = (imported,)

        self.assertEqual((imported,), import_decl.import_metadata.resolved_modules)
        self.assertEqual((imported,), module.module_metadata.resolved_import_modules)

    def test_deepcopy_projects_stable_metadata(self) -> None:
        function = HirFunction("work")
        function.provenance.origin_module_name = "source"
        function.provenance.imported_dependency = True

        cloned = copy.deepcopy(function)

        self.assertEqual(function.provenance, cloned.provenance)
        self.assertIsNot(function.provenance, cloned.provenance)

    def test_resolved_call_and_dispatch_metadata_are_structured(self) -> None:
        fallback = HirCall(HirNameRef("fallback"), [])
        call = HirCall(HirNameRef("dispatch"), [])
        method = HirFunction("run")
        member_type = HirPrimitiveType(PrimitiveKind.INT64)
        call.call_metadata.fallback = fallback
        call.runtime_dispatch.variant_method_cases = (
            HirVariantMethodCase(0, member_type, method),
        )

        cloned = copy.deepcopy(call)

        cloned_fallback = cloned.call_metadata.fallback
        self.assertIsNotNone(cloned_fallback)
        assert cloned_fallback is not None
        self.assertIsInstance(cloned_fallback.callee, HirNameRef)
        assert isinstance(cloned_fallback.callee, HirNameRef)
        self.assertEqual("fallback", cloned_fallback.callee.name)
        case = cloned.runtime_dispatch.variant_method_cases[0]
        self.assertEqual(0, case.member_index)
        self.assertIsInstance(case.member_type, HirPrimitiveType)
        assert isinstance(case.member_type, HirPrimitiveType)
        self.assertEqual(PrimitiveKind.INT64, case.member_type.kind)
        self.assertIsInstance(case.method, HirFunction)
        assert isinstance(case.method, HirFunction)
        self.assertEqual("run", case.method.name)

    def test_loop_and_membership_dispatch_metadata_are_isolated(self) -> None:
        iterable = HirNameRef("items")
        loop = HirFor("item", iterable, [])
        other_loop = HirFor("other", HirNameRef("others"), [])
        membership = HirBinOp("in", HirNameRef("needle"), iterable)
        len_function = HirFunction("__len__")

        loop.loop_dispatch.sequence_len_function = len_function
        loop.loop_dispatch.cref_receiver = iterable
        membership.membership_dispatch.sequence_len_function = len_function
        membership.membership_dispatch.cref_receiver = iterable

        self.assertIs(len_function, loop.loop_dispatch.sequence_len_function)
        self.assertIs(iterable, loop.loop_dispatch.cref_receiver)
        self.assertIsNone(other_loop.loop_dispatch.sequence_len_function)
        self.assertIs(
            len_function,
            membership.membership_dispatch.sequence_len_function,
        )
        self.assertIs(iterable, membership.membership_dispatch.cref_receiver)

    def test_node_owned_semantic_metadata_has_explicit_defaults(self) -> None:
        int_type = HirPrimitiveType(PrimitiveKind.INT64)
        function = HirFunction("work")
        parameter = HirParam("value")
        declaration = HirVarDecl("item")
        call = HirCall(HirNameRef("len"), [HirNameRef("items")])
        new_expr = HirNewExpr(int_type)

        self.assertIsNone(function.surface_return_type)
        self.assertIsNone(function.return_constraint_type)
        self.assertIsNone(function.protocol_return_type)
        self.assertIsNone(function.interface_context)
        self.assertIsNone(parameter.protocol_annotation)
        self.assertIsNone(declaration.protocol_annotation)
        self.assertFalse(declaration.is_implicit_assignment_helper)
        self.assertIsNone(call.cref_protocol_receiver)
        self.assertIsNone(new_expr.resolved_element_constructor)


if __name__ == "__main__":
    _ = unittest.main()
