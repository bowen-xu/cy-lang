"""Resolve loop, try, nonlocal, global, and local function scopes."""

from __future__ import annotations

from typing import cast, override

from cyc.features.exceptions import exception_record_value_type
from cyc.hir.nodes import (
    HirClass,
    HirFor,
    HirFunction,
    HirGlobal,
    HirIf,
    HirMatch,
    HirNonlocal,
    HirRaise,
    HirRefType,
    HirScope,
    HirStatement,
    HirTry,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.semantic_analysis.name_resolution_statement_host import (
    StatementNameResolutionMixinBase,
)

__all__: list[str] = ["StatementScopeNameResolutionMixin"]


class StatementScopeNameResolutionMixin(StatementNameResolutionMixinBase):
    """Encapsulate name-binding rules for loop_try_and_scope."""

    @override
    def _resolve_for_stmt(self, stmt: HirFor) -> None:
        self._resolve_expr(stmt.iterable)
        binding_scope = self._current_scope.binding_scope()
        target_declarations: list[HirVarDecl] = []
        for target in stmt.targets:
            existing = self._current_scope.lookup_in_function_scope(target)
            target_declaration = HirVarDecl(name=target)
            if isinstance(existing, HirVarDecl):
                target_declaration.is_redefinition = True
                target_declaration.redefined_target = existing
            else:
                if self._current_scope.lookup(target) is not None:
                    self._check_implicit_local_write_after_outer_read(target)
                binding_scope.define(target, target_declaration)
            target_declarations.append(target_declaration)
        stmt.target_declarations = target_declarations
        stmt.primary_target_declaration = (
            target_declarations[0] if target_declarations else None
        )
        for index, child in enumerate(stmt.body):
            stmt.body[index] = self._resolve_stmt(child)

    @override
    def _resolve_try_stmt(self, stmt: HirTry) -> None:
        self._check_try_outer_read_local_write_ambiguity(stmt)
        self._prepare_try_joined_local_bindings(stmt)
        for index, child in enumerate(stmt.body):
            stmt.body[index] = self._resolve_stmt(child)
        except_declarations: list[HirVarDecl | None] = []
        for exc_type, as_name, body in stmt.except_clauses:
            previous_scope = self._current_scope
            # except as bindings belong to a sub-scope; regular user variable declarations belong directly to the outer function scope.
            except_scope = HirScope(parent=previous_scope, is_lexical_subscope=True)
            self._current_scope = except_scope  # pyright: ignore[reportUnannotatedClassAttribute]  # Narrow-scope resolution host dynamically switches current scope
            except_declaration: HirVarDecl | None = None
            if as_name:
                except_declaration = HirVarDecl(
                    name=as_name,
                    type_annotation=self._except_binding_type_annotation(exc_type),
                )
                except_declaration.is_exception_binding = True
                except_declaration.exception_type_name = exc_type
                except_scope.define(as_name, except_declaration)
            except_declarations.append(except_declaration)
            for index, child in enumerate(body):
                body[index] = self._resolve_stmt(child)
            self._current_scope = previous_scope
        for index, child in enumerate(stmt.finally_body):
            stmt.finally_body[index] = self._resolve_stmt(child)
        stmt.except_decls = except_declarations

    def _prepare_try_joined_local_bindings(self, stmt: HirTry) -> None:
        if stmt.predeclared_variant_union_decls:
            binding_scope = self._current_scope.binding_scope()
            for joined_decl in stmt.predeclared_variant_union_decls:
                self._resolve_type_exprs(joined_decl.type_annotation)
                if (
                    self._current_scope.lookup_in_function_scope(joined_decl.name)
                    is None
                ):
                    binding_scope.define(joined_decl.name, joined_decl)
            return
        branch_bodies = [stmt.body]
        branch_bodies.extend(body for _exc_type, _as_name, body in stmt.except_clauses)
        branches = self._joined_local_branches_from_bodies(branch_bodies)
        if not branches:
            return
        name = next(iter(branches[0]))
        if not self._try_body_may_raise_before_joined_local(stmt.body, name):
            return
        self._prepare_unannotated_joined_local_binding(stmt, branches)

    def _try_body_may_raise_before_joined_local(
        self, body: list[HirStatement], name: str
    ) -> bool:
        for stmt in body:
            if isinstance(stmt, HirVarDecl) and stmt.name == name:
                return False
            if self._statement_contains_visible_raise(stmt):
                return True
        return False

    def _statement_contains_visible_raise(self, stmt: HirStatement) -> bool:
        if isinstance(stmt, HirRaise):
            return True
        if isinstance(stmt, HirIf):
            if any(
                self._statement_contains_visible_raise(child)
                for child in stmt.then_body
            ):
                return True
            for _cond, body in stmt.elif_clauses:
                if any(self._statement_contains_visible_raise(child) for child in body):
                    return True
            return any(
                self._statement_contains_visible_raise(child)
                for child in stmt.else_body or []
            )
        if isinstance(stmt, HirMatch):
            return any(
                self._statement_contains_visible_raise(child)
                for case in stmt.cases
                for child in case.body
            )
        if isinstance(stmt, HirWhile):
            return any(
                self._statement_contains_visible_raise(child) for child in stmt.body
            )
        if isinstance(stmt, HirFor):
            return any(
                self._statement_contains_visible_raise(child) for child in stmt.body
            )
        if isinstance(stmt, HirTry):
            if any(
                self._statement_contains_visible_raise(child) for child in stmt.body
            ):
                return True
            if any(
                self._statement_contains_visible_raise(child)
                for _exc_type, _as_name, body in stmt.except_clauses
                for child in body
            ):
                return True
            return any(
                self._statement_contains_visible_raise(child)
                for child in stmt.finally_body
            )
        return False

    def _except_binding_type_annotation(self, exc_type: str) -> HirType:
        target = self._current_scope.lookup(exc_type)
        if isinstance(target, HirClass):
            return HirRefType(inner=HirUnresolvedType(name=exc_type))
        return exception_record_value_type()

    @override
    def _resolve_nonlocal_stmt(self, stmt: HirNonlocal) -> None:
        binding_scope = self._current_scope.binding_scope()
        for name in stmt.names:
            parent = cast(HirScope | None, cast(object, binding_scope.parent))
            target = parent.lookup(name) if parent is not None else None
            if target:
                is_current_function_local = (
                    isinstance(target, HirVarDecl)
                    and isinstance(self._current_function, HirFunction)
                    and self._current_function.scope is not None
                    and cast(
                        HirScope,
                        cast(object, self._current_function.scope),
                    ).lookup_local(target.name)
                    is target
                )
                binding_scope.define(name, target)
                if isinstance(target, HirVarDecl) and isinstance(
                    self._current_function,
                    HirFunction,
                ):
                    if is_current_function_local:
                        continue
                    if target not in self._current_function.captured_vars:
                        self._current_function.captured_vars.append(target)
                    if target not in self._current_function.captured_by_ref:
                        self._current_function.captured_by_ref.append(target)

    @override
    def _resolve_global_stmt(self, stmt: HirGlobal) -> None:
        binding_scope = self._current_scope.binding_scope()
        for name in stmt.names:
            target = self._module_scope.lookup_local(name)
            if target is None:
                raise self._name_error(
                    f"global variable {name} is not defined at module level"
                )
            if not isinstance(target, HirVarDecl):
                raise self._name_error(f"global {name} does not name a module variable")
            binding_scope.define(name, target)

    @override
    def _resolve_local_function_stmt(self, stmt: HirFunction) -> None:
        self._validate_non_module_function(stmt, context="local function")
        source_name = stmt.source_name or stmt.name
        stmt.is_local_function = True
        self._current_scope.binding_scope().define(source_name, stmt)
        self._resolve_function_body(stmt)
