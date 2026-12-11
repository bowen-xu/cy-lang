"""Tests for the MIR variant typed boundary adapter."""

from __future__ import annotations

import unittest

from cyc.hir.metadata import HirTypeObjectConstructorCase, HirVariantMethodCase
from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFunction,
    HirLiteral,
    HirNode,
    HirPrimitiveType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.mir.variant_contract import (
    resolved_type_object_constructor_cases,
    resolved_type_object_static_cases,
    resolved_variant_method_cases,
)


class MirVariantContractTests(unittest.TestCase):
    """Verify that HIR neutral nodes are explicitly validated and narrowed at the MIR boundary."""

    def test_valid_dispatch_cases_preserve_original_objects(self) -> None:
        """Valid arms should preserve their original object identity and order."""

        value_type = HirPrimitiveType(PrimitiveKind.INT64)
        function = HirFunction("run")
        class_definition = HirClass("Box")
        expression = HirLiteral(1, "int")
        variant_type = HirVariantType([value_type])
        method_case = HirVariantMethodCase[HirNode](0, value_type, function)
        constructor_case = HirTypeObjectConstructorCase[
            HirNode,
            HirNode,
            HirExpression,
        ](
            class_definition=class_definition,
            constructor=function,
            arguments=(expression,),
            keyword_arguments={},
            result_index=0,
            result_variant_type=variant_type,
        )

        self.assertIs(
            function,
            resolved_variant_method_cases((method_case,))[0].method,
        )
        self.assertIs(
            function,
            resolved_type_object_static_cases(((value_type, function),))[0][1],
        )
        self.assertIs(
            class_definition,
            resolved_type_object_constructor_cases((constructor_case,))[
                0
            ].class_definition,
        )

    def test_unresolved_dispatch_nodes_are_rejected(self) -> None:
        """Neutral nodes not resolved to a function or class must fail at the MIR boundary."""

        value_type = HirPrimitiveType(PrimitiveKind.INT64)
        unresolved = HirNode()
        invalid_method = HirVariantMethodCase[HirNode](0, value_type, unresolved)
        invalid_constructor = HirTypeObjectConstructorCase[
            HirNode,
            HirNode,
            HirExpression,
        ](
            class_definition=unresolved,
            constructor=None,
            arguments=(),
            keyword_arguments={},
            result_index=0,
            result_variant_type=HirVariantType([value_type]),
        )

        with self.assertRaises(TypeError):
            _ = resolved_variant_method_cases((invalid_method,))
        with self.assertRaises(TypeError):
            _ = resolved_type_object_static_cases(((value_type, unresolved),))
        with self.assertRaises(TypeError):
            _ = resolved_type_object_constructor_cases((invalid_constructor,))


if __name__ == "__main__":
    _ = unittest.main()
