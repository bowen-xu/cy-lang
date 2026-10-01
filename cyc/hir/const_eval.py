"""``const[T]`` 编译期求值。

只有 ``const`` 初始化表达式必须能在编译期求值。普通全局变量在函数和类签名加载后初始化，
因此仍可包含函数调用等运行时表达式。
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
    """常量表达式无法在编译期求值。"""

    def __init__(self, message: str) -> None:
        super().__init__(f"const eval error: {message}")


def eval_const_expr(expr: HirExpression) -> _ConstValue:
    """计算一个已经完成名称绑定的常量表达式。

    Args:
        expr: 待求值的 HIR 表达式。

    Returns:
        常量表达式对应的 Python 值。

    Raises:
        ConstEvalError: 表达式依赖运行时状态或使用了不支持的运算。
    """

    return _ConstExprEvaluator().eval(expr)


class _ConstExprEvaluator:
    """递归计算单个常量表达式，并缓存 const 名称引用。"""

    def eval(self, expr: HirExpression) -> _ConstValue:
        """递归计算表达式并复用声明上的显式常量缓存。"""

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
    """遍历模块并计算所有 ``const[T]`` 初始化表达式。"""

    def evaluate(self, module: HirModule) -> HirModule:
        """计算模块内的常量声明。

        本 pass 假定常量表达式已经完成名称绑定。对于没有发生 HIR 改写的模块，
        重复调用只会重新计算相同的初始化表达式，并复用名称引用目标上的
        显式常量缓存；传入的模块对象不会被替换。

        Args:
            module: 已完成名称绑定和类型推导的 HIR 模块。

        Returns:
            写入常量缓存后的同一个 HIR 模块。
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
