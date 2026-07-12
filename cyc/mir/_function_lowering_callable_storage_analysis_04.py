"""Function lowering 的 callable_storage_analysis 职责分片 4。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirAssign,
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirNameRef,
    HirRefExpr,
    HirRefType,
    HirReturn,
    HirType,
    HirVarDecl,
)

class _FunctionLoweringCallableStorageAnalysis04:
    """封装 callable_storage_analysis 相关的 MIR lowering 行为。"""

    def _function_returns_clean_callable_array_value(self, func: HirFunction) -> bool:
        return_type = self._canonical_type(getattr(func, "return_type", None))
        if not self._type_is_top_level_callable_array(return_type):
            return False
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_array_names: set[str] = self._clean_callable_array_param_names(func)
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
                decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(stmt.initializer, clean_callable_names):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                if target_name in clean_callable_names and not self._expr_is_clean_callable_value(stmt.value, clean_callable_names):
                    clean_callable_names.discard(target_name)
                if target_name in clean_callable_array_names and not self._expr_is_clean_callable_array_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_array_names,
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

    def _function_returns_clean_callable_tuple_value(self, func: HirFunction) -> bool:
        if not self._type_is_top_level_callable_tuple(getattr(func, "return_type", None)):
            return False
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_tuple_names: set[str] = self._clean_callable_tuple_param_names(func)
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
                decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(stmt.initializer, clean_callable_names):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                if target_name in clean_callable_names and not self._expr_is_clean_callable_value(stmt.value, clean_callable_names):
                    clean_callable_names.discard(target_name)
                if target_name in clean_callable_tuple_names and not self._expr_is_clean_callable_tuple_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_tuple_names,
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

    def _function_returns_clean_callable_storage_value(self, func: HirFunction) -> bool:
        return_type = self._canonical_type(getattr(func, "return_type", None))
        expected = self._callable_storage_abi_for_clean_signature(return_type)
        if expected is None or getattr(expected, "kind", None) in {"callable", "ref"}:
            return False
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_storage_names = self._clean_callable_storage_param_names_by_abi(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                decl_type = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
                decl_abi = self._callable_storage_abi_for_clean_signature(decl_type)
                if (
                    decl_abi is not None
                    and getattr(decl_abi, "kind", None) not in {"callable", "ref"}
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
                    clean_storage_names.pop(stmt.name, None)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(stmt.initializer, clean_callable_names):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                if target_name in clean_callable_names and not self._expr_is_clean_callable_value(stmt.value, clean_callable_names):
                    clean_callable_names.discard(target_name)
                if target_name in clean_storage_names:
                    target_abi = self._callable_storage_abi_for_clean_signature(getattr(stmt.target, "resolved_type", None))
                    target_desc = target_abi.describe() if target_abi is not None else clean_storage_names[target_name]
                    if not self._expr_is_clean_callable_storage_value(
                        stmt.value,
                        self._canonical_type(getattr(stmt.target, "resolved_type", None)),
                        target_abi,
                        clean_storage_names,
                        clean_callable_names,
                    ):
                        clean_storage_names.pop(target_name, None)
                    else:
                        clean_storage_names[target_name] = target_desc
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_storage_value(
                    stmt.value,
                    return_type,
                    expected,
                    clean_storage_names,
                    clean_callable_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _clean_callable_storage_param_names_by_abi(self, func: HirFunction | None) -> dict[str, str]:
        if not isinstance(func, HirFunction):
            return {}
        names: dict[str, str] = {}
        for param in getattr(func, "params", []):
            typ = self._canonical_type(param.type_annotation or getattr(param, "resolved_type", None))
            abi = self._callable_storage_abi_for_clean_signature(typ)
            if abi is not None and getattr(abi, "kind", None) not in {"callable", "ref"}:
                names[param.name] = abi.describe()
        return names

    def _expr_is_clean_callable_storage_value(
        self,
        expr: HirExpression | None,
        typ: HirType,
        expected,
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

    def _call_returns_clean_callable_storage_matching(self, expr: HirCall, expected) -> bool:
        if expected is None or self._call_has_runtime_kwargs_unpack(expr):
            return False
        if self._vref_dynamic_call_can_use_clean_abi(expr):
            result_abi = self._callable_storage_abi_for_clean_signature(
                getattr(expr, "resolved_type", None)
            )
            if result_abi is not None and result_abi.describe() == expected.describe():
                return True
        targets = self._clean_callable_storage_return_targets(expr)
        return bool(targets) and all(
            self._function_returns_clean_callable_storage_value(target)
            and (
                (target_abi := self._callable_storage_abi_for_clean_signature(getattr(target, "return_type", None)))
                is not None
            )
            and target_abi.describe() == expected.describe()
            for target in targets
        )

    def _clean_callable_storage_return_targets(self, expr: HirCall) -> list[HirFunction]:
        vref_targets = self._vref_dynamic_call_actual_methods(expr)
        if vref_targets:
            return vref_targets
        return self._call_target_functions(expr)

    def _function_returns_clean_ref_callable_storage_value(self, func: HirFunction) -> bool:
        return_type = self._canonical_type(getattr(func, "return_type", None))
        if not isinstance(return_type, (HirRefType, HirCrefType)):
            return False
        if self._callable_storage_abi_for_clean_signature(return_type.inner) is None:
            return False
        clean_ref_names = self._clean_ref_callable_storage_param_names(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirReturn):
                saw_return = True
                if not self._expr_is_clean_ref_callable_storage_value(stmt.value, clean_ref_names):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _clean_callable_return_layout_has_verified_exits(self, func: HirFunction, saw_return: bool) -> bool:
        return saw_return or not self._function_support_body_can_fallthrough(getattr(func, "body", []))

    def _clean_ref_callable_storage_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        names: set[str] = set()
        for param in getattr(func, "params", []):
            typ = self._canonical_type(param.type_annotation or getattr(param, "resolved_type", None))
            if (
                isinstance(typ, (HirRefType, HirCrefType))
                and self._callable_storage_abi_for_clean_signature(typ.inner) is not None
            ):
                names.add(param.name)
        return names

    def _expr_is_clean_ref_callable_storage_value(
        self,
        expr: HirExpression | None,
        clean_ref_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_ref_names or set())
        if isinstance(expr, HirAttr):
            attr_type = self._canonical_type(self._class_field_type_for_attr(expr) or getattr(expr, "resolved_type", None))
            if (
                isinstance(attr_type, (HirRefType, HirCrefType))
                and self._callable_storage_abi_for_clean_signature(attr_type.inner) is not None
            ):
                return self._class_field_clean_callable_storage_abi(
                    self._class_hint_for_expr(expr.obj),
                    expr.name,
                    attr_type,
                ) is not None
        if isinstance(expr, HirCall):
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            vref_targets = self._vref_dynamic_call_actual_methods(expr)
            if vref_targets:
                return all(self._function_returns_clean_ref_callable_storage_value(target) for target in vref_targets)
            targets = self._call_target_functions(expr)
            return bool(targets) and all(self._function_returns_clean_ref_callable_storage_value(target) for target in targets)
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            ref_type = self._canonical_type(getattr(expr, "resolved_type", None))
            if not isinstance(ref_type, (HirRefType, HirCrefType)):
                return False
            inner_abi = self._callable_storage_abi_for_clean_signature(ref_type.inner)
            if inner_abi is None:
                return False
            return self._expr_matches_clean_callable_storage(expr.target, ref_type.inner, inner_abi, None)
        return False

    def _expr_is_clean_callable_value(self, expr: HirExpression | None, clean_locals: set[str] | None = None) -> bool:
        if expr is None:
            return False
        if self._expr_is_clean_ref_callable_deref(expr):
            return True
        if isinstance(expr, HirCrefLoadExpr):
            result_type = self._canonical_type(getattr(expr, "resolved_type", None))
            return (
                isinstance(result_type, HirFuncType)
                and self._expr_is_clean_ref_callable_storage_source(expr.source)
            )
        target = getattr(expr, "_function_value_target", None)
        if self._callable_target_can_use_clean_abi(target):
            return True
        if isinstance(expr, HirNameRef):
            if clean_locals is not None and expr.name in clean_locals:
                return True
            target = expr.resolved_def if isinstance(expr.resolved_def, HirFunction) else None
            if self._callable_target_can_use_clean_abi(target):
                return True
            if isinstance(expr.resolved_def, HirVarDecl):
                target = getattr(expr.resolved_def, "_function_alias", None)
                return self._callable_target_can_use_clean_abi(target)
        if isinstance(expr, HirAttr):
            return self._class_field_uses_clean_callable_storage(
                self._class_hint_for_expr(expr.obj),
                expr.name,
                self._class_field_type_for_attr(expr) or getattr(expr, "resolved_type", None),
            )
        if isinstance(expr, HirCall):
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            if (
                isinstance(self._canonical_type(getattr(expr, "resolved_type", None)), HirFuncType)
                and self._vref_dynamic_call_can_use_clean_abi(expr)
            ):
                return True
            targets = self._call_target_functions(expr)
            return bool(targets) and all(self._function_returns_clean_callable_value(resolved) for resolved in targets)
        return False
