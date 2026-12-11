"""Zero-cost analysis for owned containers."""

from __future__ import annotations

from collections.abc import Sequence

__all__: list[str] = ["FunctionOwnedContainerAnalysisMixin"]

from cyc.hir.nodes import (
    HirCall,
    HirDictType,
    HirFor,
    HirFunction,
    HirFuncType,
    HirIf,
    HirListType,
    HirMatch,
    HirNewExpr,
    HirRaise,
    HirSetType,
    HirStatement,
    HirTry,
    HirTypeAlias,
    HirVarDecl,
    HirWhile,
)
from cyc.mir.function_host import FunctionLoweringHost


class FunctionOwnedContainerAnalysisMixin:
    """Encapsulates MIR lowering behavior related to zero_cost_support."""

    def _function_allows_owned_runtime_container_fast_path(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        return self._function_allows_owned_runtime_container_fast_path_closure(
            func, set()
        )

    def _function_allows_owned_runtime_container_fast_path_closure(
        self: FunctionLoweringHost,
        func: HirFunction,
        visiting: set[int],
    ) -> bool:
        if id(func) in visiting:
            return True
        visiting.add(id(func))
        try:
            return self._function_allows_owned_runtime_container_fast_path_body(
                func, visiting
            )
        finally:
            visiting.remove(id(func))

    def _function_allows_owned_runtime_container_fast_path_body(
        self: FunctionLoweringHost,
        func: HirFunction,
        visiting: set[int],
    ) -> bool:
        if not self._function_signature_supports_no_unwind_container_fast_path(func):
            return False
        clean_context = self._zero_cost_support_clean_context_from_function(func)
        return self._owned_runtime_container_body_allows_fast_path(
            func.body, func, visiting, clean_context
        )

    def _owned_runtime_container_body_allows_fast_path(
        self: FunctionLoweringHost,
        body: Sequence[HirStatement],
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        for stmt in body:
            if not self._owned_runtime_container_stmt_allows_fast_path(
                stmt, func, visiting, clean_context
            ):
                return False
            if not self._function_support_stmt_can_fallthrough(stmt):
                return True
        return True

    def _owned_runtime_container_stmt_allows_fast_path(
        self: FunctionLoweringHost,
        stmt: HirStatement,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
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
                clean_callable_list_iterator_names=clean_context[
                    "callable_list_iterator"
                ],
                clean_callable_tuple_iterator_names=clean_context[
                    "callable_tuple_iterator"
                ],
                clean_callable_dict_view_iterator_names=clean_context[
                    "callable_dict_view_iterator"
                ],
            )
        if isinstance(stmt, HirRaise):
            return self._raise_supports_zero_cost_fast_path(stmt, visiting)
        if isinstance(stmt, HirIf):
            return self._owned_runtime_container_if_allows_fast_path(
                stmt, func, visiting, clean_context
            )
        if isinstance(stmt, HirMatch):
            return self._owned_runtime_container_match_allows_fast_path(
                stmt, func, visiting, clean_context
            )
        if isinstance(stmt, HirWhile):
            if not self._owned_runtime_container_stmt_expressions_allow_fast_path(
                stmt, func, visiting, clean_context
            ):
                return False
            body_context = self._copy_zero_cost_support_clean_context(clean_context)
            return self._owned_runtime_container_body_allows_fast_path(
                stmt.body, func, visiting, body_context
            )
        if isinstance(stmt, HirFor):
            if not self._owned_runtime_container_stmt_expressions_allow_fast_path(
                stmt, func, visiting, clean_context
            ):
                return False
            body_context = self._copy_zero_cost_support_clean_context(clean_context)
            self._update_zero_cost_support_context_from_for_targets(stmt, body_context)
            return self._owned_runtime_container_body_allows_fast_path(
                stmt.body, func, visiting, body_context
            )
        if isinstance(stmt, (HirFunction, HirTypeAlias)):
            return True
        if isinstance(
            stmt, HirVarDecl
        ) and not self._owned_runtime_container_var_decl_allows_fast_path(
            stmt,
            func,
            clean_context,
        ):
            return False
        self._update_zero_cost_support_context_from_linear_stmt(
            stmt, func, clean_context
        )
        return self._owned_runtime_container_stmt_expressions_allow_fast_path(
            stmt, func, visiting, clean_context
        )

    def _owned_runtime_container_if_allows_fast_path(
        self: FunctionLoweringHost,
        stmt: HirIf,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not self._owned_runtime_container_stmt_expressions_allow_fast_path(
            stmt, func, visiting, clean_context
        ):
            return False
        incoming = self._copy_zero_cost_support_clean_context(clean_context)
        fallthrough_contexts: list[dict[str, set[str]]] = []
        branch_bodies = [stmt.then_body, *(body for _cond, body in stmt.elif_clauses)]
        for body in branch_bodies:
            branch_context = self._copy_zero_cost_support_clean_context(incoming)
            if not self._owned_runtime_container_body_allows_fast_path(
                body, func, visiting, branch_context
            ):
                return False
            if self._function_support_body_can_fallthrough(body):
                fallthrough_contexts.append(branch_context)
        if stmt.else_body:
            else_context = self._copy_zero_cost_support_clean_context(incoming)
            if not self._owned_runtime_container_body_allows_fast_path(
                stmt.else_body, func, visiting, else_context
            ):
                return False
            if self._function_support_body_can_fallthrough(stmt.else_body):
                fallthrough_contexts.append(else_context)
        else:
            fallthrough_contexts.append(incoming)
        self._merge_zero_cost_support_clean_context(clean_context, fallthrough_contexts)
        return True

    def _owned_runtime_container_match_allows_fast_path(
        self: FunctionLoweringHost,
        stmt: HirMatch,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not self._owned_runtime_container_stmt_expressions_allow_fast_path(
            stmt, func, visiting, clean_context
        ):
            return False
        incoming = self._copy_zero_cost_support_clean_context(clean_context)
        fallthrough_contexts: list[dict[str, set[str]]] = []
        has_unguarded_wildcard = False
        for case in stmt.cases:
            case_context = self._copy_zero_cost_support_clean_context(incoming)
            if not self._owned_runtime_container_body_allows_fast_path(
                case.body, func, visiting, case_context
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

    def _owned_runtime_container_var_decl_allows_fast_path(
        self: FunctionLoweringHost,
        stmt: HirVarDecl,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> bool:
        _ = func
        typ = stmt.type_annotation or stmt.resolved_type
        canonical_type = self._canonical_type(typ)
        if (
            isinstance(canonical_type, (HirListType, HirDictType, HirSetType))
            and self._type_contains_explicit_dynamic_exception_abi(canonical_type)
            and not self._list_decl_uses_clean_callable_storage(
                stmt,
                clean_context["callable"],
                clean_context["callable_list"],
                clean_context["callable_tuple"],
            )
            and not self._dict_decl_uses_clean_callable_storage(
                stmt,
                clean_context["callable"],
                clean_list_names=clean_context["callable_list"],
                clean_dict_names=clean_context["callable_dict"],
                clean_tuple_names=clean_context["callable_tuple"],
            )
            and not self._set_decl_uses_clean_callable_storage(
                stmt,
                clean_context["callable"],
                clean_context["callable_set"],
            )
            and not self._type_is_top_level_vref_list(canonical_type)
            and not self._type_is_top_level_vref_dict_value(canonical_type)
            and not self._type_is_clean_vref_storage_container(canonical_type)
        ):
            return False
        if isinstance(canonical_type, (HirListType, HirDictType, HirSetType)):
            if self._type_is_top_level_callable_list(canonical_type):
                return self._list_decl_uses_clean_callable_storage(
                    stmt,
                    clean_context["callable"],
                    clean_context["callable_list"],
                    clean_context["callable_tuple"],
                )
            if self._type_is_top_level_callable_dict_value(canonical_type):
                return self._dict_decl_uses_clean_callable_storage(
                    stmt,
                    clean_context["callable"],
                    clean_list_names=clean_context["callable_list"],
                    clean_dict_names=clean_context["callable_dict"],
                    clean_tuple_names=clean_context["callable_tuple"],
                )
            if self._type_is_top_level_callable_set(canonical_type):
                return self._set_decl_uses_clean_callable_storage(
                    stmt,
                    clean_context["callable"],
                    clean_context["callable_set"],
                )
            return True
        if self._type_supports_zero_cost_fast_path(typ):
            return True
        if self._tuple_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_context["callable_tuple"],
        ):
            return True
        if self._dict_view_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_dict"],
            clean_context["callable_dict_view_iterator"],
        ):
            return True
        if self._list_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_list"],
            clean_context["callable_list_iterator"],
            clean_context["callable_dict"],
            clean_context["callable_tuple"],
        ):
            return True
        if self._list_iterator_decl_uses_clean_vref_storage(
            stmt, clean_context["vref_list_iterator"]
        ):
            return True
        if self._dict_view_iterator_decl_uses_clean_vref_storage(
            stmt, clean_context["vref_dict_view_iterator"]
        ):
            return True
        return isinstance(
            canonical_type, HirFuncType
        ) and self._expr_is_clean_callable_value_or_storage_element(
            stmt.initializer,
            clean_callable_names=clean_context["callable"],
            clean_callable_list_names=clean_context["callable_list"],
            clean_callable_dict_names=clean_context["callable_dict"],
            clean_callable_tuple_names=clean_context["callable_tuple"],
            clean_callable_array_names=clean_context["callable_array"],
        )

    def _owned_runtime_container_stmt_expressions_allow_fast_path(
        self: FunctionLoweringHost,
        stmt: HirStatement,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        for expr in self._stmt_expressions(stmt):
            if self._expr_uses_dynamic_exception_abi_call(
                expr,
                current_func=func,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_set_names=clean_context["callable_set"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_list_iterator_names=clean_context[
                    "callable_list_iterator"
                ],
                clean_callable_tuple_iterator_names=clean_context[
                    "callable_tuple_iterator"
                ],
                clean_callable_dict_view_iterator_names=clean_context[
                    "callable_dict_view_iterator"
                ],
                legacy_callable_boundary_names=clean_context[
                    "legacy_callable_boundary"
                ],
                allow_clean_vref_dispatch=True,
            ):
                return False
            for node in self._walk_expressions(expr):
                if isinstance(node, HirNewExpr):
                    elem_ctor = node.resolved_element_constructor
                    if (
                        isinstance(elem_ctor, HirFunction)
                        and elem_ctor is not func
                        and not self._function_allows_owned_runtime_container_fast_path_closure(
                            elem_ctor, visiting
                        )
                    ):
                        return False
                if isinstance(node, HirCall):
                    if self._vref_dynamic_call_can_use_clean_abi(node):
                        continue
                    for resolved in self._call_target_functions(node):
                        if (
                            resolved is not func
                            and not self._function_allows_owned_runtime_container_fast_path_closure(
                                resolved, visiting
                            )
                        ):
                            return False
        return True
