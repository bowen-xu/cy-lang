"""Name resolution and overload entry preparation."""

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import *
from cyc.hir.overloader import ImportBinding, ScopeBinding, apply_binding_to_scope
from cyc.hir.semantic_analysis.name_resolution_captures import CaptureNameResolutionMixin
from cyc.hir.semantic_analysis.name_resolution_exprs import ExpressionNameResolutionMixin
from cyc.hir.semantic_analysis.name_resolution_flow import FlowNameResolutionMixin


# ============================================================
# Name Resolver
# ============================================================

class NameResolutionError(Exception):
    def __init__(self, msg: str):
        super().__init__(f"Name resolution error: {msg}")


class NameResolver(CaptureNameResolutionMixin, ExpressionNameResolutionMixin, FlowNameResolutionMixin):
    """Resolves name references to their definitions.
    
    Walks the HIR tree, building scope chains and linking
    HirNameRef nodes to their corresponding declarations.
    """
    
    def resolve(self, module: HirModule):
        self._prepare_overload_metadata(module)
        global_scope = getattr(module, "_global_scope", None)
        if global_scope is None:
            global_scope = self._build_global_scope()
            module._global_scope = global_scope
        module.scope = HirScope(parent=global_scope)
        self._current_scope = module.scope
        self._module_scope = module.scope
        self._current_function = None
        
        # Pass 1: declare top-level imports and declarations in source order.
        for decl in getattr(module, "body", module.declarations):
            self._declare_top_level(module, decl)
        
        # Pass 2: resolve function/class bodies
        for decl in module.declarations:
            self._resolve_decl_body(decl)
        
        return module

    def _name_error(self, msg: str) -> NameResolutionError:
        return NameResolutionError(msg)

    def _declare_top_level(self, module: HirModule, decl: HirNode) -> None:
        if isinstance(decl, HirImport):
            for namespace in getattr(decl, "_resolved_modules", []):
                self._current_scope.define(namespace.name, namespace)
            for import_info in getattr(decl, "_resolved_imports", []):
                self._register_import_binding(module, import_info)
        elif isinstance(decl, HirFunction):
            self._register_function_binding(module.scope, decl)
        elif isinstance(decl, HirModule):
            self._current_scope.define(decl.name, decl)
        elif isinstance(decl, HirClass):
            self._current_scope.define(decl.name, decl)
        elif isinstance(decl, HirVarDecl):
            decl.is_global = True
            existing = self._current_scope.lookup_local(decl.name)
            if isinstance(existing, HirVarDecl) and existing is not decl:
                decl._is_redefinition = True
                decl._redefined_target = existing
            self._current_scope.define(decl.name, decl)

    def _register_import_binding(self, module: HirModule, import_info) -> None:
        local_name = import_info.local_name
        imported_module = import_info.imported_module
        source_name = import_info.source_name
        mode = import_info.mode
        representative = self._representative_export(imported_module, source_name)
        source_scope = getattr(imported_module, "scope", None)
        source_overloads = source_scope.lookup_overloads(source_name) if source_scope is not None else None
        binding = None
        if source_overloads is not None:
            binding = ImportBinding(
                local_name=local_name,
                source_overloads=source_overloads,
                source_module=imported_module,
                source_name=source_name,
            )
        bind_mode = "append" if mode == "overload" else "replace"
        if binding is not None:
            apply_binding_to_scope(module.scope, ScopeBinding(local_name, bind_mode, binding))
        elif bind_mode == "replace":
            module.scope.overloads.pop(local_name, None)
            module.scope.imports.pop(local_name, None)
        if representative is not None:
            module.scope.define(local_name, representative)

    def _representative_export(self, module: HirModule, name: str) -> HirNode | None:
        for decl in module.declarations:
            if isinstance(decl, HirFunction) and (decl.source_name or decl.name) == name:
                return decl
            if getattr(decl, "name", None) == name:
                return decl
        return None

    def _register_function_binding(self, scope: HirScope, func: HirFunction) -> None:
        source_name = func.source_name or func.name
        mode = "append" if "overload" in func.decorators else "replace"
        apply_binding_to_scope(scope, ScopeBinding(source_name, mode, func))
        scope.define(source_name, func)

    def _build_global_scope(self) -> HirScope:
        """Create the prelude/global scope used as every module scope parent."""
        scope = HirScope(parent=None)
        for name in (
            'print', 'isinstance', 'type', 'hasattr', 'len', 'range',
            'int8', 'int16', 'int32', 'int64',
            'uint8', 'uint16', 'uint32', 'uint64',
            'float32', 'float64', 'bool', 'str',
            'list', 'dict', 'set', 'tuple', 'variant',
            'None', 'NoneType',
        ):
            scope.define(name, HirNameRef(name))
        for name in BUILTIN_EXCEPTIONS:
            scope.define(name, HirNameRef(name))
        return scope

    def _prepare_overload_metadata(self, module: HirModule):
        self._mangle_duplicate_functions(module.declarations)
        for decl in module.declarations:
            if isinstance(decl, HirClass):
                self._mangle_duplicate_functions(decl.members)

    def _mangle_duplicate_functions(self, nodes: list[HirNode]):
        groups: dict[str, list[HirFunction]] = {}
        for node in nodes:
            if isinstance(node, HirFunction):
                node.source_name = node.source_name or node.name
                groups.setdefault(node.source_name, []).append(node)
        for source_name, funcs in groups.items():
            if len(funcs) == 1 and 'overload' not in funcs[0].decorators:
                continue
            for index, func in enumerate(funcs, start=1):
                func.name = f"{source_name}__ov{index}"
    
    def _resolve_decl_body(self, node: HirNode):
        if isinstance(node, HirFunction):
            if getattr(node, "_imported_dependency", False):
                return
            if getattr(node, "_lambda_resolved_in_enclosing_scope", False):
                return
            self._resolve_function_body(node)
        elif isinstance(node, HirClass):
            self._resolve_class_body(node)
        elif isinstance(node, HirVarDecl):
            self._resolve_type_exprs(node.type_annotation)
            if node.initializer:
                self._resolve_expr(node.initializer)
    
    def _resolve_function_body(self, func: HirFunction):
        prev_scope = self._current_scope
        prev_function = self._current_function
        func.scope = HirScope(parent=prev_scope)
        self._current_scope = func.scope
        self._current_function = func
        
        for param in func.params:
            self._resolve_type_exprs(param.type_annotation)
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            self._current_scope.define(param.name, decl)
        self._resolve_type_exprs(func.return_type)
        
        if 'overload' in func.decorators:
            func._is_overload = True
        
        for stmt in func.body:
            self._resolve_stmt(stmt)
        
        # Capture outer variables referenced in nested functions
        self._collect_captures(func)
        
        self._current_function = prev_function
        self._current_scope = prev_scope
    
    def _resolve_class_body(self, cls: HirClass):
        prev_scope = self._current_scope
        cls.scope = HirScope(parent=prev_scope)
        self._current_scope = cls.scope
        
        for member in cls.members:
            if isinstance(member, HirFunction):
                self._register_function_binding(cls.scope, member)
        
        for member in cls.members:
            if isinstance(member, HirFunction):
                self._resolve_function_body(member)
        
        self._current_scope = prev_scope

    def _validate_non_module_function(self, func: HirFunction, *, context: str):
        source_name = func.source_name or func.name
        if context == "local function":
            if 'overload' in func.decorators:
                raise NameResolutionError(f"@overload function {source_name} must be defined at module or class level")
            if func.generic_params:
                raise NameResolutionError(f"Generic function {source_name} must be defined at module or class level")
            if func.return_type is None:
                raise NameResolutionError(f"Local function {source_name} must have an explicit return type")
            for param in func.params:
                if param.type_annotation is None:
                    raise NameResolutionError(f"Local function {source_name} parameter {param.name} must have an explicit type")
            existing = self._current_scope.lookup_local(source_name)
            if isinstance(existing, HirFunction):
                raise NameResolutionError(f"Local function {source_name} cannot redefine another local function")
    
    def _resolve_var_decl(self, decl: HirVarDecl):
        self._resolve_type_exprs(decl.type_annotation)
        existing = self._current_scope.lookup(decl.name)
        if existing and existing is not decl:
            # Variable already defined in this scope → this is an assignment
            # We'll handle this as an assignment in the MIR lowerer
            decl._is_redefinition = True
            decl._redefined_target = existing
        else:
            self._current_scope.define(decl.name, decl)
        if decl.initializer:
            self._resolve_expr(decl.initializer)
            self._resolve_lambda_alias_initializer(decl.initializer)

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
            self._resolve_expr(stmt.cond)
            for cond, _body in stmt.elif_clauses:
                self._resolve_expr(cond)
            self._check_if_outer_read_local_write_ambiguity(stmt)
            for s in stmt.then_body: self._resolve_stmt(s)
            for cond, body in stmt.elif_clauses:
                for s in body: self._resolve_stmt(s)
            if stmt.else_body:
                for s in stmt.else_body: self._resolve_stmt(s)
        elif isinstance(stmt, HirWhile):
            self._resolve_expr(stmt.cond)
            for s in stmt.body: self._resolve_stmt(s)
        elif isinstance(stmt, HirFor):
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
            for s in stmt.body: self._resolve_stmt(s)
            self._current_scope = prev
        elif isinstance(stmt, HirTry):
            self._check_try_outer_read_local_write_ambiguity(stmt)
            for s in stmt.body: self._resolve_stmt(s)
            catch_decls = []
            for exc_type, as_name, body in stmt.catch_clauses:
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
                for s in body: self._resolve_stmt(s)
                self._current_scope = prev
            stmt._catch_decls = catch_decls
        elif isinstance(stmt, HirRaise):
            if stmt.expr:
                self._resolve_expr(stmt.expr)
        elif isinstance(stmt, HirNonlocal):
            for name in stmt.names:
                target = self._current_scope.parent.lookup(name) if self._current_scope.parent else None
                if target:
                    self._current_scope.define(name, target)
                    if isinstance(target, HirVarDecl) and isinstance(self._current_function, HirFunction):
                        if target not in self._current_function.captured_vars:
                            self._current_function.captured_vars.append(target)
                        if target not in self._current_function.captured_by_ref:
                            self._current_function.captured_by_ref.append(target)
        elif isinstance(stmt, HirGlobal):
            for name in stmt.names:
                target = self._module_scope.lookup_local(name)
                if target is None:
                    raise NameResolutionError(f"global variable {name} is not defined at module level")
                if not isinstance(target, HirVarDecl):
                    raise NameResolutionError(f"global {name} does not name a module variable")
                self._current_scope.define(name, target)
        elif isinstance(stmt, HirFunction):
            # Local functions are ordinary local bindings. They do not
            # participate in overload sets; if they share an outer name,
            # they shadow that outer binding for this function scope.
            self._validate_non_module_function(stmt, context="local function")
            source_name = stmt.source_name or stmt.name
            stmt._local_function = True
            self._current_scope.define(source_name, stmt)
            self._resolve_function_body(stmt)
