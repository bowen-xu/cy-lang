"""Function callable return-value analysis."""

from __future__ import annotations

__all__: list[str] = ["FunctionCallableReturnAnalysisMixin"]

from cyc.hir.nodes import (
    HirAssign,
    HirFunction,
    HirFuncType,
    HirNameRef,
    HirNewExpr,
    HirRefType,
    HirReturn,
    HirVarDecl,
)
from cyc.mir.function_host import FunctionLoweringHost


class FunctionCallableReturnAnalysisMixin:
    """Encapsulate MIR lowering behavior related to callable_storage_analysis."""

    def _collect_legacy_callable_storage_target_names_from_new(
        self: FunctionLoweringHost, expr: HirNewExpr, names: set[str]
    ) -> None:
        ctor = (expr).resolved_ctor
        if not isinstance(ctor, HirFunction):
            return
        allow_clean_callable = self._function_supports_zero_cost_fast_path(ctor)
        params = [
            param
            for param in (ctor).params
            if not (param).is_args and not (param).is_kwargs
        ]
        receiver_offset = 1 if params and (params[0]).name == "self" else 0
        supplied_param_indices: set[int] = set()
        for index, arg in enumerate(expr.args):
            param_index = index + receiver_offset
            supplied_param_indices.add(param_index)
            expected = (
                params[param_index].type_annotation
                or (params[param_index]).resolved_type
                if param_index < len(params)
                else None
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                arg,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        kwargs = expr.kwargs or {}
        for name, arg in kwargs.items():
            expected = next(
                (
                    param.type_annotation or (param).resolved_type
                    for param in params
                    if param.name == name
                ),
                None,
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                arg,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        for param_index, param in enumerate(params):
            if param_index < receiver_offset:
                continue
            if param_index in supplied_param_indices or param.name in kwargs:
                continue
            if param.default is None:
                continue
            expected = param.type_annotation or (param).resolved_type
            self._collect_legacy_callable_storage_target_names_from_expr(
                param.default,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )

    def _callable_target_can_use_clean_abi(
        self: FunctionLoweringHost, target: HirFunction | None
    ) -> bool:
        if not isinstance(target, HirFunction):
            return False
        if (self)._force_legacy_callable_value_stack:
            return False
        return self._captured_values_support_zero_cost_fast_path(
            target, allow_by_ref=True
        )

    def _captured_values_support_zero_cost_fast_path(
        self: FunctionLoweringHost,
        func: HirFunction,
        *,
        allow_by_ref: bool = False,
    ) -> bool:
        by_ref_ids = {id(captured) for captured in (func).captured_by_ref}
        if by_ref_ids and not allow_by_ref:
            return False
        for captured in (func).captured_vars or []:
            captured_type = captured.type_annotation or (captured).resolved_type
            if captured_type is None:
                return False
            if id(captured) in by_ref_ids:
                captured_type = HirRefType(inner=captured_type)
            if self._type_can_use_clean_callable_storage_context(captured_type):
                continue
            if not self._type_supports_zero_cost_fast_path(captured_type):
                return False
        return True

    def _function_returns_clean_callable_value(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        if not isinstance(func.return_type, HirFuncType):
            return False
        if (
            func.provenance.is_std_prelude
            or func.provenance.origin_module_name == "std"
        ):
            return True
        clean_locals: set[str] = self._clean_callable_param_names(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                decl_type = stmt.type_annotation or (stmt).resolved_type
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(
                        stmt.initializer, clean_locals
                    ):
                        clean_locals.add(stmt.name)
                    else:
                        clean_locals.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = (
                    stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                )
                if (
                    target_name in clean_locals
                    and not self._expr_is_clean_callable_value(stmt.value, clean_locals)
                ):
                    clean_locals.discard(target_name)
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_value(stmt.value, clean_locals):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _function_returns_clean_callable_list_value(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        return_type = self._canonical_type((func).return_type)
        if not self._type_is_top_level_callable_list(return_type):
            return False
        if (
            func.provenance.is_std_prelude
            or func.provenance.origin_module_name == "std"
        ):
            return True
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_list_names: set[str] = self._clean_callable_list_param_names(
            func
        )
        clean_callable_tuple_names: set[str] = self._clean_callable_tuple_param_names(
            func
        )
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                if self._list_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_list_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_list_names.add(stmt.name)
                else:
                    clean_callable_list_names.discard(stmt.name)
                if self._tuple_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_tuple_names.add(stmt.name)
                else:
                    clean_callable_tuple_names.discard(stmt.name)
                decl_type = stmt.type_annotation or (stmt).resolved_type
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(
                        stmt.initializer, clean_callable_names
                    ):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = (
                    stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                )
                if (
                    target_name in clean_callable_names
                    and not self._expr_is_clean_callable_value(
                        stmt.value, clean_callable_names
                    )
                ):
                    clean_callable_names.discard(target_name)
                if (
                    target_name in clean_callable_list_names
                    and not self._expr_is_clean_callable_list_value(
                        stmt.value,
                        clean_callable_names,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                    )
                ):
                    clean_callable_list_names.discard(target_name)
                if (
                    target_name in clean_callable_tuple_names
                    and not self._expr_is_clean_callable_tuple_value(
                        stmt.value,
                        clean_callable_names,
                        clean_callable_tuple_names,
                    )
                ):
                    clean_callable_tuple_names.discard(target_name)
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_list_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_list_names,
                    clean_callable_tuple_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _function_returns_clean_callable_dict_value(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        return_type = self._canonical_type((func).return_type)
        if not self._type_is_top_level_callable_dict_value(return_type):
            return False
        if (
            func.provenance.is_std_prelude
            or func.provenance.origin_module_name == "std"
        ):
            return True
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_list_names: set[str] = self._clean_callable_list_param_names(
            func
        )
        clean_callable_dict_names: set[str] = self._clean_callable_dict_param_names(
            func
        )
        clean_callable_tuple_names: set[str] = self._clean_callable_tuple_param_names(
            func
        )
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                if self._dict_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_list_names=clean_callable_list_names,
                    clean_dict_names=clean_callable_dict_names,
                    clean_tuple_names=clean_callable_tuple_names,
                ):
                    clean_callable_dict_names.add(stmt.name)
                else:
                    clean_callable_dict_names.discard(stmt.name)
                if self._tuple_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_tuple_names.add(stmt.name)
                else:
                    clean_callable_tuple_names.discard(stmt.name)
                decl_type = stmt.type_annotation or (stmt).resolved_type
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(
                        stmt.initializer, clean_callable_names
                    ):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = (
                    stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                )
                if (
                    target_name in clean_callable_names
                    and not self._expr_is_clean_callable_value(
                        stmt.value, clean_callable_names
                    )
                ):
                    clean_callable_names.discard(target_name)
                if (
                    target_name in clean_callable_dict_names
                    and not self._expr_is_clean_callable_dict_value(
                        stmt.value,
                        clean_callable_names,
                        clean_callable_dict_names,
                        clean_callable_tuple_names,
                        clean_callable_list_names,
                    )
                ):
                    clean_callable_dict_names.discard(target_name)
                if (
                    target_name in clean_callable_tuple_names
                    and not self._expr_is_clean_callable_tuple_value(
                        stmt.value,
                        clean_callable_names,
                        clean_callable_tuple_names,
                    )
                ):
                    clean_callable_tuple_names.discard(target_name)
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_dict_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_dict_names,
                    clean_callable_tuple_names,
                    clean_callable_list_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _function_returns_clean_callable_set_value(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        return_type = self._canonical_type((func).return_type)
        if not self._type_is_top_level_callable_set(return_type):
            return False
        if (
            func.provenance.is_std_prelude
            or func.provenance.origin_module_name == "std"
        ):
            return True
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_set_names: set[str] = self._clean_callable_set_param_names(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                if self._set_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_set_names,
                ):
                    clean_callable_set_names.add(stmt.name)
                else:
                    clean_callable_set_names.discard(stmt.name)
                decl_type = stmt.type_annotation or (stmt).resolved_type
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(
                        stmt.initializer, clean_callable_names
                    ):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = (
                    stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                )
                if (
                    target_name in clean_callable_names
                    and not self._expr_is_clean_callable_value(
                        stmt.value, clean_callable_names
                    )
                ):
                    clean_callable_names.discard(target_name)
                if (
                    target_name in clean_callable_set_names
                    and not self._expr_is_clean_callable_set_value(
                        stmt.value,
                        clean_callable_names,
                        clean_callable_set_names,
                    )
                ):
                    clean_callable_set_names.discard(target_name)
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_set_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_set_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)
