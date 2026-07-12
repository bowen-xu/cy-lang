"""HIR call-site traversal for monomorphization.

Traversal state is kept in a short-lived collaborator so ``Monomorphizer`` can
focus on constructing and caching concrete function instances.
"""

from __future__ import annotations

from typing import Protocol

from cyc.hir.nodes import (
    HirAssign,
    HirBinOp,
    HirCall,
    HirExprStmt,
    HirExpression,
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


class _InstanceProvider(Protocol):
    """Narrow instance-construction boundary required by the scanner."""

    def _get_or_create_varargs_instance(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression],
    ) -> HirFunction | None: ...

    def _infer_type_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
    ) -> dict[str, HirType] | None: ...

    def _get_or_create_instance(
        self,
        func: HirFunction,
        type_args: dict[str, HirType],
    ) -> HirFunction: ...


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
    if consume_kwargs:
        expression.kwargs = {}


class _CallSiteScanner:
    """Traverse one function while sharing the module's pending-instance state."""

    def __init__(
        self,
        provider: _InstanceProvider,
        pending: list[HirFunction],
        existing_names: set[str],
        pending_names: set[str],
    ) -> None:
        self._provider = provider
        self._pending = pending
        self._existing_names = existing_names
        self._pending_names = pending_names

    def scan_function(self, function: HirFunction) -> None:
        """Scan every statement in a function body in source order."""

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
        if isinstance(target, HirFunction) and any(param.is_args for param in target.params):
            instance = self._provider._get_or_create_varargs_instance(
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
            type_args = self._provider._infer_type_args(target, expression.args)
            if type_args:
                instance = self._provider._get_or_create_instance(target, type_args)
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
