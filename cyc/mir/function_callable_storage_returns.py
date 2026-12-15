"""Return-boundary analysis for function callable storage."""

from __future__ import annotations

__all__: list[str] = ["FunctionCallableStorageReturnMixin"]

from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirNameRef,
    HirRefExpr,
    HirRefType,
    HirReturn,
    HirType,
    HirVarDecl,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.function_host import FunctionLoweringHost


class FunctionCallableStorageReturnMixin:
    """Encapsulate MIR lowering behavior related to callable_storage_analysis."""

    def _function_returns_clean_callable_array_value(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        return_type = self._canonical_type((func).return_type)
        if not self._type_is_top_level_callable_array(return_type):
            return False
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_array_names: set[str] = self._clean_callable_array_param_names(
            func
        )
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                if self._array_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_array_names,
                ):
                    clean_callable_array_names.add(stmt.name)
                else:
                    clean_callable_array_names.discard(stmt.name)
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
                    target_name in clean_callable_array_names
                    and not self._expr_is_clean_callable_array_value(
                        stmt.value,
                        clean_callable_names,
                        clean_callable_array_names,
                    )
                ):
                    clean_callable_array_names.discard(target_name)
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_array_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_array_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _function_returns_clean_callable_tuple_value(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        if not self._type_is_top_level_callable_tuple((func).return_type):
            return False
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_tuple_names: set[str] = self._clean_callable_tuple_param_names(
            func
        )
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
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
                if not self._expr_is_clean_callable_tuple_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _function_returns_clean_callable_storage_value(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        return_type = self._canonical_type((func).return_type)
        expected = self._callable_storage_abi_for_clean_signature(return_type)
        if expected is None or (expected).kind in {"callable", "ref"}:
            return False
        if (
            func.provenance.is_std_prelude
            or func.provenance.origin_module_name == "std"
        ):
            return True
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_storage_names = self._clean_callable_storage_param_names_by_abi(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                decl_type = self._canonical_type(
                    stmt.type_annotation or (stmt).resolved_type
                )
                if decl_type is None:
                    _ = clean_storage_names.pop(stmt.name, None)
                    clean_callable_names.discard(stmt.name)
                    continue
                decl_abi = self._callable_storage_abi_for_clean_signature(decl_type)
                if (
                    decl_abi is not None
                    and (decl_abi).kind not in {"callable", "ref"}
                    and self._expr_is_clean_callable_storage_value(
                        stmt.initializer,
                        decl_type,
                        decl_abi,
                        clean_storage_names,
                        clean_callable_names,
                    )
                ):
                    clean_storage_names[stmt.name] = decl_abi.describe()
                else:
                    _ = clean_storage_names.pop(stmt.name, None)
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
                if target_name in clean_storage_names:
                    target_type = self._canonical_type((stmt.target).resolved_type)
                    if target_type is None:
                        _ = clean_storage_names.pop(target_name, None)
                        continue
                    target_abi = self._callable_storage_abi_for_clean_signature(
                        target_type
                    )
                    target_desc = (
                        target_abi.describe()
                        if target_abi is not None
                        else clean_storage_names[target_name]
                    )
                    if not self._expr_is_clean_callable_storage_value(
                        stmt.value,
                        target_type,
                        target_abi,
                        clean_storage_names,
                        clean_callable_names,
                    ):
                        _ = clean_storage_names.pop(target_name, None)
                    else:
                        clean_storage_names[target_name] = target_desc
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if return_type is None:
                    return False
                if not self._expr_is_clean_callable_storage_value(
                    stmt.value,
                    return_type,
                    expected,
                    clean_storage_names,
                    clean_callable_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _clean_callable_storage_param_names_by_abi(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> dict[str, str]:
        if not isinstance(func, HirFunction):
            return {}
        names: dict[str, str] = {}
        for param in (func).params:
            typ = self._canonical_type(param.type_annotation or (param).resolved_type)
            abi = self._callable_storage_abi_for_clean_signature(typ)
            if abi is not None and (abi).kind not in {"callable", "ref"}:
                names[param.name] = abi.describe()
        return names

    def _expr_is_clean_callable_storage_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        typ: HirType,
        expected: CallableStorageAbi | None,
        clean_storage_names: dict[str, str],
        clean_callable_names: set[str] | None = None,
    ) -> bool:
        if expected is None:
            return False
        if isinstance(expr, HirNameRef):
            return clean_storage_names.get(expr.name) == expected.describe()
        if isinstance(expr, HirCall):
            return self._call_returns_clean_callable_storage_matching(expr, expected)
        return self._expr_matches_clean_callable_storage(
            expr,
            typ,
            expected,
            clean_callable_names,
        )

    def _call_returns_clean_callable_storage_matching(
        self: FunctionLoweringHost,
        expr: HirCall,
        expected: CallableStorageAbi | None,
    ) -> bool:
        if expected is None or self._call_has_runtime_kwargs_unpack(expr):
            return False
        if self._vref_dynamic_call_can_use_clean_abi(expr):
            result_abi = self._callable_storage_abi_for_clean_signature(
                (expr).resolved_type
            )
            if result_abi is not None and result_abi.describe() == expected.describe():
                return True
        targets = self._clean_callable_storage_return_targets(expr)
        return bool(targets) and all(
            self._function_returns_clean_callable_storage_value(target)
            and (
                (
                    target_abi := self._callable_storage_abi_for_clean_signature(
                        (target).return_type
                    )
                )
                is not None
            )
            and target_abi.describe() == expected.describe()
            for target in targets
        )

    def _clean_callable_storage_return_targets(
        self: FunctionLoweringHost, expr: HirCall
    ) -> list[HirFunction]:
        vref_targets = self._vref_dynamic_call_actual_methods(expr)
        if vref_targets:
            return vref_targets
        return self._call_target_functions(expr)

    def _function_returns_clean_ref_callable_storage_value(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        return_type = self._canonical_type((func).return_type)
        if not isinstance(return_type, (HirRefType, HirCrefType)):
            return False
        if self._callable_storage_abi_for_clean_signature(return_type.inner) is None:
            return False
        if (
            func.provenance.is_std_prelude
            or func.provenance.origin_module_name == "std"
        ):
            return True
        clean_ref_names = self._clean_ref_callable_storage_param_names(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirReturn):
                saw_return = True
                if not self._expr_is_clean_ref_callable_storage_value(
                    stmt.value, clean_ref_names
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _clean_callable_return_layout_has_verified_exits(
        self: FunctionLoweringHost, func: HirFunction, saw_return: bool
    ) -> bool:
        return saw_return or not self._function_support_body_can_fallthrough(
            (func).body
        )

    def _clean_ref_callable_storage_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        names: set[str] = set()
        for param in (func).params:
            typ = self._canonical_type(param.type_annotation or (param).resolved_type)
            if (
                isinstance(typ, (HirRefType, HirCrefType))
                and self._callable_storage_abi_for_clean_signature(typ.inner)
                is not None
            ):
                names.add(param.name)
        return names

    def _expr_is_clean_ref_callable_storage_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_ref_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_ref_names or set())
        if isinstance(expr, HirAttr):
            attr_type = self._canonical_type(
                self._class_field_type_for_attr(expr) or (expr).resolved_type
            )
            if (
                isinstance(attr_type, (HirRefType, HirCrefType))
                and self._callable_storage_abi_for_clean_signature(attr_type.inner)
                is not None
            ):
                return (
                    self._class_field_clean_callable_storage_abi(
                        self._class_hint_for_expr(expr.obj),
                        expr.name,
                        attr_type,
                    )
                    is not None
                )
        if isinstance(expr, HirCall):
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            vref_targets = self._vref_dynamic_call_actual_methods(expr)
            if vref_targets:
                return all(
                    self._function_returns_clean_ref_callable_storage_value(target)
                    for target in vref_targets
                )
            targets = self._call_target_functions(expr)
            return bool(targets) and all(
                self._function_returns_clean_ref_callable_storage_value(target)
                for target in targets
            )
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            ref_type = self._canonical_type((expr).resolved_type)
            if not isinstance(ref_type, (HirRefType, HirCrefType)):
                return False
            inner_abi = self._callable_storage_abi_for_clean_signature(ref_type.inner)
            if inner_abi is None:
                return False
            return self._expr_matches_clean_callable_storage(
                expr.target, ref_type.inner, inner_abi, None
            )
        return False

    def _expr_is_clean_callable_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
    ) -> bool:
        if expr is None:
            return False
        if self._expr_is_clean_ref_callable_deref(expr):
            return True
        if isinstance(expr, HirCrefLoadExpr):
            result_type = self._canonical_type((expr).resolved_type)
            return isinstance(
                result_type, HirFuncType
            ) and self._expr_is_clean_ref_callable_storage_source(expr.source)
        target = expr.function_value_target
        if isinstance(target, HirFunction) and self._callable_target_can_use_clean_abi(
            target
        ):
            return True
        if isinstance(expr, HirNameRef):
            if clean_locals is not None and expr.name in clean_locals:
                return True
            target = (
                expr.resolved_def
                if isinstance(expr.resolved_def, HirFunction)
                else None
            )
            if self._callable_target_can_use_clean_abi(target):
                return True
            if isinstance(expr.resolved_def, HirVarDecl):
                target = expr.resolved_def.function_alias_target
                return isinstance(
                    target, HirFunction
                ) and self._callable_target_can_use_clean_abi(target)
        if isinstance(expr, HirAttr):
            return self._class_field_uses_clean_callable_storage(
                self._class_hint_for_expr(expr.obj),
                expr.name,
                self._class_field_type_for_attr(expr) or (expr).resolved_type,
            )
        if isinstance(expr, HirCall):
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            if isinstance(
                self._canonical_type((expr).resolved_type), HirFuncType
            ) and self._vref_dynamic_call_can_use_clean_abi(expr):
                return True
            targets = self._call_target_functions(expr)
            return bool(targets) and all(
                self._function_returns_clean_callable_value(resolved)
                for resolved in targets
            )
        return False
