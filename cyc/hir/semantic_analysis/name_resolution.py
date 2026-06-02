"""Name resolution and overload entry preparation."""

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import *
from cyc.hir.overloader import ImportBinding, ScopeBinding, apply_binding_to_scope


# ============================================================
# Name Resolver
# ============================================================

class NameResolutionError(Exception):
    def __init__(self, msg: str):
        super().__init__(f"Name resolution error: {msg}")


class NameResolver:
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
        
        # Pass 1: declare top-level imports and declarations in source order.
        for decl in getattr(module, "body", module.declarations):
            self._declare_top_level(module, decl)
        
        # Pass 2: resolve function/class bodies
        for decl in module.declarations:
            self._resolve_decl_body(decl)
        
        return module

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
            self._resolve_function_body(node)
        elif isinstance(node, HirClass):
            self._resolve_class_body(node)
        elif isinstance(node, HirVarDecl):
            if node.initializer:
                self._resolve_expr(node.initializer)
    
    def _resolve_function_body(self, func: HirFunction):
        prev_scope = self._current_scope
        func.scope = HirScope(parent=prev_scope)
        self._current_scope = func.scope
        
        for param in func.params:
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            self._current_scope.define(param.name, decl)
        
        if 'overload' in func.decorators:
            func._is_overload = True
        
        for stmt in func.body:
            self._resolve_stmt(stmt)
        
        # Capture outer variables referenced in nested functions
        self._collect_captures(func)
        
        self._current_scope = prev_scope
    
    def _collect_captures(self, func: HirFunction):
        """Scan function body for nested functions and capture outer refs."""
        for stmt in func.body:
            if isinstance(stmt, HirFunction):
                self._find_outer_refs(stmt, func)
    
    def _find_outer_refs(self, nested: HirFunction, enclosing: HirFunction):
        """Find references to outer scope variables in a nested function."""
        for stmt in nested.body:
            self._scan_for_outer(stmt, nested, enclosing)
    
    def _scan_for_outer(self, node, nested_func, enclosing_func):
        """Scan a node for outer variable references."""
        if isinstance(node, HirReturn):
            if node.value:
                self._scan_for_outer(node.value, nested_func, enclosing_func)
        elif isinstance(node, HirExprStmt):
            self._scan_for_outer(node.expr, nested_func, enclosing_func)
        elif isinstance(node, HirAssign):
            self._scan_for_outer(node.target, nested_func, enclosing_func)
            self._scan_for_outer(node.value, nested_func, enclosing_func)
        elif isinstance(node, HirVarDecl):
            if node.initializer:
                self._scan_for_outer(node.initializer, nested_func, enclosing_func)
        elif isinstance(node, HirIf):
            self._scan_for_outer(node.cond, nested_func, enclosing_func)
            for s in node.then_body: self._scan_for_outer(s, nested_func, enclosing_func)
            for _, body in node.elif_clauses:
                for s in body: self._scan_for_outer(s, nested_func, enclosing_func)
            if node.else_body:
                for s in node.else_body: self._scan_for_outer(s, nested_func, enclosing_func)
        elif isinstance(node, HirWhile):
            self._scan_for_outer(node.cond, nested_func, enclosing_func)
            for s in node.body: self._scan_for_outer(s, nested_func, enclosing_func)
        elif isinstance(node, HirNameRef):
            if node.resolved_def:
                defn = node.resolved_def
                if isinstance(defn, HirVarDecl):
                    # Check if defined in nested function's own scope (params or local)
                    is_local = False
                    if nested_func.scope:
                        if defn.name in nested_func.scope.symbols:
                            if nested_func.scope.symbols[defn.name] is defn:
                                is_local = True
                    if not is_local and defn not in nested_func.captured_vars:
                        nested_func.captured_vars.append(defn)
        elif isinstance(node, HirBinOp):
            self._scan_for_outer(node.left, nested_func, enclosing_func)
            self._scan_for_outer(node.right, nested_func, enclosing_func)
        elif isinstance(node, HirCall):
            self._scan_for_outer(node.callee, nested_func, enclosing_func)
            for arg in node.args:
                self._scan_for_outer(arg, nested_func, enclosing_func)
            for arg in node.kwargs.values():
                self._scan_for_outer(arg, nested_func, enclosing_func)
        elif isinstance(node, HirTupleLiteral):
            for element in node.elements:
                self._scan_for_outer(element, nested_func, enclosing_func)
        elif isinstance(node, HirFunction):
            self._find_outer_refs(node, enclosing_func)
    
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
            self._resolve_expr(stmt.target)
            self._resolve_expr(stmt.value)
        elif isinstance(stmt, HirIf):
            self._resolve_expr(stmt.cond)
            for s in stmt.then_body: self._resolve_stmt(s)
            for cond, body in stmt.elif_clauses:
                self._resolve_expr(cond)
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
        elif isinstance(stmt, HirGlobal):
            scope = self._current_scope
            while scope.parent:
                scope = scope.parent
            for name in stmt.names:
                target = scope.lookup(name)
                if target:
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
    
    def _resolve_expr(self, expr: HirExpression):
        expr.scope = self._current_scope
        if isinstance(expr, HirNameRef):
            target = self._current_scope.lookup(expr.name)
            if target:
                expr.resolved_def = target
        elif isinstance(expr, HirBinOp):
            self._resolve_expr(expr.left)
            self._resolve_expr(expr.right)
        elif isinstance(expr, HirUnaryOp):
            self._resolve_expr(expr.operand)
        elif isinstance(expr, HirCall):
            self._resolve_expr(expr.callee)
            for arg in expr.args:
                self._resolve_expr(arg)
            for arg in expr.kwargs.values():
                self._resolve_expr(arg)
        elif isinstance(expr, HirTupleLiteral):
            for element in expr.elements:
                self._resolve_expr(element)
        elif isinstance(expr, HirListLiteral):
            for element in expr.elements:
                self._resolve_expr(element)
        elif isinstance(expr, HirSetLiteral):
            for element in expr.elements:
                self._resolve_expr(element)
        elif isinstance(expr, HirDictLiteral):
            for key, value in expr.entries:
                self._resolve_expr(key)
                self._resolve_expr(value)
        elif isinstance(expr, HirArrayConsExpr):
            for element in expr.elements:
                self._resolve_expr(element)
        elif isinstance(expr, HirLiteral):
            pass
        elif isinstance(expr, HirTernary):
            self._resolve_expr(expr.cond)
            self._resolve_expr(expr.true_val)
            self._resolve_expr(expr.false_val)
        elif isinstance(expr, HirSubscript):
            self._resolve_expr(expr.obj)
            self._resolve_expr(expr.index)
        elif isinstance(expr, HirSlice):
            if expr.start:
                self._resolve_expr(expr.start)
            if expr.stop:
                self._resolve_expr(expr.stop)
            if expr.step:
                self._resolve_expr(expr.step)
        elif isinstance(expr, HirAttr):
            self._resolve_expr(expr.obj)
        elif isinstance(expr, HirVarDecl):
            self._resolve_var_decl(expr)
        elif isinstance(expr, HirRefExpr):
            self._resolve_expr(expr.target)
        elif isinstance(expr, HirCrefExpr):
            self._resolve_expr(expr.target)
        elif isinstance(expr, HirCrefLoadExpr):
            self._resolve_expr(expr.source)
        elif isinstance(expr, HirVrefExpr):
            self._resolve_expr(expr.target)
        elif isinstance(expr, HirVariantConsExpr):
            self._resolve_expr(expr.value)
        elif isinstance(expr, HirUnsafeCastExpr):
            self._resolve_expr(expr.value)
        elif isinstance(expr, HirNewExpr):
            for arg in expr.args:
                self._resolve_expr(arg)
            for arg in expr.kwargs.values():
                self._resolve_expr(arg)
        elif isinstance(expr, HirIsinstance):
            self._resolve_expr(expr.expr)
        elif isinstance(expr, HirTypeExpr):
            self._resolve_expr(expr.expr)
        elif isinstance(expr, HirHasattr):
            self._resolve_expr(expr.obj)
