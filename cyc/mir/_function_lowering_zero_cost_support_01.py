"""Function lowering 的 zero_cost_support 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirAssign,
    HirDel,
    HirFor,
    HirFuncType,
    HirFunction,
    HirIf,
    HirMatch,
    HirNameRef,
    HirRaise,
    HirTry,
    HirTypeAlias,
    HirVarDecl,
    HirWhile,
)

class _FunctionLoweringZeroCostSupport01:
    """封装 zero_cost_support 相关的 MIR lowering 行为。"""

    def _zero_cost_support_clean_context_from_function(self, func: HirFunction) -> dict[str, set[str]]:
        return {
            "callable": self._clean_callable_param_names(func),
            "callable_list": self._clean_callable_list_param_names(func),
            "callable_dict": self._clean_callable_dict_param_names(func),
            "callable_set": self._clean_callable_set_param_names(func),
            "callable_tuple": self._clean_callable_tuple_param_names(func),
            "callable_array": self._clean_callable_array_param_names(func),
            "callable_list_iterator": set(),
            "callable_set_iterator": set(),
            "callable_tuple_iterator": set(),
            "callable_array_iterator": set(),
            "callable_dict_view_iterator": set(),
            "legacy_callable_boundary": self._legacy_callable_boundary_param_names(func),
            "vref_list_iterator": set(),
            "vref_dict_view_iterator": set(),
        }

    def _copy_zero_cost_support_clean_context(self, context: dict[str, set[str]]) -> dict[str, set[str]]:
        return {name: set(values) for name, values in context.items()}

    def _merge_zero_cost_support_clean_context(
        self,
        target: dict[str, set[str]],
        fallthrough_contexts: list[dict[str, set[str]]],
    ) -> None:
        if not fallthrough_contexts:
            return
        for name in target:
            target[name] = set.intersection(*(set(context[name]) for context in fallthrough_contexts))

    def _function_body_supports_zero_cost_fast_path(
        self,
        body,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        for stmt in body:
            if not self._function_stmt_supports_zero_cost_fast_path(
                stmt,
                func,
                visiting,
                zero_cost_try_raise_ids,
                clean_context,
            ):
                return False
            if not self._function_support_stmt_can_fallthrough(stmt):
                return True
        return True

    def _function_stmt_supports_zero_cost_fast_path(
        self,
        stmt,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not self._function_stmt_base_supports_zero_cost_fast_path(
            stmt,
            func,
            visiting,
            zero_cost_try_raise_ids,
            clean_context,
        ):
            return False
        if isinstance(stmt, HirTry):
            return True
        if isinstance(stmt, HirIf):
            return self._function_if_supports_zero_cost_fast_path(
                stmt,
                func,
                visiting,
                zero_cost_try_raise_ids,
                clean_context,
            )
        if isinstance(stmt, HirMatch):
            return self._function_match_supports_zero_cost_fast_path(
                stmt,
                func,
                visiting,
                zero_cost_try_raise_ids,
                clean_context,
            )
        if isinstance(stmt, HirWhile):
            if not self._function_stmt_expressions_support_zero_cost_fast_path(stmt, func, clean_context):
                return False
            body_context = self._copy_zero_cost_support_clean_context(clean_context)
            return self._function_body_supports_zero_cost_fast_path(
                stmt.body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                body_context,
            )
        if isinstance(stmt, HirFor):
            body_context = self._copy_zero_cost_support_clean_context(clean_context)
            self._update_zero_cost_support_context_from_for_targets(stmt, body_context)
            if not self._function_stmt_expressions_support_zero_cost_fast_path(stmt, func, body_context):
                return False
            return self._function_body_supports_zero_cost_fast_path(
                stmt.body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                body_context,
            )
        if isinstance(stmt, (HirFunction, HirTypeAlias)):
            return True
        self._update_zero_cost_support_context_from_linear_stmt(stmt, func, clean_context)
        return self._function_stmt_expressions_support_zero_cost_fast_path(stmt, func, clean_context)

    def _function_stmt_base_supports_zero_cost_fast_path(
        self,
        stmt,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if (
            self._stmt_uses_sequence_protocol_lowering(stmt)
            and not self._sequence_protocol_stmt_supports_zero_cost_fast_path(stmt)
        ):
            return False
        if (
            self._stmt_uses_iterator_protocol_lowering(stmt)
            and not self._iterator_protocol_stmt_supports_zero_cost_fast_path(stmt)
        ):
            return False
        if isinstance(stmt, HirTry):
            return self._try_supports_zero_cost_fast_path(
                stmt,
                current_func=func,
                visiting=visiting,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_set_names=clean_context["callable_set"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_array_names=clean_context["callable_array"],
                clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
                clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
                clean_callable_tuple_iterator_names=clean_context["callable_tuple_iterator"],
                clean_callable_array_iterator_names=clean_context["callable_array_iterator"],
                clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
                legacy_callable_boundary_names=clean_context["legacy_callable_boundary"],
            )
        if (
            isinstance(stmt, HirRaise)
            and id(stmt) not in zero_cost_try_raise_ids
            and not self._raise_supports_zero_cost_fast_path(
                stmt,
                visiting=visiting,
                current_func=func,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_set_names=clean_context["callable_set"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
                clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
                clean_callable_tuple_iterator_names=clean_context["callable_tuple_iterator"],
                clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
                legacy_callable_boundary_names=clean_context["legacy_callable_boundary"],
            )
        ):
            return False
        if isinstance(stmt, HirDel) and not self._del_stmt_supports_zero_cost_fast_path(stmt):
            return False
        if isinstance(stmt, HirVarDecl):
            return self._local_var_decl_supports_zero_cost_fast_path(
                stmt,
                func,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_set_names=clean_context["callable_set"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_array_names=clean_context["callable_array"],
                clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
                clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
                clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
                clean_callable_array_iterator_names=clean_context["callable_array_iterator"],
                clean_vref_list_iterator_names=clean_context["vref_list_iterator"],
                clean_vref_dict_view_iterator_names=clean_context["vref_dict_view_iterator"],
            )
        if isinstance(stmt, HirAssign) and not self._clean_callable_assignment_preserves_zero_cost_context(
            stmt,
            func,
            clean_context,
        ):
            return False
        return True

    def _clean_callable_assignment_preserves_zero_cost_context(
        self,
        stmt: HirAssign,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not isinstance(stmt.target, HirNameRef):
            return True
        target_name = stmt.target.name
        if target_name not in clean_context["callable"]:
            return True
        target_type = self._canonical_type(self._runtime_callable_assignment_target_type(stmt.target, func))
        if not isinstance(target_type, HirFuncType):
            return True
        return self._expr_is_clean_callable_value_or_storage_element(
            stmt.value,
            clean_callable_names=clean_context["callable"],
            clean_callable_list_names=clean_context["callable_list"],
            clean_callable_dict_names=clean_context["callable_dict"],
            clean_callable_tuple_names=clean_context["callable_tuple"],
            clean_callable_array_names=clean_context["callable_array"],
        )

    def _function_if_supports_zero_cost_fast_path(
        self,
        stmt: HirIf,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not self._function_stmt_expressions_support_zero_cost_fast_path(stmt, func, clean_context):
            return False
        incoming = self._copy_zero_cost_support_clean_context(clean_context)
        fallthrough_contexts: list[dict[str, set[str]]] = []
        branch_bodies = [stmt.then_body, *(body for _cond, body in stmt.elif_clauses)]
        for body in branch_bodies:
            branch_context = self._copy_zero_cost_support_clean_context(incoming)
            if not self._function_body_supports_zero_cost_fast_path(
                body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                branch_context,
            ):
                return False
            if self._function_support_body_can_fallthrough(body):
                fallthrough_contexts.append(branch_context)
        if stmt.else_body:
            else_context = self._copy_zero_cost_support_clean_context(incoming)
            if not self._function_body_supports_zero_cost_fast_path(
                stmt.else_body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                else_context,
            ):
                return False
            if self._function_support_body_can_fallthrough(stmt.else_body):
                fallthrough_contexts.append(else_context)
        else:
            fallthrough_contexts.append(incoming)
        self._merge_zero_cost_support_clean_context(clean_context, fallthrough_contexts)
        return True

    def _function_match_supports_zero_cost_fast_path(
        self,
        stmt: HirMatch,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not self._function_stmt_expressions_support_zero_cost_fast_path(stmt, func, clean_context):
            return False
        incoming = self._copy_zero_cost_support_clean_context(clean_context)
        fallthrough_contexts: list[dict[str, set[str]]] = []
        has_unguarded_wildcard = False
        for case in stmt.cases:
            case_context = self._copy_zero_cost_support_clean_context(incoming)
            self._update_zero_cost_support_context_from_match_case(case, case_context)
            if not self._function_body_supports_zero_cost_fast_path(
                case.body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                case_context,
            ):
                return False
            if self._function_support_body_can_fallthrough(case.body):
                fallthrough_contexts.append(case_context)
            if case.kind == "wildcard" and case.guard is None:
                has_unguarded_wildcard = True
        if not has_unguarded_wildcard:
            fallthrough_contexts.append(incoming)
        self._merge_zero_cost_support_clean_context(clean_context, fallthrough_contexts)
        return True
