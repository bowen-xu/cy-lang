"""Exception lowering 的 try_fast_path 職责分片 5。"""

from __future__ import annotations

from cyc.hir.nodes import HirFor, HirFunction, HirIf, HirMatch, HirStatement, HirWhile
from cyc.mir.exception_contract import TryCallableContext
from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionCatchBodyAnalysisMixin"]


def _catch_stmt_options(
    host: ExceptionFinallyHost,
    statement: HirStatement,
    *,
    body: list[HirStatement],
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """使用统一的 callable context 检查 catch 语句。"""

    return host._zero_cost_catch_stmt_supports_fast_path(
        statement,
        caught_name=caught_name,
        as_name=as_name,
        body=body,
        thrown_names=thrown_names,
        record_view_aliases=record_view_aliases,
        current_func=current_func,
        visiting=visiting,
        **context.as_mutable_support_kwargs(),
    )


def _catch_loop_supports(
    host: ExceptionFinallyHost,
    statement: HirStatement,
    *,
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """验证 loop catch 分支并隔离其 callable 证明状态。"""

    if isinstance(statement, HirFor):
        _register_catch_loop_targets(host, statement, context)
    if isinstance(statement, (HirFor, HirWhile)):
        return _catch_branch_body_supports(
            host,
            statement.body,
            caught_name=caught_name,
            as_name=as_name,
            thrown_names=thrown_names,
            record_view_aliases=record_view_aliases,
            current_func=current_func,
            visiting=visiting,
            context=context.copy(),
        )
    return True


def _register_catch_collection_targets(
    host: ExceptionFinallyHost,
    statement: HirFor,
    context: TryCallableContext,
) -> None:
    """从 list/dict-view/tuple/array loop 推进 callable 证明。"""

    context.clean_callable_names.update(
        host._clean_callable_targets_from_list_loop(
            statement,
            context.clean_callable_list_names,
            context.clean_callable_tuple_names,
            context.clean_callable_dict_names,
        )
    )
    context.clean_callable_list_names.update(
        host._clean_callable_list_targets_from_list_loop(
            statement,
            context.clean_callable_list_names,
            context.clean_callable_tuple_names,
            context.clean_callable_dict_names,
        )
    )
    context.clean_callable_dict_names.update(
        host._clean_callable_dict_targets_from_list_loop(
            statement,
            context.clean_callable_list_names,
            context.clean_callable_tuple_names,
            context.clean_callable_dict_names,
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_dict_view_loop(
            statement, context.clean_callable_dict_names
        )
    )
    context.clean_callable_list_names.update(
        host._clean_callable_list_targets_from_dict_view_loop(
            statement, context.clean_callable_dict_names
        )
    )
    context.clean_callable_dict_names.update(
        host._clean_callable_dict_targets_from_dict_view_loop(
            statement, context.clean_callable_dict_names
        )
    )
    context.clean_callable_tuple_names.update(
        host._clean_callable_tuple_targets_from_dict_items_loop(
            statement, context.clean_callable_dict_names
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_tuple_loop(
            statement, context.clean_callable_tuple_names
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_array_loop(
            statement, context.clean_callable_array_names
        )
    )


def _register_catch_iterator_targets(
    host: ExceptionFinallyHost,
    statement: HirFor,
    context: TryCallableContext,
) -> None:
    """从 iterator loop 推进 callable 证明。"""

    context.clean_callable_names.update(
        host._clean_callable_targets_from_list_iterator_loop(
            statement, context.clean_callable_list_iterator_names
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_set_iterator_loop(
            statement, context.clean_callable_set_iterator_names
        )
    )
    context.clean_callable_list_names.update(
        host._clean_callable_list_targets_from_list_iterator_loop(
            statement, context.clean_callable_list_iterator_names
        )
    )
    context.clean_callable_dict_names.update(
        host._clean_callable_dict_targets_from_list_iterator_loop(
            statement, context.clean_callable_list_iterator_names
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_tuple_iterator_loop(
            statement,
            context.clean_callable_tuple_names,
            context.clean_callable_tuple_iterator_names,
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_array_iterator_loop(
            statement,
            context.clean_callable_array_names,
            context.clean_callable_array_iterator_names,
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_dict_view_iterator_loop(
            statement,
            context.clean_callable_dict_names,
            context.clean_callable_dict_view_iterator_names,
        )
    )
    context.clean_callable_list_names.update(
        host._clean_callable_list_targets_from_dict_view_iterator_loop(
            statement,
            context.clean_callable_dict_names,
            context.clean_callable_dict_view_iterator_names,
        )
    )
    context.clean_callable_dict_names.update(
        host._clean_callable_dict_targets_from_dict_view_iterator_loop(
            statement,
            context.clean_callable_dict_names,
            context.clean_callable_dict_view_iterator_names,
        )
    )
    context.clean_callable_tuple_names.update(
        host._clean_callable_tuple_targets_from_dict_items_iterator_loop(
            statement,
            context.clean_callable_dict_names,
            context.clean_callable_dict_view_iterator_names,
        )
    )


def _register_catch_loop_targets(
    host: ExceptionFinallyHost,
    statement: HirFor,
    context: TryCallableContext,
) -> None:
    """从各类容器 loop 推进 callable storage 证明。"""

    _register_catch_collection_targets(host, statement, context)
    _register_catch_iterator_targets(host, statement, context)


def _catch_branch_body_supports(
    host: ExceptionFinallyHost,
    body: list[HirStatement],
    *,
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """在一条分支路径中复用 catch body 分析。"""

    return host._zero_cost_catch_body_supports_fast_path(
        body,
        caught_name=caught_name,
        as_name=as_name,
        thrown_names=thrown_names,
        record_view_aliases=record_view_aliases,
        current_func=current_func,
        visiting=visiting,
        **context.as_mutable_support_kwargs(),
    )


def _catch_conditional_supports(
    host: ExceptionFinallyHost,
    statement: HirIf,
    *,
    body: list[HirStatement],
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """分析 if 的每条路径并合并所有后续都成立的证明。"""

    if not _catch_stmt_options(
        host,
        statement,
        body=body,
        caught_name=caught_name,
        as_name=as_name,
        thrown_names=thrown_names,
        record_view_aliases=record_view_aliases,
        current_func=current_func,
        visiting=visiting,
        context=context,
    ):
        return False
    branch_bodies = [statement.then_body]
    branch_bodies.extend(elif_body for _, elif_body in statement.elif_clauses)
    if statement.else_body:
        branch_bodies.append(statement.else_body)
    branch_contexts: list[TryCallableContext] = []
    for branch_body in branch_bodies:
        branch_context = context.copy()
        if not _catch_branch_body_supports(
            host,
            branch_body,
            caught_name=caught_name,
            as_name=as_name,
            thrown_names=thrown_names,
            record_view_aliases=record_view_aliases,
            current_func=current_func,
            visiting=visiting,
            context=branch_context,
        ):
            return False
        branch_contexts.append(branch_context)
    if not statement.else_body:
        branch_contexts.append(context.copy())
    context.retain_common_proofs(branch_contexts)
    return True


def _catch_match_supports(
    host: ExceptionFinallyHost,
    statement: HirMatch,
    *,
    body: list[HirStatement],
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """分析 match 的各个 case，不将 case 内证明泄漏到 match 之后。"""

    if not _catch_stmt_options(
        host,
        statement,
        body=body,
        caught_name=caught_name,
        as_name=as_name,
        thrown_names=thrown_names,
        record_view_aliases=record_view_aliases,
        current_func=current_func,
        visiting=visiting,
        context=context,
    ):
        return False
    for case in statement.cases:
        if not _catch_branch_body_supports(
            host,
            case.body,
            caught_name=caught_name,
            as_name=as_name,
            thrown_names=thrown_names,
            record_view_aliases=record_view_aliases,
            current_func=current_func,
            visiting=visiting,
            context=context.copy(),
        ):
            return False
    return True


def _catch_statement_supports(
    host: ExceptionFinallyHost,
    statement: HirStatement,
    *,
    body: list[HirStatement],
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """处理 catch body 中的一般语句并推进命名证明。"""

    if not _catch_stmt_options(
        host,
        statement,
        body=body,
        caught_name=caught_name,
        as_name=as_name,
        thrown_names=thrown_names,
        record_view_aliases=record_view_aliases,
        current_func=current_func,
        visiting=visiting,
        context=context,
    ):
        return False
    host._update_clean_callable_context_from_stmt(
        statement,
        context.clean_callable_names,
        clean_callable_list_names=context.clean_callable_list_names,
        clean_callable_dict_names=context.clean_callable_dict_names,
        clean_callable_set_names=context.clean_callable_set_names,
        clean_callable_tuple_names=context.clean_callable_tuple_names,
        clean_callable_array_names=context.clean_callable_array_names,
        clean_callable_list_iterator_names=context.clean_callable_list_iterator_names,
        clean_callable_set_iterator_names=context.clean_callable_set_iterator_names,
        clean_callable_tuple_iterator_names=context.clean_callable_tuple_iterator_names,
        clean_callable_array_iterator_names=context.clean_callable_array_iterator_names,
        clean_callable_dict_view_iterator_names=(
            context.clean_callable_dict_view_iterator_names
        ),
    )
    host._update_legacy_callable_boundary_context_from_stmt(
        statement,
        context.legacy_callable_boundary_names,
    )
    return True


class ExceptionCatchBodyAnalysisMixin:
    """封装 try_fast_path 相关的 zero-cost EH 行为。"""

    @staticmethod
    def _new_catch_callable_context(
        *,
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_array_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
        legacy_callable_boundary_names: set[str] | None,
    ) -> TryCallableContext:
        """从 catch 入口参数建立可独立推进的 callable 证明上下文。"""

        return TryCallableContext(
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=(
                legacy_callable_boundary_names
                if legacy_callable_boundary_names is not None
                else set()
            ),
        )

    def _zero_cost_catch_body_supports_fast_path(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
        *,
        caught_name: str | None,
        as_name: str | None,
        thrown_names: set[str] | None,
        record_view_aliases: set[str],
        current_func: HirFunction | None,
        visiting: set[int],
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_array_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        context = self._new_catch_callable_context(
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        for nested in body:
            if isinstance(nested, (HirFor, HirWhile)) and not _catch_loop_supports(
                self,
                nested,
                caught_name=caught_name,
                as_name=as_name,
                thrown_names=thrown_names,
                record_view_aliases=record_view_aliases,
                current_func=current_func,
                visiting=visiting,
                context=context.copy(),
            ):
                return False
            if isinstance(nested, HirIf) and not _catch_conditional_supports(
                self,
                nested,
                body=body,
                caught_name=caught_name,
                as_name=as_name,
                thrown_names=thrown_names,
                record_view_aliases=record_view_aliases,
                current_func=current_func,
                visiting=visiting,
                context=context,
            ):
                return False
            elif isinstance(nested, HirIf):
                continue
            if isinstance(nested, HirMatch) and not _catch_match_supports(
                self,
                nested,
                body=body,
                caught_name=caught_name,
                as_name=as_name,
                thrown_names=thrown_names,
                record_view_aliases=record_view_aliases,
                current_func=current_func,
                visiting=visiting,
                context=context,
            ):
                return False
            elif isinstance(nested, HirMatch):
                continue
            if not _catch_statement_supports(
                self,
                nested,
                body=body,
                caught_name=caught_name,
                as_name=as_name,
                thrown_names=thrown_names,
                record_view_aliases=record_view_aliases,
                current_func=current_func,
                visiting=visiting,
                context=context,
            ):
                return False
        return True
