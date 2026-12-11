"""Compile-time evaluation for ``const[T]``.

Only ``const`` initializers must be evaluable at compile time. Regular global variables
are initialized after function and class signatures are loaded, so they may still contain
runtime expressions such as function calls.
"""

import operator
from collections.abc import Callable
from typing import Final, cast

from cyc.hir.nodes import (
    HirBinOp,
    HirClass,
    HirExpression,
    HirFor,
    HirFunction,
    HirIf,
    HirLiteral,
    HirModule,
    HirNameRef,
    HirNode,
    HirStatement,
    HirTry,
    HirUnaryOp,
    HirVarDecl,
    HirWhile,
)

__all__: list[str] = ["ConstEvalError", "ConstEvaluator", "eval_const_expr"]

type _ConstValue = int | float | str | bool | None
type _BinaryOperator = Callable[[_ConstValue, _ConstValue], _ConstValue]
type _UnaryOperator = Callable[[_ConstValue], _ConstValue]

_BINARY_OPERATORS: Final[dict[str, _BinaryOperator]] = {
    "+": cast(_BinaryOperator, operator.add),
    "-": cast(_BinaryOperator, operator.sub),
    "*": cast(_BinaryOperator, operator.mul),
    "/": cast(_BinaryOperator, operator.truediv),
    "//": cast(_BinaryOperator, operator.floordiv),
    "%": cast(_BinaryOperator, operator.mod),
    "**": cast(_BinaryOperator, operator.pow),
    "==": cast(_BinaryOperator, operator.eq),
    "!=": cast(_BinaryOperator, operator.ne),
    "<": cast(_BinaryOperator, operator.lt),
    "<=": cast(_BinaryOperator, operator.le),
    ">": cast(_BinaryOperator, operator.gt),
    ">=": cast(_BinaryOperator, operator.ge),
    "and": lambda left, right: bool(left) and bool(right),
    "or": lambda left, right: bool(left) or bool(right),
}

_UNARY_OPERATORS: Final[dict[str, _UnaryOperator]] = {
    "-": cast(_UnaryOperator, operator.neg),
    "+": cast(_UnaryOperator, operator.pos),
    "not": lambda value: not bool(value),
    "~": cast(_UnaryOperator, operator.invert),
}


class ConstEvalError(Exception):
    """Raised when a constant expression cannot be evaluated at compile time."""

    def __init__(self, message: str) -> None:
        super().__init__(f"const eval error: {message}")


def eval_const_expr(expr: HirExpression) -> _ConstValue:
    """Evaluate a name-bound constant expression.

    Args:
        expr: HIR expression to evaluate.

    Returns:
        Python value corresponding to the constant expression.

    Raises:
        ConstEvalError: If the expression depends on runtime state or uses unsupported operations.
    """

    return _ConstExprEvaluator().eval(expr)


class _ConstExprEvaluator:
    """Recursively evaluate a single constant expression and cache const name references."""

    def eval(self, expr: HirExpression) -> _ConstValue:
        """Recursively evaluate an expression and reuse explicit constant caches on declarations."""

        if isinstance(expr, HirLiteral):
            return expr.value
        if isinstance(expr, HirBinOp):
            left = self.eval(expr.left)
            right = self.eval(expr.right)
            if left is None or right is None:
                raise ConstEvalError(f"Cannot evaluate {expr}")
            operation = _BINARY_OPERATORS.get(expr.op)
            if operation is None:
                raise ConstEvalError(f"Unsupported const op: {expr.op}")
            return operation(left, right)
        if isinstance(expr, HirUnaryOp):
            value = self.eval(expr.operand)
            if value is None:
                raise ConstEvalError(f"Cannot evaluate {expr}")
            operation = _UNARY_OPERATORS.get(expr.op)
            if operation is None:
                raise ConstEvalError(f"Unsupported const unary op: {expr.op}")
            return operation(value)
        if isinstance(expr, HirNameRef):
            return self._eval_name_ref(expr)
        raise ConstEvalError(f"Cannot evaluate expression: {type(expr).__name__}")

    def _eval_name_ref(self, expr: HirNameRef) -> _ConstValue:
        declaration = expr.resolved_def
        if not isinstance(declaration, HirVarDecl) or not declaration.is_const:
            raise ConstEvalError(f"Cannot evaluate non-const reference: {expr.name}")
        if declaration.has_const_value:
            return declaration.const_value
        if declaration.initializer is None:
            raise ConstEvalError(f"Cannot evaluate non-const reference: {expr.name}")
        value = self.eval(declaration.initializer)
        declaration.const_value = value
        declaration.has_const_value = True
        return value


class ConstEvaluator:
    """Traverse the module and evaluate all ``const[T]`` initializer expressions."""

    def evaluate(self, module: HirModule) -> HirModule:
        """Evaluate constant declarations within a module.

        This pass assumes constant expressions are already name-bound. For modules without
        HIR rewrites, repeated invocations simply recompute the same initializers and reuse
        explicit constant caches on name-reference targets; the passed module object is not
        replaced.

        Args:
            module: Name-bound and type-inferred HIR module.

        Returns:
            The same HIR module populated with constant caches.
        """

        for decl in module.declarations:
            self._eval_decl(decl)
        return module

    def _eval_decl(self, node: HirNode) -> None:
        if (
            isinstance(node, HirVarDecl)
            and node.is_const
            and node.initializer is not None
        ):
            node.const_value = eval_const_expr(node.initializer)
            node.has_const_value = True
        elif isinstance(node, HirFunction):
            for stmt in node.body:
                self._eval_stmt(stmt)
        elif isinstance(node, HirClass):
            for member in node.members:
                self._eval_decl(member)

    def _eval_stmt(self, stmt: HirStatement) -> None:
        if isinstance(stmt, HirVarDecl) and stmt.is_const:
            if stmt.initializer is not None:
                stmt.const_value = eval_const_expr(stmt.initializer)
                stmt.has_const_value = True
            return
        if isinstance(stmt, HirIf):
            for nested in stmt.then_body:
                self._eval_stmt(nested)
            for _, body in stmt.elif_clauses:
                for nested in body:
                    self._eval_stmt(nested)
            for nested in stmt.else_body or ():
                self._eval_stmt(nested)
            return
        if isinstance(stmt, HirWhile):
            for nested in stmt.body:
                self._eval_stmt(nested)
            return
        if isinstance(stmt, HirFor):
            for nested in stmt.body:
                self._eval_stmt(nested)
            return
        if isinstance(stmt, HirTry):
            for nested in stmt.body:
                self._eval_stmt(nested)
            for _, _, body in stmt.except_clauses:
                for nested in body:
                    self._eval_stmt(nested)
            for nested in stmt.finally_body:
                self._eval_stmt(nested)
