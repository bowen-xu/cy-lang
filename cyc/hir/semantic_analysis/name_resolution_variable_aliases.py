"""Resolves variable declarations, function aliases, and lambda aliases."""

from __future__ import annotations

from typing import override

from cyc.hir.nodes import (
    HirExpression,
    HirFunction,
    HirNameRef,
    HirType,
    HirVarDecl,
)
from cyc.hir.semantic_analysis.name_resolution_body_host import (
    BodyNameResolutionMixinBase,
)

__all__: list[str] = ["VariableAliasNameResolutionMixin"]


class VariableAliasNameResolutionMixin(BodyNameResolutionMixinBase):
    """Resolves variable scopes and records static function and lambda aliases."""

    @override
    def _resolve_var_decl(self, declaration: HirVarDecl) -> None:
        self._resolve_type_exprs(declaration.type_annotation)
        binding_scope = self._current_scope.binding_scope()
        existing = self._current_scope.lookup(declaration.name)
        existing_in_function = self._current_scope.lookup_in_function_scope(
            declaration.name
        )
        resolved_initializer = False
        if (
            isinstance(existing_in_function, HirVarDecl)
            and existing_in_function is not declaration
        ):
            declaration.is_redefinition = True
            declaration.redefined_target = existing_in_function
        elif (
            existing is not None
            and existing is not declaration
            and not isinstance(existing, HirVarDecl)
        ):
            if existing_in_function is None:
                self._check_implicit_local_write_after_outer_read(declaration.name)
            if declaration.initializer is not None:
                # The initializer expression can still read the original binding
                # before the new variable shadows the old declaration.
                self._resolve_expr(declaration.initializer)
                resolved_initializer = True
            declaration.is_redefinition = False
            declaration.redefined_target = None
            binding_scope.define(declaration.name, declaration)
        else:
            if (
                existing_in_function is None
                and existing is not None
                and existing is not declaration
            ):
                self._check_implicit_local_write_after_outer_read(declaration.name)
            declaration.is_redefinition = False
            declaration.redefined_target = None
            binding_scope.define(declaration.name, declaration)
        if declaration.initializer is not None:
            if not resolved_initializer:
                self._resolve_expr(declaration.initializer)
            self._record_function_alias_initializer(declaration)
            self._resolve_lambda_alias_initializer(declaration.initializer)
        declaration.static_name_resolution_type = self._static_var_decl_type(
            declaration,
        )

    def _static_var_decl_type(self, declaration: HirVarDecl) -> HirType | None:
        if declaration.type_annotation is not None:
            return declaration.type_annotation
        if declaration.initializer is not None:
            return self._static_expr_type(declaration.initializer)
        return None

    @override
    def _record_function_alias_initializer(
        self,
        declaration: HirVarDecl,
    ) -> None:
        initializer = declaration.initializer
        if not isinstance(initializer, HirNameRef):
            return
        if isinstance(initializer.resolved_def, HirFunction):
            declaration.function_alias_target = initializer.resolved_def

    def _resolve_lambda_alias_initializer(
        self,
        initializer: HirExpression,
    ) -> None:
        if not isinstance(initializer, HirNameRef):
            return
        function = initializer.resolved_def
        if not isinstance(function, HirFunction):
            return
        if not function.is_lambda_function:
            return
        if function.lambda_resolved_in_enclosing_scope:
            return

        function.lambda_resolved_in_enclosing_scope = True
        function.lambda_enclosing_function = self._current_function
        function.lambda_enclosing_scope = self._current_scope
        self._resolve_function_body(function)
        self._find_outer_refs(function, self._current_function)
