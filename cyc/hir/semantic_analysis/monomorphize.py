"""Template/generic monomorphization pass.

Creates concrete instances of generic functions when called with
specific type arguments. Uses lazy instantiation — only creates
instances for types actually used at call sites.
"""

import copy
from dataclasses import field

from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirExprStmt,
    HirExpression,
    HirFor,
    HirFunction,
    HirGenericClassType,
    HirIListType,
    HirIf,
    HirListType,
    HirLiteral,
    HirMatch,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirParam,
    HirPrimitiveType,
    HirRefType,
    HirReturn,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    HirWhile,
    PrimitiveKind,
)


class Monomorphizer:
    """Monorphizes generic functions at call sites."""
    
    def __init__(self):
        self._instances: dict[str, HirFunction] = {}  # (func_name, type_key) → instance
    
    def process(self, module: HirModule) -> HirModule:
        """Scan module for generic calls and monomorphize."""
        new_funcs = []
        for decl in module.declarations:
            if isinstance(decl, HirFunction):
                instances = self._find_and_monomorphize(decl, module)
                new_funcs.extend(instances)
        
        for func in new_funcs:
            names = [d.name for d in module.declarations if hasattr(d, 'name')]
            if func.name not in names:
                module.declarations.append(func)
        
        return module
    
    def _find_and_monomorphize(self, func: HirFunction, module: HirModule) -> list[HirFunction]:
        """Find generic calls in function body and create instances."""
        instances = []
        for stmt in func.body:
            self._scan_stmt(stmt, instances, module)
        return instances
    
    def _scan_stmt(self, stmt, instances, module):
        if isinstance(stmt, HirExprStmt):
            self._scan_expr(stmt.expr, instances, module)
        elif isinstance(stmt, HirReturn):
            if stmt.value:
                self._scan_expr(stmt.value, instances, module)
        elif isinstance(stmt, HirVarDecl):
            if stmt.initializer:
                self._scan_expr(stmt.initializer, instances, module)
        elif isinstance(stmt, HirAssign):
            self._scan_expr(stmt.value, instances, module)
        elif isinstance(stmt, HirIf):
            self._scan_expr(stmt.cond, instances, module)
            for s in stmt.then_body: self._scan_stmt(s, instances, module)
            for _, body in stmt.elif_clauses:
                for s in body: self._scan_stmt(s, instances, module)
            if stmt.else_body:
                for s in stmt.else_body: self._scan_stmt(s, instances, module)
        elif isinstance(stmt, HirMatch):
            self._scan_expr(stmt.subject, instances, module)
            for case in stmt.cases:
                if case.pattern_expr is not None:
                    self._scan_expr(case.pattern_expr, instances, module)
                if case.guard is not None:
                    self._scan_expr(case.guard, instances, module)
                for s in case.body:
                    self._scan_stmt(s, instances, module)
        elif isinstance(stmt, HirWhile):
            self._scan_expr(stmt.cond, instances, module)
            for s in stmt.body: self._scan_stmt(s, instances, module)
        elif isinstance(stmt, HirFor):
            self._scan_expr(stmt.iterable, instances, module)
            for s in stmt.body: self._scan_stmt(s, instances, module)
    
    def _scan_expr(self, expr, instances, module):
        if isinstance(expr, HirCall):
            if isinstance(expr.callee, HirNameRef):
                target = expr.resolved_func or expr.callee.resolved_def
                if isinstance(target, HirFunction) and any(p.is_args for p in target.params):
                    instance = self._get_or_create_varargs_instance(target, expr.args, expr.kwargs)
                    if instance and instance.name not in [d.name for d in module.declarations if hasattr(d, 'name')]:
                        instances.append(instance)
                    if instance:
                        expr.resolved_func = instance
                        expr.callee.resolved_def = instance
                        expr.callee.name = instance.name
                        expr.kwargs = {}
                elif isinstance(target, HirFunction) and target.generic_params:
                    type_args = self._infer_type_args(target, expr.args)
                    if type_args:
                        instance = self._get_or_create_instance(target, type_args)
                        if instance and instance.name not in [d.name for d in module.declarations if hasattr(d, 'name')]:
                            instances.append(instance)
                            expr.resolved_func = instance
                            expr.callee.resolved_def = instance
                            expr.callee.name = instance.name
            for arg in expr.args:
                self._scan_expr(arg, instances, module)
            for arg in expr.kwargs.values():
                self._scan_expr(arg, instances, module)
        elif isinstance(expr, HirBinOp):
            self._scan_expr(expr.left, instances, module)
            self._scan_expr(expr.right, instances, module)
        elif isinstance(expr, HirUnaryOp):
            self._scan_expr(expr.operand, instances, module)
    
    def _infer_type_args(self, func: HirFunction, args: list) -> dict[str, HirType] | None:
        """Infer concrete types for generic params from call args."""
        if len(func.generic_params) == 0:
            return None
        type_args = {}
        for i, gp in enumerate(func.generic_params):
            if i < len(args):
                arg = args[i]
                if isinstance(arg, HirLiteral):
                    k = arg.kind
                    if k == 'int': type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.INT64)
                    elif k == 'float': type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
                    elif k == 'bool': type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.BOOL)
                    elif k == 'str': type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.STR)
                elif isinstance(arg, HirNameRef) and arg.resolved_def:
                    if isinstance(arg.resolved_def, HirVarDecl) and arg.resolved_def.resolved_type:
                        type_args[gp.name] = arg.resolved_def.resolved_type
        return type_args if len(type_args) == len(func.generic_params) else None
    
    def _get_or_create_instance(self, func: HirFunction, type_args: dict[str, HirType]) -> HirFunction | None:
        """Get or create a monomorphized instance."""
        type_key = "_".join(str(v).replace(' ', '') for v in type_args.values())
        key = f"{func.name}_{type_key}"
        if key in self._instances:
            return self._instances[key]
        
        instance = copy.deepcopy(func)
        instance.name = key
        instance.generic_params = []
        instance.is_template = False
        instance.return_type = self._substitute_type_args(instance.return_type, type_args) if instance.return_type else None
        for param in instance.params:
            if param.type_annotation is not None:
                param.type_annotation = self._substitute_type_args(param.type_annotation, type_args)
        self._instances[key] = instance
        return instance

    def _substitute_type_args(self, typ: HirType, type_args: dict[str, HirType]) -> HirType:
        typ = copy.deepcopy(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in type_args:
            return copy.deepcopy(type_args[typ.name])
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [self._substitute_type_args(type_arg, type_args) for type_arg in typ.type_args]
            return typ
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType, HirTypeObjectType, HirListType, HirIListType, HirSetType)):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._substitute_type_args(typ.key, type_args)
            typ.value = self._substitute_type_args(typ.value, type_args)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [self._substitute_type_args(element, type_args) for element in typ.elements]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [self._substitute_type_args(member, type_args) for member in typ.members]
            return typ
        return typ

    def _get_or_create_varargs_instance(self, func: HirFunction, args: list[HirExpression], kwargs: dict[str, HirExpression] | None = None) -> HirFunction | None:
        kwargs = kwargs or {}
        vararg_index = next((i for i, p in enumerate(func.params) if p.is_args), None)
        if vararg_index is None:
            return None
        fixed_prefix = func.params[:vararg_index]
        vararg_args = args[vararg_index:]
        type_key = "_".join(self._type_key(getattr(arg, 'resolved_type', None)) for arg in vararg_args) or "empty"
        kw_key = "_".join(f"{name}_{self._expr_key(value)}" for name, value in sorted(kwargs.items()))
        key = f"{func.name}__va_{len(vararg_args)}_{type_key}" + (f"__kw_{kw_key}" if kw_key else "")
        if key in self._instances:
            return self._instances[key]

        instance = copy.deepcopy(func)
        vararg_name = func.params[vararg_index].name
        generated_params = [
            HirParam(name=f"_{vararg_name}_{i}", type_annotation=getattr(arg, 'resolved_type', None))
            for i, arg in enumerate(vararg_args)
        ]
        post_defaults = {p.name: copy.deepcopy(p.default) for p in func.params[vararg_index + 1:] if p.default is not None}
        for name, value in kwargs.items():
            if name in post_defaults:
                post_defaults[name] = copy.deepcopy(value)
            elif not any(p.name == name for p in fixed_prefix):
                raise ValueError(f"Unknown keyword argument {name} for {func.name}")
        instance.name = key
        instance.params = copy.deepcopy(fixed_prefix) + generated_params
        instance.generic_params = []
        instance.is_template = False
        instance._varargs_instance = True
        instance._varargs_template = func
        instance.body = self._rewrite_varargs_body(instance.body, vararg_name, generated_params, post_defaults, func.name)
        for stmt in instance.body:
            self._clear_inferred(stmt)
        self._instances[key] = instance
        return instance

    def _rewrite_varargs_body(self, body, vararg_name: str, generated_params: list[HirParam], defaults: dict[str, HirExpression], func_name: str):
        rewritten = []
        for stmt in body:
            if isinstance(stmt, HirFor) and isinstance(stmt.iterable, HirNameRef) and stmt.iterable.name == vararg_name:
                for i, param in enumerate(generated_params):
                    loop_body = copy.deepcopy(stmt.body)
                    if func_name == 'print':
                        loop_body = self._without_print_sep(loop_body)
                        if i > 0 and 'sep' in defaults:
                            rewritten.append(HirExprStmt(expr=HirCall(callee=HirNameRef(name='_print'), args=[copy.deepcopy(defaults['sep'])])))
                    replacement = HirNameRef(name=param.name)
                    replacement.resolved_type = param.type_annotation
                    for inner in loop_body:
                        rewritten.append(self._substitute_names(inner, {stmt.target: replacement, **defaults}))
            else:
                rewritten.append(self._substitute_names(copy.deepcopy(stmt), defaults))
        return rewritten

    def _without_print_sep(self, body):
        result = []
        for stmt in body:
            if isinstance(stmt, HirExprStmt) and isinstance(stmt.expr, HirCall):
                call = stmt.expr
                if isinstance(call.callee, HirNameRef) and call.callee.name == '_print' and len(call.args) == 1:
                    arg = call.args[0]
                    if isinstance(arg, HirNameRef) and arg.name == 'sep':
                        continue
            result.append(stmt)
        return result

    def _substitute_names(self, node, replacements: dict[str, HirExpression]):
        if isinstance(node, HirNameRef) and node.name in replacements:
            return copy.deepcopy(replacements[node.name])
        if isinstance(node, HirVarDecl):
            if node.initializer:
                node.initializer = self._substitute_names(node.initializer, replacements)
            return node
        if isinstance(node, HirAssign):
            node.target = self._substitute_names(node.target, replacements)
            node.value = self._substitute_names(node.value, replacements)
            return node
        if isinstance(node, HirReturn):
            if node.value:
                node.value = self._substitute_names(node.value, replacements)
            return node
        if isinstance(node, HirExprStmt):
            node.expr = self._substitute_names(node.expr, replacements)
            return node
        if isinstance(node, HirCall):
            node.callee = self._substitute_names(node.callee, replacements)
            node.args = [self._substitute_names(arg, replacements) for arg in node.args]
            node.kwargs = {name: self._substitute_names(arg, replacements) for name, arg in node.kwargs.items()}
            return node
        if isinstance(node, HirNewExpr):
            if node.placement is not None:
                node.placement = self._substitute_names(node.placement, replacements)
            node.args = [self._substitute_names(arg, replacements) for arg in node.args]
            node.kwargs = {name: self._substitute_names(arg, replacements) for name, arg in node.kwargs.items()}
            return node
        if isinstance(node, HirAttr):
            node.obj = self._substitute_names(node.obj, replacements)
            return node
        if isinstance(node, HirBinOp):
            node.left = self._substitute_names(node.left, replacements)
            node.right = self._substitute_names(node.right, replacements)
            return node
        if isinstance(node, HirUnaryOp):
            node.operand = self._substitute_names(node.operand, replacements)
            return node
        if isinstance(node, HirIf):
            node.cond = self._substitute_names(node.cond, replacements)
            node.then_body = [self._substitute_names(s, replacements) for s in node.then_body]
            node.elif_clauses = [(self._substitute_names(c, replacements), [self._substitute_names(s, replacements) for s in b]) for c, b in node.elif_clauses]
            if node.else_body:
                node.else_body = [self._substitute_names(s, replacements) for s in node.else_body]
            return node
        if isinstance(node, HirMatch):
            node.subject = self._substitute_names(node.subject, replacements)
            for case in node.cases:
                self._substitute_match_pattern_names(case, replacements)
                if case.guard is not None:
                    case.guard = self._substitute_names(case.guard, replacements)
                case.body = [self._substitute_names(s, replacements) for s in case.body]
            return node
        return node

    def _substitute_match_pattern_names(self, case, replacements) -> None:
        if case.pattern_expr is not None:
            case.pattern_expr = self._substitute_names(case.pattern_expr, replacements)
        for element in getattr(case, "pattern_elements", []):
            self._substitute_match_pattern_names(element, replacements)
        for field in getattr(case, "pattern_fields", []):
            self._substitute_match_pattern_names(field, replacements)

    def _type_key(self, typ) -> str:
        if typ is None:
            return 'unknown'
        return str(typ).replace(' ', '').replace('[', '').replace(']', '').replace(',', '_')

    def _expr_key(self, expr) -> str:
        if isinstance(expr, HirLiteral):
            return f"{expr.kind}_{repr(expr.value)}".replace(' ', '').replace('/', '_').replace('\\', 'bs')
        return self._type_key(getattr(expr, 'resolved_type', None))

    def _clear_inferred(self, node):
        if isinstance(node, HirExpression):
            node.resolved_type = None
        if isinstance(node, HirNameRef):
            node.resolved_def = None
        for value in getattr(node, '__dict__', {}).values():
            if isinstance(value, HirNode):
                self._clear_inferred(value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, HirNode):
                        self._clear_inferred(item)
                    elif isinstance(item, tuple):
                        for part in item:
                            if isinstance(part, HirNode):
                                self._clear_inferred(part)
                            elif isinstance(part, list):
                                for nested in part:
                                    if isinstance(nested, HirNode):
                                        self._clear_inferred(nested)
