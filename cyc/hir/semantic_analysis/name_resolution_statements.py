"""Statement-level name resolution helpers."""

from cyc.hir.nodes import *


class StatementNameResolutionMixin:
    """Resolve statement contents and introduce statement-local bindings."""

    def _resolve_stmt(self, stmt: HirStatement):
        stmt.scope = self._current_scope
        if isinstance(stmt, HirVarDecl):
            self._resolve_var_decl(stmt)
        elif isinstance(stmt, HirReturn):
            if stmt.value:
                self._resolve_expr(stmt.value)
        elif isinstance(stmt, HirExprStmt):
            self._resolve_expr(stmt.expr)
        elif isinstance(stmt, HirDel):
            self._resolve_expr(stmt.target)
        elif isinstance(stmt, HirAssign):
            self._resolve_expr(stmt.value)
            self._resolve_assignment_target(stmt.target)
        elif isinstance(stmt, HirIf):
            self._resolve_if_stmt(stmt)
        elif isinstance(stmt, HirWhile):
            self._resolve_expr(stmt.cond)
            for child in stmt.body:
                self._resolve_stmt(child)
        elif isinstance(stmt, HirFor):
            self._resolve_for_stmt(stmt)
        elif isinstance(stmt, HirTry):
            self._resolve_try_stmt(stmt)
        elif isinstance(stmt, HirRaise):
            if stmt.expr:
                self._resolve_expr(stmt.expr)
        elif isinstance(stmt, HirNonlocal):
            self._resolve_nonlocal_stmt(stmt)
        elif isinstance(stmt, HirGlobal):
            self._resolve_global_stmt(stmt)
        elif isinstance(stmt, HirFunction):
            self._resolve_local_function_stmt(stmt)

    def _resolve_if_stmt(self, stmt: HirIf) -> None:
        self._resolve_expr(stmt.cond)
        for cond, _body in stmt.elif_clauses:
            self._resolve_expr(cond)
        self._check_if_outer_read_local_write_ambiguity(stmt)
        for child in stmt.then_body:
            self._resolve_stmt(child)
        for _cond, body in stmt.elif_clauses:
            for child in body:
                self._resolve_stmt(child)
        if stmt.else_body:
            for child in stmt.else_body:
                self._resolve_stmt(child)

    def _resolve_for_stmt(self, stmt: HirFor) -> None:
        self._resolve_expr(stmt.iterable)
        prev = self._current_scope
        self._current_scope = HirScope(parent=prev)
        target_decls = []
        for target in stmt.targets:
            target_decl = HirVarDecl(name=target)
            target_decls.append(target_decl)
            self._current_scope.define(target, target_decl)
        stmt._target_decls = target_decls
        stmt._target_decl = target_decls[0] if target_decls else None
        for child in stmt.body:
            self._resolve_stmt(child)
        self._current_scope = prev

    def _resolve_try_stmt(self, stmt: HirTry) -> None:
        self._check_try_outer_read_local_write_ambiguity(stmt)
        for child in stmt.body:
            self._resolve_stmt(child)
        catch_decls = []
        for _exc_type, as_name, body in stmt.catch_clauses:
            prev = self._current_scope
            self._current_scope = HirScope(parent=prev)
            catch_decl = None
            if as_name:
                catch_decl = HirVarDecl(
                    name=as_name,
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                )
                self._current_scope.define(as_name, catch_decl)
            catch_decls.append(catch_decl)
            for child in body:
                self._resolve_stmt(child)
            self._current_scope = prev
        stmt._catch_decls = catch_decls

    def _resolve_nonlocal_stmt(self, stmt: HirNonlocal) -> None:
        for name in stmt.names:
            target = self._current_scope.parent.lookup(name) if self._current_scope.parent else None
            if target:
                self._current_scope.define(name, target)
                if isinstance(target, HirVarDecl) and isinstance(self._current_function, HirFunction):
                    if target not in self._current_function.captured_vars:
                        self._current_function.captured_vars.append(target)
                    if target not in self._current_function.captured_by_ref:
                        self._current_function.captured_by_ref.append(target)

    def _resolve_global_stmt(self, stmt: HirGlobal) -> None:
        for name in stmt.names:
            target = self._module_scope.lookup_local(name)
            if target is None:
                raise self._name_error(f"global variable {name} is not defined at module level")
            if not isinstance(target, HirVarDecl):
                raise self._name_error(f"global {name} does not name a module variable")
            self._current_scope.define(name, target)

    def _resolve_local_function_stmt(self, stmt: HirFunction) -> None:
        self._validate_non_module_function(stmt, context="local function")
        source_name = stmt.source_name or stmt.name
        stmt._local_function = True
        self._current_scope.define(source_name, stmt)
        self._resolve_function_body(stmt)
