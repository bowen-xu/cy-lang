"""Body name resolution 的 variable_aliases 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.name_resolution_bodies import (
    HirExpression,
    HirFunction,
    HirNameRef,
    HirType,
    HirVarDecl,
)


class _BodyNameResolutionVariableAliases:
    """封装 body 名称解析的 variable_aliases 阶段。"""

    def _resolve_var_decl(self, decl: HirVarDecl):
        self._resolve_type_exprs(decl.type_annotation)
        existing = self._current_scope.lookup(decl.name)
        if existing and existing is not decl:
            if self._current_scope.lookup_local(decl.name) is None:
                self._check_implicit_local_write_after_outer_read(decl.name)
            decl._is_redefinition = True
            decl._redefined_target = existing
        else:
            self._current_scope.define(decl.name, decl)
        if decl.initializer:
            self._resolve_expr(decl.initializer)
            self._record_function_alias_initializer(decl)
            self._resolve_lambda_alias_initializer(decl.initializer)
        decl._static_name_resolution_type = self._static_var_decl_type(decl)

    def _static_var_decl_type(self, decl: HirVarDecl) -> HirType | None:
        if decl.type_annotation is not None:
            return decl.type_annotation
        if decl.initializer is not None:
            return self._static_expr_type(decl.initializer)
        return None

    def _record_function_alias_initializer(self, decl: HirVarDecl) -> None:
        if not isinstance(decl.initializer, HirNameRef):
            return
        if isinstance(decl.initializer.resolved_def, HirFunction):
            decl._function_alias = decl.initializer.resolved_def

    def _resolve_lambda_alias_initializer(self, initializer: HirExpression) -> None:
        if not isinstance(initializer, HirNameRef):
            return
        func = initializer.resolved_def
        if not isinstance(func, HirFunction):
            return
        if not getattr(func, "_lambda_function", False):
            return
        if getattr(func, "_lambda_resolved_in_enclosing_scope", False):
            return

        func._lambda_resolved_in_enclosing_scope = True
        func._lambda_enclosing_function = self._current_function
        func._lambda_enclosing_scope = self._current_scope
        self._resolve_function_body(func)
        self._find_outer_refs(func, self._current_function)
