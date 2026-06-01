"""HIR type inference and type checking."""

from cyc.hir.nodes import *
from cyc.hir.semantic_analysis.call_resolution import (
    lookup_method_overloads,
    lookup_module_decl,
    resolve_call_overload,
)
from cyc.hir.semantic_analysis.refs import CrefTypeSupportMixin
from cyc.hir.semantic_analysis.variant import VariantTypeSupportMixin
from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module

class TypeInferError(Exception):
    def __init__(self, msg: str):
        super().__init__(f"Type error: {msg}")


class TypeInferrer(CrefTypeSupportMixin, VariantTypeSupportMixin):
    """Infers types for all expressions and validates type constraints.
    
    Walks the HIR in post-order, computing types bottom-up.
    Also performs definite assignment analysis.
    """
    
    # Type promotion for binary ops (simplified)
    _BINOP_RESULT = {
        ('int64', 'int64'): PrimitiveKind.INT64,
        ('int64', 'float64'): PrimitiveKind.FLOAT64,
        ('float64', 'int64'): PrimitiveKind.FLOAT64,
        ('float64', 'float64'): PrimitiveKind.FLOAT64,
        ('bool', 'bool'): PrimitiveKind.BOOL,
        ('str', 'str'): PrimitiveKind.STR,
    }
    
    _COMPARE_RESULT = PrimitiveKind.BOOL
    _type_error_cls = TypeInferError
    
    def __init__(self):
        self._assigned: set[str] = set()  # definitely assigned variables
        self._mono_instances: list[HirFunction] = []  # monomorphized functions to register
        self._current_return_type: HirType | None = None
        self._classes: dict[str, HirClass] = {}
        self._grounding: GroundingSpace = grounding_for_module(None)
        self._module: HirModule | None = None
        self._module_assigned: set[str] = set()
        self._current_class: HirClass | None = None
        self._current_generic_params: list[HirGenericParam] = []
    
    def infer(self, module: HirModule):
        self._assigned = set()
        self._mono_instances = []
        self._module = module
        self._classes = {decl.name: decl for decl in module.declarations if isinstance(decl, HirClass)}
        self._grounding = grounding_for_module(module.name)
        self._module_assigned = {
            decl.name for decl in module.declarations if isinstance(decl, HirVarDecl)
        }
        for decl in module.declarations:
            if isinstance(decl, HirVarDecl):
                self._assigned.add(decl.name)
        for decl in module.declarations:
            self._infer_decl(decl)
        # Register monomorphized instances
        for func in self._mono_instances:
            if func.name not in [d.name for d in module.declarations if hasattr(d, 'name')]:
                module.declarations.append(func)
        return module
    
    def _infer_decl(self, node: HirNode):
        if isinstance(node, HirFunction):
            self._infer_function(node)
        elif isinstance(node, HirClass):
            self._infer_class(node)
        elif isinstance(node, HirVarDecl):
            self._infer_var_decl(node)
    
    def _infer_class(self, cls: HirClass):
        """Infer field types from __init__ and assign to class metadata."""
        prev_class = self._current_class
        self._current_class = cls
        fields: dict[str, HirType] = {}
        methods: dict[str, HirFunction] = {}
        functions = [member for member in cls.members if isinstance(member, HirFunction)]
        for member in functions:
            methods[member.source_name or member.name] = member
        for member in functions:
            if member.name == '__init__' or member.name.endswith('__init__'):
                self._infer_function(member)
                for stmt in member.body:
                    if isinstance(stmt, HirAssign):
                        target = stmt.target
                        if isinstance(target, HirAttr) and isinstance(target.obj, HirNameRef) and target.obj.name == 'self':
                            fields[target.name] = stmt.value.resolved_type
        cls._field_types = fields
        cls._method_defs = methods
        for member in functions:
            if not (member.name == '__init__' or member.name.endswith('__init__')):
                self._infer_function(member)
        self._current_class = prev_class

    def _infer_function(self, func: HirFunction):
        prev_return_type = self._current_return_type
        prev_assigned = self._assigned
        prev_grounding = self._grounding
        prev_generic_params = self._current_generic_params
        self._current_return_type = self._resolve_type(func.return_type) if func.return_type else None
        self._assigned = set(self._module_assigned)
        self._current_generic_params = func.generic_params
        if getattr(func, '_builtin_module', None):
            self._grounding = grounding_for_module(func._builtin_module)
        elif func.name.startswith('print__va_'):
            self._grounding = grounding_for_module(func.name)
        for param in func.params:
            if param.default is not None:
                self._infer_expr(param.default)
                if param.type_annotation:
                    param_type = self._resolve_type(param.type_annotation)
                    param.default = self._coerce_argument_expr(param.default, param_type)
                    self._check_assignable(param_type, param.default.resolved_type)
            self._assigned.add(param.name)
        for stmt in func.body:
            self._infer_stmt(stmt)
        self._current_return_type = prev_return_type
        self._assigned = prev_assigned
        self._grounding = prev_grounding
        self._current_generic_params = prev_generic_params
    
    def _infer_var_decl(self, decl: HirVarDecl):
        if getattr(decl, '_is_redefinition', False):
            target = getattr(decl, '_redefined_target', None)
            if decl.initializer:
                self._infer_expr(decl.initializer)
                if isinstance(target, HirVarDecl) and target.resolved_type:
                    if isinstance(self._resolve_type(target.resolved_type), HirCrefType):
                        raise TypeInferError(f"Cannot reassign cref variable {decl.name}")
                    if self._is_variant_target(target.resolved_type) and not isinstance(decl.initializer, HirVariantConsExpr):
                        decl.initializer = self._box_variant_expr(target.resolved_type, decl.initializer)
                    self._check_assignable(target.resolved_type, decl.initializer.resolved_type)
                    decl.resolved_type = target.resolved_type
                self._assigned.add(decl.name)
            return

        if decl.initializer:
            self._infer_expr(decl.initializer)
            inferred = decl.initializer.resolved_type
            if decl.type_annotation and inferred:
                decl_type = self._resolve_type(decl.type_annotation)
                if self._is_variant_target(decl_type) and not isinstance(decl.initializer, HirVariantConsExpr):
                    decl.initializer = self._box_variant_expr(decl_type, decl.initializer)
                    inferred = decl.initializer.resolved_type
                self._check_assignable(decl.type_annotation, inferred)
                if isinstance(decl.initializer, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
                    resolved_decl = decl_type
                    if isinstance(resolved_decl, HirListType):
                        decl.initializer.resolved_type = resolved_decl
                    elif isinstance(resolved_decl, HirDictType):
                        decl.initializer.resolved_type = resolved_decl
                    elif isinstance(resolved_decl, HirSetType):
                        decl.initializer.resolved_type = resolved_decl
            decl.resolved_type = decl.type_annotation or inferred
            self._assigned.add(decl.name)
        elif decl.type_annotation:
            decl.resolved_type = self._resolve_type(decl.type_annotation)
    
    def _infer_stmt(self, stmt: HirStatement):
        if isinstance(stmt, HirVarDecl):
            self._infer_var_decl(stmt)
        elif isinstance(stmt, HirReturn):
            if stmt.value:
                self._infer_expr(stmt.value)
                if self._current_return_type:
                    stmt.value = self._coerce_cref_rvalue(stmt.value, self._current_return_type)
                    if self._is_variant_target(self._current_return_type) and not isinstance(stmt.value, HirVariantConsExpr):
                        stmt.value = self._box_variant_expr(self._current_return_type, stmt.value)
                    self._check_assignable(self._current_return_type, stmt.value.resolved_type)
            elif self._current_return_type and not self._is_none_type(self._current_return_type):
                raise TypeInferError(f"Cannot return None from function returning {self._current_return_type}")
        elif isinstance(stmt, HirExprStmt):
            self._infer_expr(stmt.expr)
        elif isinstance(stmt, HirAssign):
            self._infer_expr(stmt.value)
            self._check_writable_target(stmt.target)
            if isinstance(stmt.target, HirNameRef):
                target = stmt.target.resolved_def
                if isinstance(target, HirVarDecl) and target.resolved_type:
                    if isinstance(self._resolve_type(target.resolved_type), HirCrefType):
                        raise TypeInferError(f"Cannot reassign cref variable {stmt.target.name}")
                    if self._is_variant_target(target.resolved_type) and not isinstance(stmt.value, HirVariantConsExpr):
                        stmt.value = self._box_variant_expr(target.resolved_type, stmt.value)
                    self._check_assignable(target.resolved_type, stmt.value.resolved_type)
                self._assigned.add(stmt.target.name)
            elif isinstance(stmt.target, HirTupleLiteral):
                if not isinstance(stmt.value.resolved_type, HirTupleType):
                    raise TypeInferError("Cannot destructure non-tuple value")
                if len(stmt.target.elements) != len(stmt.value.resolved_type.elements):
                    raise TypeInferError("Tuple destructuring arity mismatch")
                for target_expr, value_type in zip(stmt.target.elements, stmt.value.resolved_type.elements):
                    if isinstance(target_expr, HirNameRef):
                        target = target_expr.resolved_def
                        if isinstance(target, HirVarDecl) and target.resolved_type:
                            self._check_assignable(target.resolved_type, value_type)
                        self._assigned.add(target_expr.name)
                    elif isinstance(target_expr, HirAttr):
                        self._infer_expr(target_expr.obj)
                    elif isinstance(target_expr, HirCall):
                        self._infer_expr(target_expr.callee)
            elif isinstance(stmt.target, HirAttr):
                self._infer_expr(stmt.target.obj)
            elif isinstance(stmt.target, HirCall):
                self._infer_expr(stmt.target.callee)
            elif isinstance(stmt.target, HirSubscript):
                self._infer_expr(stmt.target)
                if isinstance(stmt.target.index, HirSlice):
                    target_type = self._resolve_type(stmt.target.resolved_type)
                    value_type = self._resolve_type(stmt.value.resolved_type)
                    if not isinstance(target_type, HirListType) or not isinstance(value_type, HirListType):
                        raise TypeInferError("Slice assignment currently requires list[T] = list[T]")
                    self._check_assignable(target_type, value_type)
                    self._check_simple_slice_assignment(stmt.target.index)
                    return
                self._check_assignable(stmt.target.resolved_type, stmt.value.resolved_type)
        elif isinstance(stmt, HirDel):
            self._infer_expr(stmt.target)
            target_type = self._resolve_type(stmt.target.resolved_type)
            if not isinstance(target_type, HirRefType):
                raise TypeInferError("del target must be ref[T]")
            inner = self._resolve_type(target_type.inner)
            if not isinstance(inner, HirUnresolvedType) or inner.name not in self._classes:
                raise TypeInferError("del currently supports only ref[class]")
        elif isinstance(stmt, HirIf):
            self._infer_expr(stmt.cond)
            for s in stmt.then_body: self._infer_stmt(s)
            for c, b in stmt.elif_clauses:
                self._infer_expr(c)
                for s in b: self._infer_stmt(s)
            if stmt.else_body:
                for s in stmt.else_body: self._infer_stmt(s)
        elif isinstance(stmt, HirWhile):
            self._infer_expr(stmt.cond)
            for s in stmt.body: self._infer_stmt(s)
        elif isinstance(stmt, HirFor):
            self._infer_expr(stmt.iterable)
            if self._is_enumerate_call(stmt.iterable):
                stmt.iterable.args[0] = self._coerce_cref_rvalue(stmt.iterable.args[0])
            else:
                stmt.iterable = self._coerce_cref_rvalue(stmt.iterable)
            iter_type = self._resolve_type(stmt.iterable.resolved_type)
            target_decls = getattr(stmt, '_target_decls', None) or ([getattr(stmt, '_target_decl', None)] if getattr(stmt, '_target_decl', None) is not None else [])
            if self._is_enumerate_call(stmt.iterable):
                if len(stmt.targets) != 2:
                    raise TypeInferError("enumerate(...) expects two loop targets")
                source_type = self._resolve_type(stmt.iterable.args[0].resolved_type)
                if not isinstance(source_type, (HirListType, HirArrayType, HirTupleType, HirDictType, HirSetType)):
                    raise TypeInferError("enumerate currently supports list[T], array[T, N], tuple[...], dict[K, V], and set[T]")
                if len(target_decls) >= 2:
                    target_decls[0].resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
                    target_decls[1].resolved_type = self._iterable_value_type(source_type)
            elif isinstance(iter_type, HirListType):
                if len(stmt.targets) != 1:
                    raise TypeInferError("for over list expects one target; use enumerate(list) for index and item")
                if target_decls:
                    target_decls[0].resolved_type = iter_type.inner
            elif isinstance(iter_type, HirDictType):
                if len(stmt.targets) != 1:
                    raise TypeInferError("for over dict expects one key target")
                if target_decls:
                    target_decls[0].resolved_type = iter_type.key
            elif isinstance(iter_type, HirSetType):
                if len(stmt.targets) != 1:
                    raise TypeInferError("for over set expects one element target")
                if target_decls:
                    target_decls[0].resolved_type = iter_type.inner
            elif isinstance(iter_type, HirArrayType):
                if len(stmt.targets) != 1:
                    raise TypeInferError("for over array expects one target")
                if target_decls:
                    target_decls[0].resolved_type = iter_type.inner
            elif isinstance(iter_type, HirTupleType):
                if len(stmt.targets) != 1:
                    raise TypeInferError("for over tuple expects one target")
                if target_decls:
                    target_decls[0].resolved_type = self._iterable_value_type(iter_type)
            elif len(stmt.targets) != 1:
                raise TypeInferError("generic for currently expects one target")
            for target in stmt.targets:
                self._assigned.add(target)  # loop variable is assigned
            for s in stmt.body: self._infer_stmt(s)
        elif isinstance(stmt, HirTry):
            for s in stmt.body: self._infer_stmt(s)
            for exc_type, as_name, body in stmt.catch_clauses:
                for s in body: self._infer_stmt(s)
        elif isinstance(stmt, HirRaise):
            pass  # no value to infer
        elif isinstance(stmt, HirNonlocal):
            pass
        elif isinstance(stmt, HirGlobal):
            pass
    
    def _infer_expr(self, expr: HirExpression):
        if expr.resolved_type is not None:
            return
        
        if isinstance(expr, HirNameRef):
            if expr.resolved_def and isinstance(expr.resolved_def, HirVarDecl):
                if expr.name not in self._assigned:
                    raise TypeInferError(f"Variable used before assignment: {expr.name}")
                expr.resolved_type = expr.resolved_def.resolved_type
                if expr.resolved_type is None and expr.name == 'self' and self._current_class is not None:
                    expr.resolved_type = HirUnresolvedType(name=self._current_class.name)
            elif expr.resolved_def and isinstance(expr.resolved_def, (HirFunction, HirClass, HirModule)):
                pass
            elif expr.name in {'range', 'StopIteration', 'len', 'enumerate'} or self._grounding.is_function(expr.name):
                pass
            else:
                raise TypeInferError(f"Undefined name: {expr.name}")
        elif isinstance(expr, HirLiteral):
            expr.resolved_type = self._literal_type(expr)
        elif isinstance(expr, HirBinOp):
            self._infer_expr(expr.left)
            self._infer_expr(expr.right)
            expr.left = self._coerce_cref_rvalue(expr.left)
            expr.right = self._coerce_cref_rvalue(expr.right)
            expr.resolved_type = self._binop_type(expr)
        elif isinstance(expr, HirUnaryOp):
            self._infer_expr(expr.operand)
            expr.resolved_type = expr.operand.resolved_type
        elif isinstance(expr, HirCall):
            self._infer_expr(expr.callee)
            for arg in expr.args:
                self._infer_expr(arg)
            for arg in expr.kwargs.values():
                self._infer_expr(arg)
            if not expr.args and not expr.kwargs:
                callee_type = self._resolve_type(expr.callee.resolved_type)
                if isinstance(callee_type, (HirRefType, HirCrefType)):
                    expr.resolved_type = callee_type.inner
                    if isinstance(callee_type, HirCrefType):
                        expr._readonly = True
                    return
            if isinstance(expr.callee, HirAttr):
                if self._resolve_module_attr_call(expr):
                    return
                obj_type = expr.callee.obj.resolved_type
                if isinstance(self._resolve_type(obj_type), HirCrefType):
                    if expr.callee.name not in {'contains'}:
                        raise TypeInferError("Cannot call non-const method through cref")
                    expr.callee.obj = self._coerce_cref_rvalue(expr.callee.obj)
                    obj_type = expr.callee.obj.resolved_type
                if isinstance(self._resolve_type(obj_type), HirListType) and expr.callee.name == 'append':
                    list_type = self._resolve_type(obj_type)
                    if len(expr.args) != 1 or expr.kwargs:
                        raise TypeInferError("list.append expects exactly one positional argument")
                    self._check_assignable(list_type.inner, expr.args[0].resolved_type)
                    expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
                    return
                if isinstance(self._resolve_type(obj_type), HirSetType) and expr.callee.name == 'add':
                    set_type = self._resolve_type(obj_type)
                    if len(expr.args) != 1 or expr.kwargs:
                        raise TypeInferError("set.add expects exactly one positional argument")
                    self._check_hashable_runtime_type(set_type.inner, "set element")
                    self._check_assignable(set_type.inner, expr.args[0].resolved_type)
                    expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
                    return
                if isinstance(self._resolve_type(obj_type), (HirDictType, HirSetType)) and expr.callee.name == 'contains':
                    if len(expr.args) != 1 or expr.kwargs:
                        raise TypeInferError(f"{expr.callee.name} expects exactly one positional argument")
                    collection_type = self._resolve_type(obj_type)
                    key_type = collection_type.key if isinstance(collection_type, HirDictType) else collection_type.inner
                    self._check_hashable_runtime_type(key_type, "dict key" if isinstance(collection_type, HirDictType) else "set element")
                    self._check_assignable(key_type, expr.args[0].resolved_type)
                    expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
                    return
                if isinstance(self._resolve_type(obj_type), (HirDictType, HirSetType)) and expr.callee.name == 'remove':
                    if len(expr.args) != 1 or expr.kwargs:
                        raise TypeInferError(f"{expr.callee.name} expects exactly one positional argument")
                    collection_type = self._resolve_type(obj_type)
                    key_type = collection_type.key if isinstance(collection_type, HirDictType) else collection_type.inner
                    self._check_hashable_runtime_type(key_type, "dict key" if isinstance(collection_type, HirDictType) else "set element")
                    self._check_assignable(key_type, expr.args[0].resolved_type)
                    expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
                    return
                primitive_method = self._primitive_method_target(obj_type, expr.callee.name)
                if primitive_method is not False:
                    if expr.args:
                        raise TypeInferError(f"Primitive method {expr.callee.name} takes no arguments")
                    expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.STR)
                elif isinstance(obj_type, (HirUnresolvedType, HirVrefType, HirRefType)):
                    method_owner_type = obj_type.inner if isinstance(obj_type, (HirVrefType, HirRefType)) else obj_type
                    cls = self._classes.get(method_owner_type.name) if isinstance(method_owner_type, HirUnresolvedType) else None
                    method = None
                    method_overloads = lookup_method_overloads(cls, expr.callee.name, self._classes) if cls else None
                    if method_overloads:
                        method = resolve_call_overload(
                            method_overloads,
                            f"{method_owner_type.name}.{expr.callee.name}",
                            expr,
                            resolve_type=self._resolve_type,
                            check_assignable=self._check_assignable,
                            skip_self=True,
                            error_type=TypeInferError,
                        )
                    if method is None:
                        method = getattr(cls, '_method_defs', {}).get(expr.callee.name) if cls else None
                    if method:
                        expr.resolved_func = method
                        params = method.params[1:] if method.params and method.params[0].name == 'self' else method.params
                        for arg_index, (param, arg) in enumerate(zip(params, expr.args)):
                            if param.type_annotation and arg.resolved_type:
                                param_type = self._resolve_type(param.type_annotation)
                                arg = self._coerce_argument_expr(arg, param_type)
                                expr.args[arg_index] = arg
                                self._check_assignable(param_type, arg.resolved_type)
                        expr.resolved_type = self._resolve_type(method.return_type) if method.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            elif isinstance(expr.callee, HirNameRef):
                target = expr.callee.resolved_def
                if expr.callee.name == 'len':
                    if len(expr.args) != 1 or expr.kwargs:
                        raise TypeInferError("len expects exactly one positional argument")
                    expr.args[0] = self._coerce_cref_rvalue(expr.args[0])
                    arg_type = self._resolve_type(expr.args[0].resolved_type)
                    if isinstance(arg_type, (HirListType, HirArrayType, HirTupleType, HirDictType, HirSetType)):
                        expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
                        return
                    raise TypeInferError(f"len is not supported for {arg_type}")
                if expr.callee.name == 'enumerate':
                    if len(expr.args) != 1 or expr.kwargs:
                        raise TypeInferError("enumerate expects exactly one positional argument")
                    expr.args[0] = self._coerce_cref_rvalue(expr.args[0])
                    arg_type = self._resolve_type(expr.args[0].resolved_type)
                    if isinstance(arg_type, (HirListType, HirArrayType, HirTupleType, HirDictType, HirSetType)):
                        expr.resolved_type = HirUnresolvedType(name='enumerate')
                        return
                    raise TypeInferError("enumerate currently supports list[T], array[T, N], tuple[...], dict[K, V], and set[T]")
                grounded_type = self._grounded_call_type(expr.callee.name)
                if grounded_type:
                    expr.resolved_type = grounded_type
                elif isinstance(target, HirFunction):
                    selected = target if getattr(target, '_local_function', False) else self._resolve_function_call(expr) or target
                    # Monomorphize if generic
                    if selected.generic_params:
                        type_args = self._infer_generic_args(selected, expr.args)
                        if type_args and not hasattr(selected, '_monomorphized'):
                            mono = self._monomorphize(selected, type_args)
                            if mono:
                                self._mono_instances.append(mono)
                                selected = mono
                    expr.resolved_func = selected
                    expr.callee.resolved_def = selected
                    self._complete_and_coerce_call_args(expr, selected)
                    expr.resolved_type = self._resolve_type(selected.return_type) if selected.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
                elif isinstance(target, HirClass):
                    expr.resolved_type = HirUnresolvedType(name=target.name)
                    expr.resolved_type._field_types = getattr(target, '_field_types', {})
                elif target is None and expr.callee.name not in {'range', 'StopIteration', 'len', 'enumerate'} and not self._grounding.is_function(expr.callee.name):
                    raise TypeInferError(f"Undefined function: {expr.callee.name}")
            if expr.resolved_type is None:
                expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        elif isinstance(expr, HirTernary):
            self._infer_expr(expr.cond)
            self._infer_expr(expr.true_val)
            self._infer_expr(expr.false_val)
            expr.resolved_type = expr.true_val.resolved_type
            if expr.true_val.resolved_type and expr.false_val.resolved_type:
                self._check_assignable(expr.true_val.resolved_type, expr.false_val.resolved_type)
        elif isinstance(expr, HirIsinstance):
            self._infer_expr(expr.expr)
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        elif isinstance(expr, HirTypeExpr):
            self._infer_expr(expr.expr)
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        elif isinstance(expr, HirHasattr):
            self._infer_expr(expr.obj)
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        elif isinstance(expr, HirRefExpr):
            if not self._is_lvalue_expr(expr.target):
                raise TypeInferError("ref(...) target must be an addressable lvalue")
            self._infer_expr(expr.target)
            expr.resolved_type = HirRefType(inner=expr.target.resolved_type or HirUnresolvedType(name="?"))
        elif isinstance(expr, HirCrefExpr):
            if not self._is_lvalue_expr(expr.target):
                raise TypeInferError("cref(...) target must be an addressable lvalue")
            self._infer_expr(expr.target)
            expr.resolved_type = HirCrefType(inner=expr.target.resolved_type or HirUnresolvedType(name="?"))
        elif isinstance(expr, HirCrefLoadExpr):
            self._infer_expr(expr.source)
            source_type = self._resolve_type(expr.source.resolved_type)
            if not isinstance(source_type, HirCrefType):
                raise TypeInferError(f"Cannot implicitly load non-cref value {source_type}")
            expr.resolved_type = source_type.inner
            expr._readonly = True
        elif isinstance(expr, HirVrefExpr):
            self._infer_expr(expr.target)
            target_type = self._resolve_type(expr.target_type)
            source_type = expr.target.resolved_type
            if isinstance(source_type, HirRefType):
                source_type = source_type.inner
            if source_type is not None:
                self._check_assignable(target_type, source_type)
            expr.target_type = target_type
            expr.resolved_type = HirVrefType(inner=target_type)
        elif isinstance(expr, HirUnsafeCastExpr):
            self._infer_expr(expr.value)
            expr.target_type = self._resolve_type(expr.target_type)
            if not isinstance(expr.target_type, HirRefType):
                raise TypeInferError("unsafe_cast target must be ref[T]")
            source_type = self._resolve_type(expr.value.resolved_type)
            if not isinstance(source_type, (HirUrefType, HirVrefType)):
                raise TypeInferError("unsafe_cast from non-uref/vref value is not supported")
            expr.resolved_type = expr.target_type
        elif isinstance(expr, HirNewExpr):
            target_type = self._resolve_type(expr.target_type)
            if not isinstance(target_type, HirUnresolvedType) or target_type.name not in self._classes:
                raise TypeInferError("new currently supports only class types")
            cls = self._classes[target_type.name]
            for arg in expr.args:
                self._infer_expr(arg)
            for arg in expr.kwargs.values():
                self._infer_expr(arg)

            fake_call = HirCall(callee=HirNameRef(name="__init__"), args=expr.args, kwargs=expr.kwargs)
            ctor = None
            overloads = lookup_method_overloads(cls, "__init__", self._classes)
            if overloads:
                ctor = resolve_call_overload(
                    overloads,
                    f"{target_type.name}.__init__",
                    fake_call,
                    resolve_type=self._resolve_type,
                    check_assignable=self._check_assignable,
                    skip_self=True,
                    error_type=TypeInferError,
                )
            if ctor is None:
                ctor = getattr(cls, '_method_defs', {}).get("__init__")
            if ctor:
                params = ctor.params[1:] if ctor.params and ctor.params[0].name == 'self' else ctor.params
                for arg_index, (param, arg) in enumerate(zip(params, expr.args)):
                    if param.type_annotation and arg.resolved_type:
                        param_type = self._resolve_type(param.type_annotation)
                        arg = self._coerce_argument_expr(arg, param_type)
                        expr.args[arg_index] = arg
                        self._check_assignable(param_type, arg.resolved_type)
                self._check_call_kwargs(ctor, fake_call)
                expr.resolved_ctor = ctor
            elif expr.args or expr.kwargs:
                raise TypeInferError(f"{target_type.name} has no __init__ accepting arguments")
            expr.target_type = target_type
            expr.resolved_type = HirRefType(inner=target_type)
        elif isinstance(expr, HirAttr):
            self._infer_expr(expr.obj)
            if isinstance(expr.obj, HirNameRef) and isinstance(expr.obj.resolved_def, HirModule):
                target = lookup_module_decl(expr.obj.resolved_def, expr.name)
                if isinstance(target, HirFunction):
                    expr.resolved_type = HirUnresolvedType(name='function')
                    return
                if isinstance(target, HirVarDecl):
                    expr.resolved_type = target.resolved_type or target.type_annotation
                    return
            obj_type = self._resolve_type(expr.obj.resolved_type)
            if isinstance(obj_type, (HirRefType, HirCrefType)):
                obj_type = self._resolve_type(obj_type.inner)
            if isinstance(obj_type, HirUnresolvedType):
                field_types = getattr(obj_type, '_field_types', {})
                if not field_types and obj_type.name in self._classes:
                    field_types = getattr(self._classes[obj_type.name], '_field_types', {})
                if expr.name in field_types:
                    expr.resolved_type = field_types[expr.name]
                    return
            expr.resolved_type = HirUnresolvedType(name='?')
        elif isinstance(expr, HirSubscript):
            self._infer_expr(expr.obj)
            self._infer_expr(expr.index)
            obj_type = self._resolve_type(expr.obj.resolved_type)
            if isinstance(obj_type, HirCrefType):
                expr.obj = self._coerce_cref_rvalue(expr.obj)
                obj_type = self._resolve_type(expr.obj.resolved_type)
            idx = expr.index
            if isinstance(idx, HirSlice):
                self._infer_slice(idx)
                if isinstance(obj_type, HirListType):
                    expr.resolved_type = obj_type
                    return
                raise TypeInferError(f"Slice subscript is not supported for {obj_type}")
            if isinstance(obj_type, HirListType):
                expr.resolved_type = obj_type.inner
            elif isinstance(obj_type, HirArrayType):
                expr.resolved_type = obj_type.inner
                if isinstance(idx, HirLiteral) and idx.kind == 'int':
                    size = self._resolve_array_size(obj_type.size)
                    if isinstance(size, int) and not (0 <= idx.value < size):
                        raise TypeInferError(f"Array index {idx.value} out of bounds for {obj_type}")
            elif isinstance(obj_type, HirSetType):
                raise TypeInferError("set[T] does not support subscript access; use 'value in set' or set.contains(value)")
            elif isinstance(obj_type, HirDictType):
                expr.resolved_type = obj_type.value
            elif isinstance(obj_type, HirTupleType) and isinstance(idx, HirLiteral) and idx.kind == 'int':
                if 0 <= idx.value < len(obj_type.elements):
                    expr.resolved_type = obj_type.elements[int(idx.value)]
                else:
                    raise TypeInferError(f"Tuple index {idx.value} out of bounds for {obj_type}")
            elif isinstance(obj_type, HirTupleType):
                raise TypeInferError("Tuple index must be a compile-time integer literal")
            else:
                expr.resolved_type = HirUnresolvedType(name='?')
        elif isinstance(expr, HirSlice):
            self._infer_slice(expr)
        elif isinstance(expr, HirArrayConsExpr):
            element_type = self._resolve_type(expr.element_type)
            for element in expr.elements:
                self._infer_expr(element)
                self._check_assignable(element_type, element.resolved_type)
            size = self._resolve_array_size(expr.size)
            if size == '...':
                size = len(expr.elements)
                expr.size = size
            if not isinstance(size, int):
                raise TypeInferError("Array size must be a compile-time integer")
            if size < 0:
                raise TypeInferError("Array size cannot be negative")
            if not expr.default_initialized and len(expr.elements) != size:
                raise TypeInferError(f"Array constructor expected {size} elements, got {len(expr.elements)}")
            expr.element_type = element_type
            expr.resolved_type = HirArrayType(inner=element_type, size=size)
        elif isinstance(expr, HirVariantConsExpr):
            self._infer_expr(expr.value)
            variant_type = self._resolve_type(expr.variant_type)
            if not isinstance(variant_type, HirVariantType):
                raise TypeInferError("variant constructor target must be variant[...]")
            selected_index = self._select_variant_member(variant_type, expr.value.resolved_type)
            if selected_index is None:
                raise TypeInferError(f"Cannot construct {variant_type} from {expr.value.resolved_type}")
            expr.variant_type = variant_type
            expr.selected_index = selected_index
            expr.resolved_type = variant_type
        elif isinstance(expr, HirListLiteral):
            elem_type = None
            for element in expr.elements:
                self._infer_expr(element)
                elem_type = elem_type or element.resolved_type
                if elem_type and element.resolved_type:
                    self._check_assignable(elem_type, element.resolved_type)
            expr.resolved_type = HirListType(inner=elem_type or HirUnresolvedType(name='?'))
        elif isinstance(expr, HirTupleLiteral):
            element_types = []
            for element in expr.elements:
                self._infer_expr(element)
                element_types.append(element.resolved_type or HirUnresolvedType(name='?'))
            expr.resolved_type = HirTupleType(elements=element_types)
        elif isinstance(expr, HirDictLiteral):
            key_type = None
            value_type = None
            for key, value in expr.entries:
                self._infer_expr(key)
                self._infer_expr(value)
                key_type = key_type or key.resolved_type
                value_type = value_type or value.resolved_type
                if key_type and key.resolved_type:
                    self._check_assignable(key_type, key.resolved_type)
                if value_type and value.resolved_type:
                    self._check_assignable(value_type, value.resolved_type)
            expr.resolved_type = HirDictType(
                key=key_type or HirUnresolvedType(name='?'),
                value=value_type or HirUnresolvedType(name='?'),
            )
            self._check_hashable_runtime_type(expr.resolved_type.key, "dict key")
        elif isinstance(expr, HirSetLiteral):
            elem_type = None
            for element in expr.elements:
                self._infer_expr(element)
                elem_type = elem_type or element.resolved_type
                if elem_type and element.resolved_type:
                    self._check_assignable(elem_type, element.resolved_type)
            expr.resolved_type = HirSetType(inner=elem_type or HirUnresolvedType(name='?'))
            self._check_hashable_runtime_type(expr.resolved_type.inner, "set element")
        elif isinstance(expr, HirVarDecl):
            self._infer_var_decl(expr)
    
    def _literal_type(self, lit: HirLiteral) -> HirType:
        if lit.kind == 'int':
            return HirPrimitiveType(kind=PrimitiveKind.INT64)
        elif lit.kind == 'float':
            return HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
        elif lit.kind == 'str':
            return HirPrimitiveType(kind=PrimitiveKind.STR)
        elif lit.kind == 'bool':
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)
        elif lit.kind == 'none':
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        return HirPrimitiveType(kind=PrimitiveKind.INT64)
    
    def _binop_type(self, expr: HirBinOp) -> HirType:
        lt = expr.left.resolved_type
        rt = expr.right.resolved_type
        
        if lt is None or rt is None:
            return HirPrimitiveType(kind=PrimitiveKind.INT64)
        
        lk = self._kind_name(lt)
        rk = self._kind_name(rt)
        
        # Comparison and membership operators → bool
        if expr.op in ('==', '!=', '<', '>', '<=', '>=', 'in', 'notin', 'not in'):
            if expr.op in ('in', 'notin', 'not in'):
                container = self._resolve_type(rt)
                if isinstance(container, HirDictType):
                    self._check_hashable_runtime_type(container.key, "dict key")
                    self._check_assignable(container.key, lt)
                elif isinstance(container, HirSetType):
                    self._check_hashable_runtime_type(container.inner, "set element")
                    self._check_assignable(container.inner, lt)
                else:
                    raise TypeInferError(f"Membership is not supported for {rt}")
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)
        
        # Logical operators → bool
        if expr.op in ('and', 'or'):
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)

        if isinstance(lt, HirRefType) or isinstance(rt, HirRefType):
            if isinstance(lt, HirRefType) and isinstance(rt, HirPrimitiveType) and rt.kind == PrimitiveKind.INT64 and expr.op in ('+', '-'):
                return lt
            if isinstance(lt, HirRefType) and isinstance(rt, HirRefType) and expr.op == '-':
                if self._resolve_type(lt.inner) != self._resolve_type(rt.inner):
                    raise TypeInferError(f"Cannot subtract refs with different element types: {lt} - {rt}")
                return HirPrimitiveType(kind=PrimitiveKind.INT64)
            raise TypeInferError(f"Unsupported ref pointer operator {lt} {expr.op} {rt}")
        if isinstance(lt, (HirCrefType, HirVrefType)) or isinstance(rt, (HirCrefType, HirVrefType)):
            raise TypeInferError(f"Unsupported pointer operator {lt} {expr.op} {rt}")

        method_name = self._operator_method_name(expr.op)
        if method_name and isinstance(lt, HirPrimitiveType) and isinstance(rt, HirPrimitiveType):
            target = self._grounding.primitive_method_function(lk, method_name, (rk,))
            if target is False or target is None:
                raise TypeInferError(f"Unsupported primitive operator {lk} {expr.op} {rk}")
            return self._resolve_type(HirUnresolvedType(name=target.return_type))
        
        # Arithmetic → promote to wider type
        key = (lk, rk)
        if key in self._BINOP_RESULT:
            return HirPrimitiveType(kind=self._BINOP_RESULT[key])
        
        # Fallback: return left type
        return lt

    def _operator_method_name(self, op: str) -> str | None:
        return {
            '+': '__add__',
            '-': '__sub__',
            '*': '__mul__',
            '//': '__truncdiv__',
            '/': '__div__',
        }.get(op)
    
    def _kind_name(self, t: HirType) -> str:
        if isinstance(t, HirPrimitiveType):
            return t.kind.name.lower()
        return 'int64'

    def _primitive_method_target(self, obj_type: HirType | None, method_name: str):
        if not isinstance(obj_type, HirPrimitiveType):
            return False
        return self._grounding.primitive_method(obj_type.kind.name.lower(), method_name)

    def _grounded_call_type(self, name: str) -> HirType | None:
        grounded = self._grounding.function(name)
        if grounded is None:
            return None
        if grounded.return_type == 'str':
            return HirPrimitiveType(kind=PrimitiveKind.STR)
        if grounded.return_type in ('None', 'NoneType'):
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        return None

    def _resolve_function_call(self, expr: HirCall) -> HirFunction | None:
        if not isinstance(expr.callee, HirNameRef):
            return None
        scope = getattr(expr, 'scope', None) or getattr(expr.callee, 'scope', None)
        if scope is None:
            return None
        name = expr.callee.name
        overloads = scope.lookup_overloads(name)
        if overloads is None:
            return None
        return resolve_call_overload(
            overloads,
            name,
            expr,
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            error_type=TypeInferError,
        )

    def _clear_inference_state(self, node):
        if isinstance(node, list):
            for item in node:
                self._clear_inference_state(item)
            return
        if isinstance(node, HirExpression):
            node.resolved_type = None
        if isinstance(node, HirCall):
            node.resolved_func = None
            node.concrete_types = None
            self._clear_inference_state(node.callee)
            self._clear_inference_state(node.args)
            self._clear_inference_state(list(node.kwargs.values()))
        elif isinstance(node, HirVarDecl):
            node.resolved_type = None
            if node.initializer:
                self._clear_inference_state(node.initializer)
        elif isinstance(node, HirDel):
            self._clear_inference_state(node.target)
        elif isinstance(node, HirReturn):
            if node.value:
                self._clear_inference_state(node.value)
        elif isinstance(node, HirExprStmt):
            self._clear_inference_state(node.expr)
        elif isinstance(node, HirAssign):
            self._clear_inference_state(node.target)
            self._clear_inference_state(node.value)
        elif isinstance(node, HirIf):
            self._clear_inference_state(node.cond)
            self._clear_inference_state(node.then_body)
            for cond, body in node.elif_clauses:
                self._clear_inference_state(cond)
                self._clear_inference_state(body)
            if node.else_body:
                self._clear_inference_state(node.else_body)
        elif isinstance(node, HirWhile):
            self._clear_inference_state(node.cond)
            self._clear_inference_state(node.body)
        elif isinstance(node, HirFor):
            self._clear_inference_state(node.iterable)
            self._clear_inference_state(node.body)
        elif isinstance(node, HirTry):
            self._clear_inference_state(node.body)
            for _, _, body in node.catch_clauses:
                self._clear_inference_state(body)
        elif isinstance(node, HirRaise):
            if node.expr:
                self._clear_inference_state(node.expr)
        elif isinstance(node, HirFunction):
            self._clear_inference_state(node.body)
        elif isinstance(node, HirBinOp):
            self._clear_inference_state(node.left)
            self._clear_inference_state(node.right)
        elif isinstance(node, HirUnaryOp):
            self._clear_inference_state(node.operand)
        elif isinstance(node, HirAttr):
            self._clear_inference_state(node.obj)
        elif isinstance(node, HirSubscript):
            self._clear_inference_state(node.obj)
            self._clear_inference_state(node.index)
        elif isinstance(node, HirSlice):
            if node.start:
                self._clear_inference_state(node.start)
            if node.stop:
                self._clear_inference_state(node.stop)
            if node.step:
                self._clear_inference_state(node.step)
        elif isinstance(node, HirArrayConsExpr):
            self._clear_inference_state(node.elements)
        elif isinstance(node, HirVariantConsExpr):
            self._clear_inference_state(node.value)
        elif isinstance(node, HirNewExpr):
            self._clear_inference_state(node.args)
            self._clear_inference_state(list(node.kwargs.values()))
        elif isinstance(node, HirTernary):
            self._clear_inference_state(node.cond)
            self._clear_inference_state(node.true_val)
            self._clear_inference_state(node.false_val)
        elif isinstance(node, (HirTupleLiteral, HirListLiteral, HirSetLiteral)):
            self._clear_inference_state(node.elements)
        elif isinstance(node, HirDictLiteral):
            for key, value in node.entries:
                self._clear_inference_state(key)
                self._clear_inference_state(value)

    def _resolve_module_attr_call(self, expr: HirCall) -> bool:
        if not isinstance(expr.callee, HirAttr):
            return False
        obj = expr.callee.obj
        if not isinstance(obj, HirNameRef) or not isinstance(obj.resolved_def, HirModule):
            return False
        target = lookup_module_decl(obj.resolved_def, expr.callee.name)
        if not isinstance(target, HirFunction):
            raise TypeInferError(f"Undefined function: {obj.name}.{expr.callee.name}")

        selected = self._resolve_module_function_call(obj.resolved_def, expr, target)
        expr.resolved_func = selected
        expr.resolved_type = self._resolve_type(selected.return_type) if selected.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        self._check_call_kwargs(selected, expr)
        return True

    def _resolve_module_function_call(self, module: HirModule, expr: HirCall, fallback: HirFunction) -> HirFunction:
        scope = getattr(module, 'scope', None)
        if scope is None:
            return fallback
        overloads = scope.lookup_overloads(expr.callee.name)
        if overloads is None:
            return fallback
        return resolve_call_overload(
            overloads,
            f"{module.name}.{expr.callee.name}",
            expr,
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            error_type=TypeInferError,
        )

    def _check_call_kwargs(self, func: HirFunction, call: HirCall):
        if not call.kwargs:
            return
        params = {p.name: p for p in func.params if not p.is_args and not p.is_kwargs}
        for name, value in call.kwargs.items():
            param = params.get(name)
            if param is None:
                raise TypeInferError(f"Unknown keyword argument {name} for {func.name}")
            if param.type_annotation and value.resolved_type:
                param_type = self._resolve_type(param.type_annotation)
                coerced = self._coerce_argument_expr(value, param_type)
                call.kwargs[name] = coerced
                self._check_assignable(param_type, coerced.resolved_type)

    def _coerce_call_args(self, call: HirCall, func: HirFunction, *, skip_self: bool = False):
        param_offset = 1 if skip_self and func.params and func.params[0].name == 'self' else 0
        params = [p for p in func.params[param_offset:] if not p.is_args and not p.is_kwargs]
        for index, (param, arg) in enumerate(zip(params, call.args)):
            if param.type_annotation and arg.resolved_type:
                param_type = self._resolve_type(param.type_annotation)
                call.args[index] = self._coerce_argument_expr(arg, param_type)

    def _complete_and_coerce_call_args(self, call: HirCall, func: HirFunction, *, skip_self: bool = False):
        param_offset = 1 if skip_self and func.params and func.params[0].name == 'self' else 0
        params = [p for p in func.params[param_offset:] if not p.is_args and not p.is_kwargs]
        generic_params = func.generic_params
        if len(call.args) > len(params):
            return

        completed: list[HirExpression] = []
        used_kwargs: set[str] = set()
        for index, arg in enumerate(call.args):
            param = params[index]
            if param.name in call.kwargs:
                raise TypeInferError(f"Argument {param.name} passed both positionally and by keyword")
            completed.append(self._coerce_argument_for_param(arg, param, generic_params=generic_params))

        for param in params[len(call.args):]:
            if param.name in call.kwargs:
                completed.append(self._coerce_argument_for_param(call.kwargs[param.name], param, generic_params=generic_params))
                used_kwargs.add(param.name)
            elif param.default is not None:
                completed.append(self._coerce_argument_for_param(param.default, param, generic_params=generic_params))
            else:
                break

        unexpected = set(call.kwargs) - used_kwargs
        if unexpected:
            name = sorted(unexpected)[0]
            if name not in {param.name for param in params}:
                raise TypeInferError(f"Unknown keyword argument {name} for {func.name}")

        call.args = completed
        call.kwargs = {}

    def _coerce_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression:
        if param.type_annotation and arg.resolved_type:
            param_type = self._resolve_type(param.type_annotation)
            generic_params = generic_params if generic_params is not None else self._current_generic_params
            if isinstance(param_type, HirUnresolvedType) and any(generic.name == param_type.name for generic in generic_params):
                return arg
            arg = self._coerce_argument_expr(arg, param_type)
            self._check_assignable(param_type, arg.resolved_type)
        return arg

    def _is_enumerate_call(self, expr: HirExpression) -> bool:
        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == 'enumerate'
            and len(expr.args) == 1
            and not expr.kwargs
        )

    def _iterable_value_type(self, typ: HirType) -> HirType:
        typ = self._resolve_type(typ)
        if isinstance(typ, (HirListType, HirArrayType)):
            return typ.inner
        if isinstance(typ, HirTupleType):
            return self._tuple_iter_value_type(typ)
        if isinstance(typ, HirDictType):
            return typ.key
        if isinstance(typ, HirSetType):
            return typ.inner
        raise TypeInferError(f"Unsupported iterable type {typ}")

    def _homogeneous_tuple_value_type(self, typ: HirTupleType) -> HirType:
        if not typ.elements:
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        element_type = typ.elements[0]
        for other_type in typ.elements[1:]:
            self._check_assignable(element_type, other_type)
        return element_type

    def _tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        if not typ.elements:
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        try:
            return self._homogeneous_tuple_value_type(typ)
        except TypeInferError:
            return HirVariantType(members=list(typ.elements))

    def _infer_slice(self, expr: HirSlice):
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        for part in (expr.start, expr.stop, expr.step):
            if part is None:
                continue
            self._infer_expr(part)
            if part.resolved_type is not None:
                self._check_assignable(int64_type, part.resolved_type)
        expr.resolved_type = HirUnresolvedType(name='slice')

    def _check_simple_slice_assignment(self, expr: HirSlice):
        return
    
    def _resolve_type(self, t: HirType) -> HirType:
        """Resolve a type node to its concrete form."""
        if isinstance(t, HirUnresolvedType):
            primitives = {
                'int8': PrimitiveKind.INT8, 'int16': PrimitiveKind.INT16,
                'int32': PrimitiveKind.INT32, 'int64': PrimitiveKind.INT64,
                'uint8': PrimitiveKind.UINT8, 'uint16': PrimitiveKind.UINT16,
                'uint32': PrimitiveKind.UINT32, 'uint64': PrimitiveKind.UINT64,
                'float32': PrimitiveKind.FLOAT32, 'float64': PrimitiveKind.FLOAT64,
                'bool': PrimitiveKind.BOOL, 'str': PrimitiveKind.STR,
                'None': PrimitiveKind.NONETYPE, 'NoneType': PrimitiveKind.NONETYPE,
            }
            if t.name in primitives:
                return HirPrimitiveType(kind=primitives[t.name])
            return t  # still unresolved
        if isinstance(t, HirRefType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirCrefType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirVrefType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirUrefType):
            return t
        if isinstance(t, HirConstType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirListType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirDictType):
            t.key = self._resolve_type(t.key)
            t.value = self._resolve_type(t.value)
            return t
        if isinstance(t, HirSetType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirTupleType):
            t.elements = [self._resolve_type(e) for e in t.elements]
            return t
        if isinstance(t, HirArrayType):
            t.inner = self._resolve_type(t.inner)
            t.size = self._resolve_array_size(t.size)
            return t
        if isinstance(t, HirVariantType):
            t.members = [self._resolve_type(m) for m in t.members]
            return t
        if isinstance(t, HirUnionType):
            t.members = [self._resolve_type(m) for m in t.members]
            return t
        return t
    
    def _check_assignable(self, declared: HirType, inferred: HirType):
        """Check if inferred type is assignable to declared type."""
        declared = self._resolve_type(declared)
        inferred = self._resolve_type(inferred)
        if self._is_none_type(inferred):
            if self._is_none_type(declared) or isinstance(declared, (HirRefType, HirUrefType, HirVrefType)):
                return
            raise TypeInferError(f"Cannot assign None to {declared}")
        if isinstance(declared, HirConstType):
            self._check_assignable(declared.inner, inferred)
            return
        if isinstance(declared, HirUrefType):
            if isinstance(inferred, (HirUrefType, HirRefType)):
                return
            raise TypeInferError(f"Cannot assign {inferred} to uref")
        if isinstance(declared, HirRefType):
            if isinstance(inferred, HirRefType):
                self._check_assignable(declared.inner, inferred.inner)
                return
            raise TypeInferError(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirCrefType):
            if isinstance(inferred, HirCrefType):
                self._check_assignable(declared.inner, inferred.inner)
                return
            self._check_assignable(declared.inner, inferred)
            return
        if isinstance(declared, HirVrefType):
            if isinstance(inferred, HirVrefType):
                self._check_assignable(declared.inner, inferred.inner)
                return
            raise TypeInferError(f"Cannot assign {inferred} to {declared}; construct it with vref[{declared.inner}](...)")
        if isinstance(declared, HirListType) and isinstance(inferred, HirListType):
            if isinstance(inferred.inner, HirUnresolvedType) and inferred.inner.name == '?':
                return
            self._check_assignable(declared.inner, inferred.inner)
            return
        if isinstance(declared, HirDictType) and isinstance(inferred, HirDictType):
            if isinstance(inferred.key, HirUnresolvedType) and inferred.key.name == '?':
                return
            self._check_hashable_runtime_type(declared.key, "dict key")
            self._check_assignable(declared.key, inferred.key)
            self._check_assignable(declared.value, inferred.value)
            return
        if isinstance(declared, HirSetType) and isinstance(inferred, HirSetType):
            if isinstance(inferred.inner, HirUnresolvedType) and inferred.inner.name == '?':
                return
            self._check_hashable_runtime_type(declared.inner, "set element")
            self._check_assignable(declared.inner, inferred.inner)
            return
        if isinstance(declared, HirArrayType) and isinstance(inferred, HirArrayType):
            self._check_assignable(declared.inner, inferred.inner)
            declared_size = self._resolve_array_size(declared.size)
            inferred_size = self._resolve_array_size(inferred.size)
            if declared_size == '...' or inferred_size == '...' or declared_size == inferred_size:
                if declared_size == '...' and inferred_size != '...':
                    declared.size = inferred_size
                return
            raise TypeInferError(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirVariantType):
            if isinstance(inferred, HirVariantType):
                if len(declared.members) != len(inferred.members):
                    raise TypeInferError(f"Cannot assign {inferred} to {declared}")
                for declared_member, inferred_member in zip(declared.members, inferred.members):
                    if repr(self._resolve_type(declared_member)) != repr(self._resolve_type(inferred_member)):
                        raise TypeInferError(f"Cannot assign {inferred} to {declared}")
                return
            if self._select_variant_member(declared, inferred) is not None:
                return
            raise TypeInferError(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirUnionType):
            self._check_assignable(HirVariantType(members=declared.members), inferred)
            return
        if isinstance(declared, HirPrimitiveType) and isinstance(inferred, HirPrimitiveType):
            if declared.kind == inferred.kind:
                return
            integer_kinds = {
                PrimitiveKind.INT8, PrimitiveKind.INT16, PrimitiveKind.INT32, PrimitiveKind.INT64,
                PrimitiveKind.UINT8, PrimitiveKind.UINT16, PrimitiveKind.UINT32, PrimitiveKind.UINT64,
            }
            if declared.kind in integer_kinds and inferred.kind in integer_kinds:
                return
            if declared.kind in (PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64) and inferred.kind in (PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64):
                return
            if declared.kind == PrimitiveKind.FLOAT64 and inferred.kind in (PrimitiveKind.INT64, PrimitiveKind.INT32):
                return
            raise TypeInferError(
                f"Cannot assign {self._kind_name(inferred)} to {self._kind_name(declared)}"
            )
        if isinstance(declared, HirUnresolvedType) and isinstance(inferred, HirUnresolvedType):
            if declared.name == inferred.name or self._is_subclass(inferred.name, declared.name):
                return
            raise TypeInferError(f"Cannot assign {inferred.name} to {declared.name}")
        if repr(self._resolve_type(declared)) == repr(self._resolve_type(inferred)):
            return
        if isinstance(declared, HirTupleType) and isinstance(inferred, HirTupleType):
            if len(declared.elements) != len(inferred.elements):
                raise TypeInferError(f"Cannot assign {inferred} to {declared}")
            for d, i in zip(declared.elements, inferred.elements):
                self._check_assignable(d, i)
            return
        raise TypeInferError(f"Cannot assign {inferred} to {declared}")

    def _coerce_argument_expr(self, expr: HirExpression, expected_type: HirType) -> HirExpression:
        expected_type = self._resolve_type(expected_type)
        if isinstance(expected_type, HirCrefType):
            return self._bind_cref_argument(expr, expected_type)
        expr = self._coerce_cref_rvalue(expr, expected_type)
        if self._is_variant_target(expected_type) and not isinstance(expr, HirVariantConsExpr):
            return self._box_variant_expr(expected_type, expr)
        return expr

    def _is_none_type(self, t: HirType) -> bool:
        t = self._resolve_type(t)
        return isinstance(t, HirPrimitiveType) and t.kind == PrimitiveKind.NONETYPE

    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None:
        t = self._resolve_type(t)
        supported = {
            PrimitiveKind.INT8, PrimitiveKind.INT16, PrimitiveKind.INT32, PrimitiveKind.INT64,
            PrimitiveKind.UINT8, PrimitiveKind.UINT16, PrimitiveKind.UINT32, PrimitiveKind.UINT64,
            PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64, PrimitiveKind.BOOL, PrimitiveKind.STR,
        }
        if isinstance(t, HirUnresolvedType) and t.name == '?':
            return
        if isinstance(t, HirPrimitiveType) and t.kind in supported:
            return
        raise TypeInferError(f"{role} type {t} is not supported by the current raw-buffer hash runtime")

    def _resolve_array_size(self, size):
        if size == '...' or size is None:
            return size
        if isinstance(size, int):
            return size
        if isinstance(size, HirLiteral) and size.kind == 'int':
            return int(size.value)
        raise TypeInferError("Array size must be a compile-time integer")

    def _is_subclass(self, cls_name: str, base_name: str) -> bool:
        if cls_name == base_name:
            return True
        seen = {cls_name}
        current = self._classes.get(cls_name)
        while current and isinstance(getattr(current, "base_type", None), HirUnresolvedType):
            parent = current.base_type.name
            if parent == base_name:
                return True
            if parent in seen:
                return False
            seen.add(parent)
            current = self._classes.get(parent)
        return False
    
    def _infer_generic_args(self, func: HirFunction, args: list) -> dict[str, HirType] | None:
        """Infer concrete types for generic params from call arguments."""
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
    
    def _monomorphize(self, func: HirFunction, type_args: dict[str, HirType]) -> HirFunction | None:
        """Create a monomorphized copy of a generic function."""
        import copy
        key = func.name + "_" + "_".join(str(v).replace(' ', '') for v in type_args.values())
        instance = copy.deepcopy(func)
        instance.name = key
        instance.generic_params = []
        instance.is_template = False
        instance.return_type = self._substitute_type_args(instance.return_type, type_args) if instance.return_type else None
        for param in instance.params:
            if param.type_annotation is not None:
                param.type_annotation = self._substitute_type_args(param.type_annotation, type_args)
        instance._monomorphized = True
        return instance

    def _substitute_type_args(self, typ: HirType, type_args: dict[str, HirType]) -> HirType:
        import copy
        typ = copy.deepcopy(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in type_args:
            return copy.deepcopy(type_args[typ.name])
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType, HirListType, HirSetType)):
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
