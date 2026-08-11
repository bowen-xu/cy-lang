"""Exception lowering 的 try_fast_path 职责分片 5。"""

from __future__ import annotations

from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionCatchBodyAnalysisMixin"]

from cyc.hir.nodes import (
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirStatement,
    HirWhile,
)
from cyc.mir.exception_contract import TryCallableContext


class ExceptionCatchBodyAnalysisMixin:
    """封装 try_fast_path 相关的 zero-cost EH 行为。"""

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
        context = TryCallableContext(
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
        legacy_callable_boundary_names = context.legacy_callable_boundary_names
        for nested in body:
            if isinstance(nested, HirFor):
                clean_callable_names.update(
                    self._clean_callable_targets_from_list_loop(
                        nested,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_list_loop(
                        nested,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_list_loop(
                        nested,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_loop(
                        nested, clean_callable_dict_names
                    )
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_dict_view_loop(
                        nested, clean_callable_dict_names
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_dict_view_loop(
                        nested, clean_callable_dict_names
                    )
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_loop(
                        nested, clean_callable_dict_names
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_loop(
                        nested, clean_callable_tuple_names
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_array_loop(
                        nested, clean_callable_array_names
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_list_iterator_loop(
                        nested, clean_callable_list_iterator_names
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_set_iterator_loop(
                        nested, clean_callable_set_iterator_names
                    )
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_list_iterator_loop(
                        nested,
                        clean_callable_list_iterator_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_list_iterator_loop(
                        nested,
                        clean_callable_list_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_iterator_loop(
                        nested,
                        clean_callable_tuple_names,
                        clean_callable_tuple_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_array_iterator_loop(
                        nested,
                        clean_callable_array_names,
                        clean_callable_array_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_iterator_loop(
                        nested,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_dict_view_iterator_loop(
                        nested,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_dict_view_iterator_loop(
                        nested,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                        nested,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                loop_context = context.copy()
                if not self._zero_cost_catch_body_supports_fast_path(
                    nested.body,
                    caught_name=caught_name,
                    as_name=as_name,
                    thrown_names=thrown_names,
                    record_view_aliases=record_view_aliases,
                    current_func=current_func,
                    visiting=visiting,
                    **loop_context.as_mutable_support_kwargs(),
                ):
                    return False
            if isinstance(nested, HirWhile):
                loop_context = context.copy()
                if not self._zero_cost_catch_body_supports_fast_path(
                    nested.body,
                    caught_name=caught_name,
                    as_name=as_name,
                    thrown_names=thrown_names,
                    record_view_aliases=record_view_aliases,
                    current_func=current_func,
                    visiting=visiting,
                    **loop_context.as_mutable_support_kwargs(),
                ):
                    return False
            if isinstance(nested, HirIf):
                if not self._zero_cost_catch_stmt_supports_fast_path(
                    nested,
                    caught_name=caught_name,
                    as_name=as_name,
                    body=body,
                    thrown_names=thrown_names,
                    record_view_aliases=record_view_aliases,
                    current_func=current_func,
                    visiting=visiting,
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
                ):
                    return False
                # 第一步：每个分支从同一份入口证明开始，避免兄弟分支相互污染。
                branch_bodies = [nested.then_body]
                branch_bodies.extend(elif_body for _, elif_body in nested.elif_clauses)
                if nested.else_body:
                    branch_bodies.append(nested.else_body)
                branch_contexts: list[TryCallableContext] = []
                for branch_body in branch_bodies:
                    branch_context = context.copy()
                    if not self._zero_cost_catch_body_supports_fast_path(
                        branch_body,
                        caught_name=caught_name,
                        as_name=as_name,
                        thrown_names=thrown_names,
                        record_view_aliases=record_view_aliases,
                        current_func=current_func,
                        visiting=visiting,
                        **branch_context.as_mutable_support_kwargs(),
                    ):
                        return False
                    branch_contexts.append(branch_context)

                # 第二步：没有 else 时还存在“不进入任何分支”的入口路径。
                if not nested.else_body:
                    branch_contexts.append(context.copy())
                context.retain_common_proofs(branch_contexts)
                continue
            if isinstance(nested, HirMatch):
                if not self._zero_cost_catch_stmt_supports_fast_path(
                    nested,
                    caught_name=caught_name,
                    as_name=as_name,
                    body=body,
                    thrown_names=thrown_names,
                    record_view_aliases=record_view_aliases,
                    current_func=current_func,
                    visiting=visiting,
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
                ):
                    return False
                for case in nested.cases:
                    # match case 只校验各自路径；case 内产生的证明不会流到 match 之后。
                    case_context = context.copy()
                    if not self._zero_cost_catch_body_supports_fast_path(
                        case.body,
                        caught_name=caught_name,
                        as_name=as_name,
                        thrown_names=thrown_names,
                        record_view_aliases=record_view_aliases,
                        current_func=current_func,
                        visiting=visiting,
                        **case_context.as_mutable_support_kwargs(),
                    ):
                        return False
                continue
            if not self._zero_cost_catch_stmt_supports_fast_path(
                nested,
                caught_name=caught_name,
                as_name=as_name,
                body=body,
                thrown_names=thrown_names,
                record_view_aliases=record_view_aliases,
                current_func=current_func,
                visiting=visiting,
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
            ):
                return False
            self._update_clean_callable_context_from_stmt(
                nested,
                clean_callable_names,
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
            )
            self._update_legacy_callable_boundary_context_from_stmt(
                nested, legacy_callable_boundary_names
            )
        return True
