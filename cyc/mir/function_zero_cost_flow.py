"""Function zero-cost dataflow analysis."""

from __future__ import annotations

from collections.abc import Sequence

__all__: list[str] = ["FunctionZeroCostFlowMixin"]

from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirBreak,
    HirContinue,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirIf,
    HirListType,
    HirMatch,
    HirNameRef,
    HirRaise,
    HirReturn,
    HirSetType,
    HirStatement,
    HirTry,
    HirTupleType,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.type_identity import std_container_legacy_type_view
from cyc.mir.function_host import FunctionLoweringHost


class FunctionZeroCostFlowMixin:
    """Encapsulate MIR lowering behavior related to zero_cost_support."""

    def _update_zero_cost_support_context_from_var_decl(
        self: FunctionLoweringHost,
        stmt: HirVarDecl,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> None:
        decl_type = stmt.type_annotation or (stmt).resolved_type
        if self._list_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_list_names=clean_context["callable_list"],
            clean_tuple_names=clean_context["callable_tuple"],
            clean_dict_names=clean_context["callable_dict"],
        ):
            clean_context["callable_list"].add(stmt.name)
        else:
            clean_context["callable_list"].discard(stmt.name)
        if self._dict_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_list_names=clean_context["callable_list"],
            clean_dict_names=clean_context["callable_dict"],
            clean_tuple_names=clean_context["callable_tuple"],
        ):
            clean_context["callable_dict"].add(stmt.name)
        else:
            clean_context["callable_dict"].discard(stmt.name)
        if self._set_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_context["callable_set"],
        ):
            clean_context["callable_set"].add(stmt.name)
        else:
            clean_context["callable_set"].discard(stmt.name)
        if self._tuple_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_context["callable_tuple"],
            clean_list_names=clean_context["callable_list"],
            clean_dict_names=clean_context["callable_dict"],
        ):
            clean_context["callable_tuple"].add(stmt.name)
        else:
            clean_context["callable_tuple"].discard(stmt.name)
        if self._array_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_context["callable_array"],
        ):
            clean_context["callable_array"].add(stmt.name)
        else:
            clean_context["callable_array"].discard(stmt.name)
        if self._tuple_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_tuple"],
            clean_context["callable_tuple_iterator"],
        ):
            clean_context["callable_tuple_iterator"].add(stmt.name)
        else:
            clean_context["callable_tuple_iterator"].discard(stmt.name)
        if self._array_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_array"],
            clean_context["callable_array_iterator"],
        ):
            clean_context["callable_array_iterator"].add(stmt.name)
        else:
            clean_context["callable_array_iterator"].discard(stmt.name)
        if self._list_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_list"],
            clean_context["callable_list_iterator"],
            clean_context["callable_dict"],
            clean_context["callable_tuple"],
        ):
            clean_context["callable_list_iterator"].add(stmt.name)
        else:
            clean_context["callable_list_iterator"].discard(stmt.name)
        if self._set_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_set"],
            clean_context["callable_set_iterator"],
        ):
            clean_context["callable_set_iterator"].add(stmt.name)
        else:
            clean_context["callable_set_iterator"].discard(stmt.name)
        if self._dict_view_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_dict"],
            clean_context["callable_dict_view_iterator"],
        ):
            clean_context["callable_dict_view_iterator"].add(stmt.name)
        else:
            clean_context["callable_dict_view_iterator"].discard(stmt.name)
        if self._list_iterator_decl_uses_clean_vref_storage(
            stmt, clean_context["vref_list_iterator"]
        ):
            clean_context["vref_list_iterator"].add(stmt.name)
        else:
            clean_context["vref_list_iterator"].discard(stmt.name)
        if self._dict_view_iterator_decl_uses_clean_vref_storage(
            stmt, clean_context["vref_dict_view_iterator"]
        ):
            clean_context["vref_dict_view_iterator"].add(stmt.name)
        else:
            clean_context["vref_dict_view_iterator"].discard(stmt.name)
        if isinstance(self._canonical_type(decl_type), HirFuncType):
            force_legacy_callable_storage = (
                self._callable_decl_has_later_legacy_redefinition(stmt, func)
            )
            initializer_is_clean_callable = (
                self._expr_is_clean_callable_value_or_storage_element(
                    stmt.initializer,
                    clean_callable_names=clean_context["callable"],
                    clean_callable_list_names=clean_context["callable_list"],
                    clean_callable_dict_names=clean_context["callable_dict"],
                    clean_callable_tuple_names=clean_context["callable_tuple"],
                    clean_callable_array_names=clean_context["callable_array"],
                )
            )
            initializer_alias_target = stmt.function_alias_target
            initializer_is_clean_callable = initializer_is_clean_callable or (
                isinstance(initializer_alias_target, HirFunction)
                and self._callable_target_can_use_clean_abi(initializer_alias_target)
            )
            initializer_is_legacy_boundary = (
                self._expr_is_legacy_callable_boundary_source(stmt.initializer)
            )
            if not force_legacy_callable_storage and initializer_is_clean_callable:
                clean_context["callable"].add(stmt.name)
            else:
                clean_context["callable"].discard(stmt.name)
            if initializer_is_legacy_boundary or (
                force_legacy_callable_storage and initializer_is_clean_callable
            ):
                clean_context["legacy_callable_boundary"].add(stmt.name)
            else:
                clean_context["legacy_callable_boundary"].discard(stmt.name)

    def _update_zero_cost_support_context_from_assign(
        self: FunctionLoweringHost,
        stmt: HirAssign,
        clean_context: dict[str, set[str]],
    ) -> None:
        target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
        target_type = (
            self._canonical_type(
                self._runtime_callable_assignment_target_type(stmt.target, None)
            )
            if target_name
            else None
        )
        if target_name and isinstance(target_type, HirFuncType):
            if self._expr_is_clean_callable_value_or_storage_element(
                stmt.value,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_array_names=clean_context["callable_array"],
            ):
                clean_context["callable"].add(target_name)
            else:
                clean_context["callable"].discard(target_name)
            if self._expr_is_legacy_callable_boundary_source(stmt.value):
                clean_context["legacy_callable_boundary"].add(target_name)
            else:
                clean_context["legacy_callable_boundary"].discard(target_name)
        target_view = std_container_legacy_type_view(target_type, self._classes)
        if target_name and isinstance(target_view, HirListType):
            if self._expr_is_clean_callable_list_value(
                stmt.value,
                clean_context["callable"],
                clean_context["callable_list"],
                clean_context["callable_tuple"],
                clean_context["callable_dict"],
            ):
                clean_context["callable_list"].add(target_name)
            else:
                clean_context["callable_list"].discard(target_name)
        if target_name and isinstance(target_view, HirDictType):
            if self._expr_is_clean_callable_dict_value(
                stmt.value,
                clean_context["callable"],
                clean_context["callable_dict"],
                clean_context["callable_tuple"],
                clean_context["callable_list"],
            ):
                clean_context["callable_dict"].add(target_name)
            else:
                clean_context["callable_dict"].discard(target_name)
        if target_name and isinstance(target_view, HirSetType):
            if self._expr_is_clean_callable_set_value(
                stmt.value,
                clean_context["callable"],
                clean_context["callable_set"],
            ):
                clean_context["callable_set"].add(target_name)
            else:
                clean_context["callable_set"].discard(target_name)
        if target_name and isinstance(target_type, HirTupleType):
            if self._expr_is_clean_callable_tuple_value(
                stmt.value,
                clean_context["callable"],
                clean_context["callable_tuple"],
                clean_list_names=clean_context["callable_list"],
                clean_dict_names=clean_context["callable_dict"],
            ):
                clean_context["callable_tuple"].add(target_name)
            else:
                clean_context["callable_tuple"].discard(target_name)
        if target_name and isinstance(target_type, HirArrayType):
            if self._expr_is_clean_callable_array_value(
                stmt.value,
                clean_context["callable"],
                clean_context["callable_array"],
            ):
                clean_context["callable_array"].add(target_name)
            else:
                clean_context["callable_array"].discard(target_name)
        if target_name and self._is_tuple_iterator_type(target_type):
            if self._expr_is_clean_callable_tuple_iterator_value(
                stmt.value,
                clean_context["callable_tuple"],
                clean_context["callable_tuple_iterator"],
            ):
                clean_context["callable_tuple_iterator"].add(target_name)
            else:
                clean_context["callable_tuple_iterator"].discard(target_name)
        if target_name and self._is_array_iterator_type(target_type):
            if self._expr_is_clean_callable_array_iterator_value(
                stmt.value,
                clean_context["callable_array"],
                clean_context["callable_array_iterator"],
            ):
                clean_context["callable_array_iterator"].add(target_name)
            else:
                clean_context["callable_array_iterator"].discard(target_name)
        if target_name and self._is_list_iterator_type(target_type):
            if self._expr_is_clean_callable_list_iterator_value(
                stmt.value,
                clean_context["callable_list"],
                clean_context["callable_list_iterator"],
                clean_context["callable_dict"],
                clean_context["callable_tuple"],
            ):
                clean_context["callable_list_iterator"].add(target_name)
            else:
                clean_context["callable_list_iterator"].discard(target_name)
        if target_name and self._is_set_iterator_type(target_type):
            if self._expr_is_clean_callable_set_iterator_value(
                stmt.value,
                clean_context["callable_set"],
                clean_context["callable_set_iterator"],
            ):
                clean_context["callable_set_iterator"].add(target_name)
            else:
                clean_context["callable_set_iterator"].discard(target_name)
        if target_name and self._is_dict_view_iterator_type(target_type):
            if self._expr_is_clean_callable_dict_view_iterator_value(
                stmt.value,
                clean_context["callable_dict"],
                clean_context["callable_dict_view_iterator"],
            ):
                clean_context["callable_dict_view_iterator"].add(target_name)
            else:
                clean_context["callable_dict_view_iterator"].discard(target_name)
        if target_name in clean_context[
            "vref_list_iterator"
        ] and not self._expr_is_clean_vref_list_iterator_value(
            stmt.value,
            clean_context["vref_list_iterator"],
        ):
            clean_context["vref_list_iterator"].discard(target_name)
        if target_name in clean_context[
            "vref_dict_view_iterator"
        ] and not self._expr_is_clean_vref_dict_view_iterator_value(
            stmt.value,
            clean_context["vref_dict_view_iterator"],
        ):
            clean_context["vref_dict_view_iterator"].discard(target_name)

    def _function_support_body_can_fallthrough(
        self: FunctionLoweringHost,
        body: Sequence[HirStatement],
    ) -> bool:
        for stmt in body:
            if not self._function_support_stmt_can_fallthrough(stmt):
                return False
        return True

    def _function_support_stmt_can_fallthrough(
        self: FunctionLoweringHost,
        stmt: HirStatement,
    ) -> bool:
        if isinstance(stmt, (HirReturn, HirRaise, HirBreak, HirContinue)):
            return False
        if isinstance(stmt, HirIf):
            branch_bodies = [
                stmt.then_body,
                *(body for _cond, body in stmt.elif_clauses),
            ]
            if not stmt.else_body:
                return True
            return any(
                self._function_support_body_can_fallthrough(body)
                for body in [*branch_bodies, stmt.else_body]
            )
        if isinstance(stmt, HirMatch):
            if any(
                case.kind == "wildcard" and case.guard is None for case in stmt.cases
            ):
                return any(
                    self._function_support_body_can_fallthrough(case.body)
                    for case in stmt.cases
                )
            return True
        if isinstance(stmt, HirWhile):
            return True
        if isinstance(stmt, HirTry):
            return not (
                stmt.finally_body
                and not self._function_support_body_can_fallthrough(stmt.finally_body)
            )
        return True
