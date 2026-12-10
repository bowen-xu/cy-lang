"""提供单态化阶段的 HIR 调用点扫描职责。"""

from __future__ import annotations

from collections.abc import Callable
from typing import final

from cyc.hir.nodes import (
    HirAssign,
    HirBinOp,
    HirCall,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirNameRef,
    HirReturn,
    HirStatement,
    HirType,
    HirUnaryOp,
    HirVarDecl,
    HirWhile,
)

__all__: list[str] = ["MonomorphizationCallScanner"]


type _CreateVarargsInstance = Callable[
    [HirFunction, list[HirExpression], dict[str, HirExpression]],
    HirFunction | None,
]
type _InferTypeArguments = Callable[
    [HirFunction, list[HirExpression]],
    dict[str, HirType] | None,
]
type _CreateGenericInstance = Callable[
    [HirFunction, dict[str, HirType]],
    HirFunction,
]


def _queue_instance(
    instance: HirFunction,
    pending: list[HirFunction],
    existing_names: set[str],
    pending_names: set[str],
) -> None:
    """按首次发现顺序登记尚未进入模块的 specialization。"""

    if instance.name in existing_names or instance.name in pending_names:
        return
    pending_names.add(instance.name)
    pending.append(instance)


def _bind_call_to_instance(
    expression: HirCall,
    callee: HirNameRef,
    instance: HirFunction,
    *,
    consume_kwargs: bool,
) -> None:
    """让调用点的名称与解析结果共同指向生成实例。"""

    expression.resolved_func = instance
    callee.resolved_def = instance
    callee.name = instance.name
    if instance.provenance.instantiation_span is None:
        instance.provenance.instantiation_span = expression.provenance.span
    if consume_kwargs:
        expression.kwargs = {}


@final
class MonomorphizationCallScanner:
    """按源码顺序扫描函数，并登记需要生成的具体函数实例。"""

    def __init__(
        self,
        create_varargs_instance: _CreateVarargsInstance,
        infer_type_arguments: _InferTypeArguments,
        create_generic_instance: _CreateGenericInstance,
        pending: list[HirFunction],
        existing_names: set[str],
        pending_names: set[str],
    ) -> None:
        self._create_varargs_instance = create_varargs_instance
        self._infer_type_arguments = infer_type_arguments
        self._create_generic_instance = create_generic_instance
        self._pending = pending
        self._existing_names = existing_names
        self._pending_names = pending_names

    def scan_function(self, function: HirFunction) -> None:
        """按源码顺序扫描函数体中的所有语句。

        Args:
            function: 待扫描的 HIR 函数。
        """

        for statement in function.body:
            self._scan_statement(statement)

    def _scan_statement(self, statement: HirStatement) -> None:
        if isinstance(statement, HirExprStmt):
            self._scan_expression(statement.expr)
        elif isinstance(statement, HirReturn):
            if statement.value is not None:
                self._scan_expression(statement.value)
        elif isinstance(statement, HirVarDecl):
            if statement.initializer is not None:
                self._scan_expression(statement.initializer)
        elif isinstance(statement, HirAssign):
            self._scan_expression(statement.value)
        elif isinstance(statement, HirIf):
            self._scan_expression(statement.cond)
            for nested in statement.then_body:
                self._scan_statement(nested)
            for _, body in statement.elif_clauses:
                for nested in body:
                    self._scan_statement(nested)
            for nested in statement.else_body or ():
                self._scan_statement(nested)
        elif isinstance(statement, HirMatch):
            self._scan_expression(statement.subject)
            for case in statement.cases:
                if case.pattern_expr is not None:
                    self._scan_expression(case.pattern_expr)
                if case.guard is not None:
                    self._scan_expression(case.guard)
                for nested in case.body:
                    self._scan_statement(nested)
        elif isinstance(statement, HirWhile):
            self._scan_expression(statement.cond)
            for nested in statement.body:
                self._scan_statement(nested)
        elif isinstance(statement, HirFor):
            self._scan_expression(statement.iterable)
            for nested in statement.body:
                self._scan_statement(nested)

    def _scan_expression(self, expression: HirExpression) -> None:
        if isinstance(expression, HirCall):
            self._specialize_call(expression)
            for argument in expression.args:
                self._scan_expression(argument)
            for argument in expression.kwargs.values():
                self._scan_expression(argument)
        elif isinstance(expression, HirBinOp):
            self._scan_expression(expression.left)
            self._scan_expression(expression.right)
        elif isinstance(expression, HirUnaryOp):
            self._scan_expression(expression.operand)

    def _specialize_call(self, expression: HirCall) -> None:
        if not isinstance(expression.callee, HirNameRef):
            return
        target = expression.resolved_func or expression.callee.resolved_def
        if isinstance(target, HirFunction) and any(
            param.is_args for param in target.params
        ):
            instance = self._create_varargs_instance(
                target,
                expression.args,
                expression.kwargs,
            )
            if instance is not None:
                self._register_call_instance(
                    expression,
                    expression.callee,
                    instance,
                    consume_kwargs=True,
                )
        elif isinstance(target, HirFunction) and target.generic_params:
            type_args = self._infer_type_arguments(target, expression.args)
            if type_args:
                instance = self._create_generic_instance(target, type_args)
                if instance.name not in self._existing_names:
                    self._register_call_instance(
                        expression,
                        expression.callee,
                        instance,
                        consume_kwargs=False,
                    )

    def _register_call_instance(
        self,
        expression: HirCall,
        callee: HirNameRef,
        instance: HirFunction,
        *,
        consume_kwargs: bool,
    ) -> None:
        _queue_instance(
            instance,
            self._pending,
            self._existing_names,
            self._pending_names,
        )
        _bind_call_to_instance(
            expression,
            callee,
            instance,
            consume_kwargs=consume_kwargs,
        )
