"""沿 HIR 控制流查找 try 前 callable storage 路径状态。"""

from __future__ import annotations

from cyc.hir.nodes import (
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirStatement,
    HirTry,
    HirWhile,
)
from cyc.mir.exception_contract import TryCallableContext
from cyc.mir.exception_flow_host import ExceptionFlowHost

__all__: list[str] = ["find_try_callable_context_in_body"]


def find_try_callable_context_in_body(
    host: ExceptionFlowHost,
    body: list[HirStatement],
    target: HirTry,
    context: TryCallableContext,
    current_function: HirFunction | None,
) -> TryCallableContext | None:
    """沿控制流结构查找目标 try，并返回进入目标前的路径状态。

    分支和循环使用上下文副本探索；只有在目标路径未命中时，才把当前语句的
    storage 事实合并回外层路径。这样不会把其他分支证明错误地传播到目标 try。

    Args:
        host: 提供语句级 callable storage 更新能力的异常分析宿主。
        body: 待扫描的 HIR 语句序列。
        target: 需要定位的目标 try 语句。
        context: 进入当前语句序列时的路径事实。
        current_function: 当前 HIR 函数，用于解析赋值目标类型。

    Returns:
        目标 try 的进入状态；当前序列未找到目标时返回 ``None``。
    """
    for statement in body:
        if statement is target:
            return context
        if isinstance(statement, HirIf):
            found = find_try_callable_context_in_body(
                host, statement.then_body, target, context.copy(), current_function
            )
            if found is not None:
                return found
            for _, elif_body in statement.elif_clauses:
                found = find_try_callable_context_in_body(
                    host, elif_body, target, context.copy(), current_function
                )
                if found is not None:
                    return found
            if statement.else_body:
                found = find_try_callable_context_in_body(
                    host, statement.else_body, target, context.copy(), current_function
                )
                if found is not None:
                    return found
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            continue
        if isinstance(statement, HirMatch):
            for case in statement.cases:
                found = find_try_callable_context_in_body(
                    host, case.body, target, context.copy(), current_function
                )
                if found is not None:
                    return found
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            continue
        if isinstance(statement, HirFor):
            loop_context = context.copy()
            host._update_try_callable_context_for_stmt(
                statement, loop_context, current_function
            )
            found = find_try_callable_context_in_body(
                host, statement.body, target, loop_context, current_function
            )
            if found is not None:
                return found
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            continue
        if isinstance(statement, HirWhile):
            found = find_try_callable_context_in_body(
                host, statement.body, target, context.copy(), current_function
            )
            if found is not None:
                return found
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            continue
        if isinstance(statement, HirTry):
            found = find_try_callable_context_in_body(
                host, statement.body, target, context.copy(), current_function
            )
            if found is not None:
                return found
            for _, _, except_body in statement.except_clauses:
                found = find_try_callable_context_in_body(
                    host, except_body, target, context.copy(), current_function
                )
                if found is not None:
                    return found
            found = find_try_callable_context_in_body(
                host, statement.finally_body, target, context.copy(), current_function
            )
            if found is not None:
                return found
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            continue
        host._update_try_callable_context_for_stmt(statement, context, current_function)
    return None
