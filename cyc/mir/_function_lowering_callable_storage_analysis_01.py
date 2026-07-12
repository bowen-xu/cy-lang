"""Function lowering 的 callable_storage_analysis 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirArrayConsExpr,
    HirArrayType,
    HirAssign,
    HirCall,
    HirClass,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirListLiteral,
    HirListType,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirProtocol,
    HirRefExpr,
    HirReturn,
    HirSetLiteral,
    HirSetType,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirVarDecl,
    HirVariantConsExpr,
    _LegacyCallableScanContext,
    protocol_default_function,
)

class _FunctionLoweringCallableStorageAnalysis01:
    """封装 callable_storage_analysis 相关的 MIR lowering 行为。"""

    def _collect_legacy_callable_storage_target_names(self, hir_module: HirModule) -> set[str]:
        """Collect runtime callable targets that still require legacy storage ABI."""
        names: set[str] = set()
        functions = self._all_runtime_callable_scan_functions(hir_module)
        for func in functions:
            runtime_callable_names = self._runtime_callable_local_names(func)
            for stmt in self._walk_statements(func.body):
                self._collect_legacy_callable_storage_target_names_from_stmt(
                    stmt,
                    names,
                    current_func=func,
                    runtime_callable_names=runtime_callable_names,
                )
        for decl in hir_module.declarations:
            if isinstance(decl, HirVarDecl):
                self._collect_legacy_callable_storage_target_names_from_var_decl(decl, names)
        return names

    def _all_runtime_callable_scan_functions(self, hir_module: HirModule) -> list[HirFunction]:
        functions: list[HirFunction] = []
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                functions.append(decl)
                continue
            if isinstance(decl, HirClass):
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        functions.append(member)
                continue
            if isinstance(decl, HirProtocol):
                functions.extend(
                    default
                    for method in getattr(decl, "_all_methods", decl.methods)
                    for default in [protocol_default_function(decl, method)]
                    if default is not None
                )
        return functions

    def _runtime_callable_local_names(self, func: HirFunction) -> set[str]:
        names = {
            param.name
            for param in getattr(func, "params", [])
            if isinstance(self._canonical_type(param.type_annotation or getattr(param, "resolved_type", None)), HirFuncType)
        }
        for stmt in self._walk_statements(func.body):
            if isinstance(stmt, HirVarDecl) and isinstance(
                self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None)),
                HirFuncType,
            ):
                if stmt.type_annotation is not None or getattr(stmt, "_function_alias", None) is None:
                    names.add(stmt.name)
        return names

    def _collect_legacy_callable_storage_target_names_from_stmt(
        self,
        stmt,
        names: set[str],
        *,
        current_func: HirFunction | None = None,
        runtime_callable_names: set[str] | None = None,
    ) -> None:
        if isinstance(stmt, HirVarDecl):
            self._collect_legacy_callable_storage_target_names_from_var_decl(
                stmt,
                names,
                runtime_callable_names=runtime_callable_names,
            )
        elif isinstance(stmt, HirAssign):
            self._collect_legacy_callable_storage_target_names_from_expr(stmt.target, names)
            self._collect_legacy_callable_storage_target_names_from_expr(
                stmt.value,
                names,
                expected_type=self._runtime_callable_assignment_target_type(stmt.target, current_func),
            )
        elif isinstance(stmt, HirReturn) and stmt.value is not None:
            self._collect_legacy_callable_storage_target_names_from_expr(
                stmt.value,
                names,
                expected_type=getattr(current_func, "return_type", None),
            )
        else:
            for expr in self._stmt_expressions(stmt):
                self._collect_legacy_callable_storage_target_names_from_expr(expr, names)

    def _collect_legacy_callable_storage_target_names_from_var_decl(
        self,
        decl: HirVarDecl,
        names: set[str],
        *,
        runtime_callable_names: set[str] | None = None,
    ) -> None:
        if decl.initializer is None:
            return
        if getattr(decl, "_function_alias", None) is not None and not self._function_alias_decl_is_runtime_value(
            decl,
            runtime_callable_names=runtime_callable_names,
        ):
            return
        target_type = self._canonical_type(decl.type_annotation or getattr(decl, "resolved_type", None))
        self._collect_legacy_callable_storage_target_names_from_expr(
            decl.initializer,
            names,
            expected_type=target_type,
        )

    def _runtime_callable_assignment_target_type(
        self,
        target: HirExpression,
        current_func: HirFunction | None,
    ) -> HirType | None:
        target_type = getattr(target, "resolved_type", None)
        if target_type is not None:
            return target_type
        if isinstance(target, HirNameRef) and isinstance(target.resolved_def, HirVarDecl):
            return target.resolved_def.type_annotation or getattr(target.resolved_def, "resolved_type", None)
        if isinstance(target, HirNameRef) and current_func is not None:
            for stmt in self._walk_statements(current_func.body):
                if isinstance(stmt, HirVarDecl) and stmt.name == target.name:
                    return stmt.type_annotation or getattr(stmt, "resolved_type", None)
        return None

    def _function_alias_decl_is_runtime_value(
        self,
        decl: HirVarDecl,
        *,
        runtime_callable_names: set[str] | None = None,
    ) -> bool:
        target = getattr(decl, "_function_alias", None)
        if not isinstance(target, HirFunction):
            return False
        if runtime_callable_names is not None and decl.name in runtime_callable_names:
            return True
        if getattr(target, "captured_vars", None):
            return True
        if decl.type_annotation is None and self._function_alias_has_duck_params(target):
            return False
        return decl.type_annotation is not None and isinstance(self._canonical_type(decl.type_annotation), HirFuncType)

    def _function_alias_has_duck_params(self, target: HirFunction) -> bool:
        return any(
            param.type_annotation is None
            for param in target.params
            if not param.is_args and not param.is_kwargs
        )

    def _collect_legacy_callable_storage_target_names_from_expr(
        self,
        expr: HirExpression,
        names: set[str],
        *,
        expected_type: HirType | None = None,
        allow_clean_callable: bool = True,
    ) -> None:
        context = self._legacy_callable_scan_context(
            expr,
            expected_type,
            allow_clean_callable=allow_clean_callable,
        )

        # 第一步：callable 边界先记录无法使用 clean ABI 的静态函数目标。
        if context.is_callable_boundary:
            self._collect_legacy_callable_boundary_target(expr, names)

        # 第二步：storage 构造按 child 规则递归，处理后不再重复遍历后代。
        if isinstance(expr, HirListLiteral):
            element_expected = (
                context.expected_type.inner
                if isinstance(context.expected_type, (HirListType, HirSetType))
                else None
            )
            self._collect_legacy_callable_storage_target_names_from_sequence(
                expr.elements,
                names,
                element_expected=element_expected,
                context=context,
                storage_kind="list",
            )
            return
        if isinstance(expr, HirTupleLiteral):
            self._collect_legacy_callable_storage_target_names_from_tuple(expr, names, context)
            return
        if isinstance(expr, HirSetLiteral):
            element_expected = (
                context.expected_type.inner
                if isinstance(context.expected_type, HirSetType)
                else None
            )
            self._collect_legacy_callable_storage_target_names_from_sequence(
                expr.elements,
                names,
                element_expected=element_expected,
                context=context,
                storage_kind="set",
            )
            return
        if isinstance(expr, HirArrayConsExpr):
            element_expected = (
                context.expected_type.inner
                if isinstance(context.expected_type, HirArrayType)
                else expr.element_type
            )
            self._collect_legacy_callable_storage_target_names_from_sequence(
                expr.elements,
                names,
                element_expected=element_expected,
                context=context,
                storage_kind="array",
            )
            return
        if isinstance(expr, HirDictLiteral):
            self._collect_legacy_callable_storage_target_names_from_dict(expr, names, context)
            return
        if isinstance(expr, HirVariantConsExpr):
            self._collect_legacy_callable_storage_target_names_from_variant(expr, names, context)
            return
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            self._collect_legacy_callable_storage_target_names_from_reference(expr, names, context)
            return
        if isinstance(expr, HirCrefLoadExpr):
            self._collect_legacy_callable_storage_target_names_from_cref_load(expr, names, context)
            return

        # 第三步：call/new 消费 resolved metadata；非 callable 值再兜底遍历后代。
        if isinstance(expr, HirCall):
            self._collect_legacy_callable_storage_target_names_from_call(expr, names)
        if isinstance(expr, HirNewExpr):
            self._collect_legacy_callable_storage_target_names_from_new(expr, names)
        if context.is_callable_boundary:
            return
        for node in self._walk_expressions(expr):
            if node is expr:
                continue
            self._collect_legacy_callable_storage_target_names_from_expr(node, names)

    def _legacy_callable_scan_context(
        self,
        expr: HirExpression,
        expected_type: HirType | None,
        *,
        allow_clean_callable: bool,
    ) -> _LegacyCallableScanContext:
        """规范化当前表达式的期望类型，并建立递归 storage 扫描约束。"""

        normalized_expected = self._canonical_type(expected_type)
        is_callable_boundary = isinstance(normalized_expected, HirFuncType)
        if normalized_expected is None:
            normalized_expected = self._canonical_type(getattr(expr, "resolved_type", None))
        storage_abi = (
            self._callable_storage_abi_for_clean_signature(normalized_expected)
            if allow_clean_callable
            else None
        )
        return _LegacyCallableScanContext(
            expected_type=normalized_expected,
            storage_abi=storage_abi,
            is_callable_boundary=is_callable_boundary,
        )

    def _collect_legacy_callable_boundary_target(
        self,
        expr: HirExpression,
        names: set[str],
    ) -> None:
        """记录当前 callable 边界上必须保留 legacy storage 的静态函数目标。"""

        target = getattr(expr, "_function_value_target", None)
        if not isinstance(target, HirFunction) and isinstance(expr, HirNameRef):
            if isinstance(expr.resolved_def, HirFunction):
                target = expr.resolved_def
            elif isinstance(expr.resolved_def, HirVarDecl):
                target = getattr(expr.resolved_def, "_function_alias", None)
        if isinstance(target, HirFunction) and not self._callable_target_can_use_clean_abi(target):
            names.add(self._lowered_function_name(target))

    def _collect_legacy_callable_storage_target_names_from_tuple(
        self,
        expr: HirTupleLiteral,
        names: set[str],
        context: _LegacyCallableScanContext,
    ) -> None:
        """按 tuple 下标传播期望类型与对应 child ABI。"""

        expected_elements = (
            context.expected_type.elements
            if isinstance(context.expected_type, HirTupleType)
            else []
        )
        for index, element in enumerate(expr.elements):
            self._collect_legacy_callable_storage_target_names_from_expr(
                element,
                names,
                expected_type=(
                    expected_elements[index] if index < len(expected_elements) else None
                ),
                allow_clean_callable=context.child_allows_clean_callable("tuple", index),
            )
