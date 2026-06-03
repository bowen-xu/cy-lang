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
        elif isinstance(stmt, HirMatch):
            self._resolve_match_stmt(stmt)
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

    def _resolve_match_stmt(self, stmt: HirMatch) -> None:
        self._resolve_expr(stmt.subject)
        for case in stmt.cases:
            self._resolve_match_case_pattern(case)
            if case.guard is not None:
                self._resolve_expr(case.guard)
            prev = self._current_scope
            self._current_scope = HirScope(parent=prev)
            self._define_match_case_subject_narrowing(stmt, case)
            if case.bind_name:
                case.bind_decl = HirVarDecl(name=case.bind_name)
                self._current_scope.define(case.bind_name, case.bind_decl)
            self._define_match_pattern_bindings(case)
            for child in case.body:
                self._resolve_stmt(child)
            self._current_scope = prev

    def _resolve_match_case_pattern(self, case: HirMatchCase) -> None:
        if case.pattern_expr is not None:
            self._resolve_expr(case.pattern_expr)
        if case.pattern_type is not None:
            self._resolve_type_exprs(case.pattern_type)
        for element in getattr(case, "pattern_elements", []):
            self._resolve_match_case_pattern(element)
        for field in getattr(case, "pattern_fields", []):
            self._resolve_match_case_pattern(field)

    def _define_match_pattern_bindings(self, case: HirMatchCase) -> None:
        for element in getattr(case, "pattern_elements", []):
            if element.bind_name:
                element.bind_decl = HirVarDecl(name=element.bind_name)
                self._current_scope.define(element.bind_name, element.bind_decl)
            self._define_match_pattern_bindings(element)
        for field in getattr(case, "pattern_fields", []):
            if field.bind_name:
                field.bind_decl = HirVarDecl(name=field.bind_name)
                self._current_scope.define(field.bind_name, field.bind_decl)
            self._define_match_pattern_bindings(field)

    def _define_match_case_subject_narrowing(self, stmt: HirMatch, case) -> None:
        if case.kind != "type" or not isinstance(stmt.subject, HirNameRef):
            return
        original = stmt.subject.resolved_def
        if not isinstance(original, HirVarDecl):
            return
        narrowed = HirVarDecl(name=stmt.subject.name, type_annotation=case.pattern_type)
        narrowed._match_subject_decl = original
        narrowed._match_case = case
        case.narrowed_subject_decl = narrowed
        self._current_scope.define(stmt.subject.name, narrowed)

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
        except_decls = []
        for exc_type, as_name, body in stmt.except_clauses:
            prev = self._current_scope
            self._current_scope = HirScope(parent=prev)
            except_decl = None
            if as_name:
                except_decl = HirVarDecl(
                    name=as_name,
                    type_annotation=self._except_binding_type_annotation(exc_type),
                )
                except_decl._except_exception_binding = True
                except_decl._except_exception_type_name = exc_type
                self._current_scope.define(as_name, except_decl)
            except_decls.append(except_decl)
            for child in body:
                self._resolve_stmt(child)
            self._current_scope = prev
        for child in stmt.finally_body:
            self._resolve_stmt(child)
        stmt._except_decls = except_decls

    def _except_binding_type_annotation(self, exc_type: str) -> HirType:
        target = self._current_scope.lookup(exc_type) if self._current_scope is not None else None
        if isinstance(target, HirClass):
            return HirRefType(inner=HirUnresolvedType(name=exc_type))
        return HirUnresolvedType(name="ExceptionRecord")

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
