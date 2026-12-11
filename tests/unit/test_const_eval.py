"""Behavioral tests for the constant evaluation phase."""

import unittest

from cyc.hir.const_eval import (
    ConstEvalError,
    ConstEvaluator,
    eval_const_expr,
)
from cyc.hir.nodes import (
    HirBinOp,
    HirFunction,
    HirLiteral,
    HirModule,
    HirNameRef,
    HirReturn,
    HirUnaryOp,
    HirVarDecl,
)


class ConstExpressionEvaluationTests(unittest.TestCase):
    """Verifies operation and name-reference semantics for single constant expressions."""

    def test_evaluates_supported_binary_and_unary_operators(self) -> None:
        expression = HirUnaryOp(
            "-",
            HirBinOp("+", HirLiteral(2, "int"), HirLiteral(3, "int")),
        )

        self.assertEqual(eval_const_expr(expression), -5)

    def test_const_name_reference_reuses_cached_value(self) -> None:
        declaration = HirVarDecl(
            "base",
            initializer=HirLiteral(7, "int"),
            is_const=True,
        )
        reference = HirNameRef("base", resolved_def=declaration)

        self.assertEqual(eval_const_expr(reference), 7)
        self.assertEqual(declaration.const_value, 7)
        self.assertTrue(declaration.has_const_value)

    def test_rejects_runtime_name_reference(self) -> None:
        declaration = HirVarDecl("value", initializer=HirLiteral(1, "int"))
        reference = HirNameRef("value", resolved_def=declaration)

        with self.assertRaisesRegex(ConstEvalError, "non-const reference"):
            eval_const_expr(reference)

    def test_rejects_unsupported_operator(self) -> None:
        expression = HirBinOp("@", HirLiteral(1, "int"), HirLiteral(2, "int"))

        with self.assertRaisesRegex(ConstEvalError, "Unsupported const op"):
            eval_const_expr(expression)


class ConstEvaluatorTraversalTests(unittest.TestCase):
    """Verifies that module traversal covers both top-level and function-body declarations."""

    def test_evaluates_module_and_function_const_declarations(self) -> None:
        module_const = HirVarDecl(
            "module_value",
            initializer=HirLiteral(11, "int"),
            is_const=True,
        )
        local_const = HirVarDecl(
            "local_value",
            initializer=HirLiteral(13, "int"),
            is_const=True,
        )
        function = HirFunction(
            "use_const", body=[local_const, HirReturn(HirLiteral(0, "int"))]
        )
        module = HirModule("consts", declarations=[module_const, function])

        result = ConstEvaluator().evaluate(module)

        self.assertIs(result, module)
        self.assertEqual(module_const.const_value, 11)
        self.assertEqual(local_const.const_value, 13)


if __name__ == "__main__":
    unittest.main()
