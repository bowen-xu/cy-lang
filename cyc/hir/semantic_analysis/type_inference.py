"""HIR type inference and type checking."""

from cyc.hir.nodes import *
from cyc.hir.semantic_analysis.call_resolution import (
    lookup_method_overloads,
    lookup_module_decl,
    resolve_call_overload,
)
from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module

class TypeInferError(Exception):
    def __init__(self, msg: str):
        super().__init__(f"Type error: {msg}")


class TypeInferrer:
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
    
    def __init__(self):
        self._assigned: set[str] = set()  # definitely assigned variables
        self._mono_instances: list[HirFunction] = []  # monomorphized functions to register
        self._current_return_type: HirType | None = None
        self._classes: dict[str, HirClass] = {}
        self._grounding: GroundingSpace = grounding_for_module(None)
        self._module: HirModule | None = None
        self._module_assigned: set[str] = set()
    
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
        fields: dict[str, HirType] = {}
        methods: dict[str, HirFunction] = {}
        for member in cls.members:
            if isinstance(member, HirFunction):
                self._infer_function(member)
                methods[member.source_name or member.name] = member
                if member.name == '__init__' or member.name.endswith('__init__'):
                    for stmt in member.body:
                        if isinstance(stmt, HirAssign):
                            target = stmt.target
                            if isinstance(target, HirAttr) and isinstance(target.obj, HirNameRef) and target.obj.name == 'self':
                                fields[target.name] = stmt.value.resolved_type
        cls._field_types = fields
        cls._method_defs = methods

    def _infer_function(self, func: HirFunction):
        prev_return_type = self._current_return_type
        prev_assigned = self._assigned
        prev_grounding = self._grounding
        self._current_return_type = self._resolve_type(func.return_type) if func.return_type else None
        self._assigned = set(self._module_assigned)
        if getattr(func, '_builtin_module', None):
            self._grounding = grounding_for_module(func._builtin_module)
        elif func.name.startswith('print__va_'):
            self._grounding = grounding_for_module(func.name)
        for param in func.params:
            self._assigned.add(param.name)
        for stmt in func.body:
            self._infer_stmt(stmt)
        self._current_return_type = prev_return_type
        self._assigned = prev_assigned
        self._grounding = prev_grounding
    
    def _infer_var_decl(self, decl: HirVarDecl):
        if getattr(decl, '_is_redefinition', False):
            target = getattr(decl, '_redefined_target', None)
            if decl.initializer:
                self._infer_expr(decl.initializer)
                if isinstance(target, HirVarDecl) and target.resolved_type:
                    if isinstance(self._resolve_type(target.resolved_type), HirCrefType):
                        raise TypeInferError(f"Cannot reassign cref variable {decl.name}")
                    self._check_assignable(target.resolved_type, decl.initializer.resolved_type)
                    decl.resolved_type = target.resolved_type
                self._assigned.add(decl.name)
            return

        if decl.initializer:
            self._infer_expr(decl.initializer)
            inferred = decl.initializer.resolved_type
            if decl.type_annotation and inferred:
                self._check_assignable(decl.type_annotation, inferred)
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
                    self._check_assignable(self._current_return_type, stmt.value.resolved_type)
            elif self._current_return_type and not self._is_none_type(self._current_return_type):
                raise TypeInferError(f"Cannot return None from function returning {self._current_return_type}")
        elif isinstance(stmt, HirExprStmt):
            self._infer_expr(stmt.expr)
        elif isinstance(stmt, HirAssign):
            self._infer_expr(stmt.value)
            if isinstance(stmt.target, HirNameRef):
                target = stmt.target.resolved_def
                if isinstance(target, HirVarDecl) and target.resolved_type:
                    if isinstance(self._resolve_type(target.resolved_type), HirCrefType):
                        raise TypeInferError(f"Cannot reassign cref variable {stmt.target.name}")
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
            self._assigned.add(stmt.target)  # loop variable is assigned
            self._infer_expr(stmt.iterable)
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
            elif expr.resolved_def and isinstance(expr.resolved_def, (HirFunction, HirClass, HirModule)):
                pass
            elif expr.name in {'range', 'StopIteration'} or self._grounding.is_function(expr.name):
                pass
            else:
                raise TypeInferError(f"Undefined name: {expr.name}")
        elif isinstance(expr, HirLiteral):
            expr.resolved_type = self._literal_type(expr)
        elif isinstance(expr, HirBinOp):
            self._infer_expr(expr.left)
            self._infer_expr(expr.right)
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
            if isinstance(expr.callee, HirAttr):
                if self._resolve_module_attr_call(expr):
                    return
                obj_type = expr.callee.obj.resolved_type
                primitive_method = self._primitive_method_target(obj_type, expr.callee.name)
                if primitive_method is not False:
                    if expr.args:
                        raise TypeInferError(f"Primitive method {expr.callee.name} takes no arguments")
                    expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.STR)
                elif isinstance(obj_type, (HirUnresolvedType, HirVrefType)):
                    method_owner_type = obj_type.inner if isinstance(obj_type, HirVrefType) else obj_type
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
                        for param, arg in zip(params, expr.args):
                            if param.type_annotation and arg.resolved_type:
                                self._check_assignable(self._resolve_type(param.type_annotation), arg.resolved_type)
                        expr.resolved_type = self._resolve_type(method.return_type) if method.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            elif isinstance(expr.callee, HirNameRef):
                target = expr.callee.resolved_def
                grounded_type = self._grounded_call_type(expr.callee.name)
                if grounded_type:
                    expr.resolved_type = grounded_type
                elif isinstance(target, HirFunction):
                    selected = target if getattr(target, '_local_function', False) else self._resolve_function_call(expr) or target
                    self._check_call_kwargs(selected, expr)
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
                    expr.resolved_type = self._resolve_type(selected.return_type) if selected.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
                elif isinstance(target, HirClass):
                    expr.resolved_type = HirUnresolvedType(name=target.name)
                    expr.resolved_type._field_types = getattr(target, '_field_types', {})
                elif target is None and expr.callee.name not in {'range', 'StopIteration'} and not self._grounding.is_function(expr.callee.name):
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
            self._infer_expr(expr.target)
            expr.resolved_type = HirRefType(inner=expr.target.resolved_type or HirUnresolvedType(name="?"))
        elif isinstance(expr, HirCrefExpr):
            self._infer_expr(expr.target)
            expr.resolved_type = HirCrefType(inner=expr.target.resolved_type or HirUnresolvedType(name="?"))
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
            obj_type = expr.obj.resolved_type
            if isinstance(obj_type, HirUnresolvedType):
                field_types = getattr(obj_type, '_field_types', {})
                if expr.name in field_types:
                    expr.resolved_type = field_types[expr.name]
                    return
            expr.resolved_type = HirUnresolvedType(name='?')
        elif isinstance(expr, HirSubscript):
            self._infer_expr(expr.obj)
            self._infer_expr(expr.index)
            obj_type = expr.obj.resolved_type
            idx = expr.index
            if isinstance(obj_type, HirListType):
                expr.resolved_type = obj_type.inner
            elif isinstance(obj_type, HirSetType):
                expr.resolved_type = obj_type.inner
            elif isinstance(obj_type, HirDictType):
                expr.resolved_type = obj_type.value
            elif isinstance(obj_type, HirTupleType) and isinstance(idx, HirLiteral) and idx.kind == 'int':
                if 0 <= idx.value < len(obj_type.elements):
                    expr.resolved_type = obj_type.elements[int(idx.value)]
            else:
                expr.resolved_type = HirUnresolvedType(name='?')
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
        elif isinstance(expr, HirSetLiteral):
            elem_type = None
            for element in expr.elements:
                self._infer_expr(element)
                elem_type = elem_type or element.resolved_type
                if elem_type and element.resolved_type:
                    self._check_assignable(elem_type, element.resolved_type)
            expr.resolved_type = HirSetType(inner=elem_type or HirUnresolvedType(name='?'))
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
        
        # Comparison operators → bool
        if expr.op in ('==', '!=', '<', '>', '<=', '>='):
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)
        
        # Logical operators → bool
        if expr.op in ('and', 'or'):
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)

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
                self._check_assignable(self._resolve_type(param.type_annotation), value.resolved_type)
    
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
            if isinstance(declared, (HirRefType, HirUrefType, HirVrefType)):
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

    def _is_none_type(self, t: HirType) -> bool:
        t = self._resolve_type(t)
        return isinstance(t, HirPrimitiveType) and t.kind == PrimitiveKind.NONETYPE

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
        instance._monomorphized = True
        return instance
