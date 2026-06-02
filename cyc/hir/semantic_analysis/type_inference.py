"""HIR type inference and type checking."""

from cyc.hir.nodes import *
from cyc.hir.semantic_analysis.builtin_calls import BuiltinCallInferenceMixin
from cyc.hir.semantic_analysis.calls import CallInferenceMixin
from cyc.hir.semantic_analysis.classes import ClassInferenceMixin
from cyc.hir.semantic_analysis.constructors import ConstructorInferenceMixin
from cyc.hir.semantic_analysis.exceptions import ExceptionInferenceMixin
from cyc.hir.semantic_analysis.expression_forms import ExpressionFormInferenceMixin
from cyc.hir.semantic_analysis.expressions import ExpressionInferenceMixin
from cyc.hir.semantic_analysis.flow import FlowInferenceMixin
from cyc.hir.semantic_analysis.loops import LoopInferenceMixin
from cyc.hir.semantic_analysis.protocol import ProtocolInferenceMixin
from cyc.hir.semantic_analysis.refs import CrefTypeSupportMixin
from cyc.hir.semantic_analysis.type_checks import TypeCheckSupportMixin
from cyc.hir.semantic_analysis.variant import VariantTypeSupportMixin
from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module

class TypeInferError(Exception):
    def __init__(self, msg: str):
        super().__init__(f"Type error: {msg}")


class TypeInferrer(
    BuiltinCallInferenceMixin,
    CallInferenceMixin,
    ClassInferenceMixin,
    ConstructorInferenceMixin,
    CrefTypeSupportMixin,
    ExceptionInferenceMixin,
    ExpressionFormInferenceMixin,
    ExpressionInferenceMixin,
    FlowInferenceMixin,
    LoopInferenceMixin,
    ProtocolInferenceMixin,
    VariantTypeSupportMixin,
    TypeCheckSupportMixin,
):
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
        self._deleted_refs: set[str] = set()  # definitely deleted ref variables
        self._mono_instances: list[HirFunction] = []  # monomorphized functions to register
        self._current_return_type: HirType | None = None
        self._infer_current_return_type = False
        self._classes: dict[str, HirClass] = {}
        self._grounding: GroundingSpace = grounding_for_module(None)
        self._module: HirModule | None = None
        self._module_assigned: set[str] = set()
        self._current_class: HirClass | None = None
        self._current_generic_params: list[HirGenericParam] = []
        self._inferred_functions: set[int] = set()
        self._inferring_functions: set[int] = set()
    
    def infer(self, module: HirModule):
        self._assigned = set()
        self._deleted_refs = set()
        self._mono_instances = []
        self._module = module
        self._inferred_functions = set()
        self._inferring_functions = set()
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
    
    def _infer_function(self, func: HirFunction):
        if id(func) in self._inferred_functions:
            return
        if id(func) in self._inferring_functions:
            return
        self._inferring_functions.add(id(func))
        prev_return_type = self._current_return_type
        prev_infer_current_return_type = self._infer_current_return_type
        prev_assigned = self._assigned
        prev_deleted_refs = self._deleted_refs
        prev_grounding = self._grounding
        prev_generic_params = self._current_generic_params
        prev_const_method_self = getattr(self, "_const_method_self", False)
        self._infer_current_return_type = getattr(func, "_lambda_function", False) and func.return_type is None
        self._current_return_type = self._resolve_type(func.return_type) if func.return_type else None
        self._assigned = set(self._module_assigned)
        self._deleted_refs = set()
        self._current_generic_params = func.generic_params
        self._const_method_self = "const" in getattr(func, "decorators", [])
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
        for captured in getattr(func, "captured_vars", []):
            self._assigned.add(captured.name)
        for stmt in func.body:
            self._infer_stmt(stmt)
        if self._infer_current_return_type and self._current_return_type is not None:
            func.return_type = self._current_return_type
        self._current_return_type = prev_return_type
        self._infer_current_return_type = prev_infer_current_return_type
        self._assigned = prev_assigned
        self._deleted_refs = prev_deleted_refs
        self._grounding = prev_grounding
        self._current_generic_params = prev_generic_params
        self._const_method_self = prev_const_method_self
        self._inferring_functions.discard(id(func))
        self._inferred_functions.add(id(func))
    
    def _infer_var_decl(self, decl: HirVarDecl):
        if getattr(decl, '_is_redefinition', False):
            target = getattr(decl, '_redefined_target', None)
            if decl.initializer:
                self._infer_expr(decl.initializer)
                if isinstance(target, HirVarDecl) and target.resolved_type:
                    if getattr(target, "is_const", False) or getattr(decl, "is_const", False):
                        raise TypeInferError(f"Cannot reassign const variable {decl.name}")
                    if isinstance(self._resolve_type(target.resolved_type), HirCrefType):
                        raise TypeInferError(f"Cannot reassign cref variable {decl.name}")
                    if self._is_variant_target(target.resolved_type) and not isinstance(decl.initializer, HirVariantConsExpr):
                        decl.initializer = self._box_variant_expr(target.resolved_type, decl.initializer)
                    self._check_assignable(target.resolved_type, decl.initializer.resolved_type)
                    decl.resolved_type = target.resolved_type
                self._assigned.add(decl.name)
                self._mark_ref_reassigned(decl.name)
            return

        if decl.initializer:
            self._infer_expr(decl.initializer)
            alias_target = self._function_alias_target(decl.initializer)
            if alias_target is not None:
                self._ensure_function_inferred(alias_target)
                decl._function_alias = alias_target
                decl.resolved_type = HirFuncType(
                    params=[param.type_annotation or HirUnresolvedType(name="?") for param in alias_target.params],
                    return_type=alias_target.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE),
                )
                self._assigned.add(decl.name)
                return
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
            self._check_supported_module_global_type(decl)
            self._assigned.add(decl.name)
            self._mark_ref_reassigned(decl.name)
        elif decl.type_annotation:
            decl.resolved_type = self._resolve_type(decl.type_annotation)
            self._check_supported_module_global_type(decl)

    def _check_supported_module_global_type(self, decl: HirVarDecl) -> None:
        if not getattr(decl, "is_global", False) or decl.is_const:
            return
        typ = self._resolve_type(decl.resolved_type or decl.type_annotation)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._classes:
            raise TypeInferError(
                f"module global class value {decl.name} is not supported yet; "
                "use ref[T] with new T(...) or keep the object local"
            )

    def _function_alias_target(self, expr: HirExpression) -> HirFunction | None:
        if isinstance(expr, HirNameRef) and isinstance(expr.resolved_def, HirFunction):
            return expr.resolved_def
        return None

    def _ensure_function_inferred(self, func: HirFunction) -> None:
        if func.return_type is None or id(func) not in self._inferred_functions:
            self._infer_function(func)

    def _mark_ref_reassigned(self, name: str) -> None:
        self._deleted_refs.discard(name)

    def _mark_deleted_ref_name(self, target: HirExpression) -> None:
        if not isinstance(target, HirNameRef):
            return
        if target.name in self._deleted_refs:
            raise TypeInferError(f"ref variable {target.name} has already been deleted")
        self._deleted_refs.add(target.name)
    
    def _infer_stmt(self, stmt: HirStatement):
        if isinstance(stmt, HirVarDecl):
            self._infer_var_decl(stmt)
        elif isinstance(stmt, HirReturn):
            if stmt.value:
                self._infer_expr(stmt.value)
                if self._infer_current_return_type and self._current_return_type is None:
                    self._current_return_type = stmt.value.resolved_type
                if self._current_return_type is None:
                    raise TypeInferError("Cannot return a value from a function without an explicit return type")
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
                    if getattr(target, "is_const", False):
                        raise TypeInferError(f"Cannot reassign const variable {stmt.target.name}")
                    if isinstance(self._resolve_type(target.resolved_type), HirCrefType):
                        raise TypeInferError(f"Cannot reassign cref variable {stmt.target.name}")
                    if self._is_variant_target(target.resolved_type) and not isinstance(stmt.value, HirVariantConsExpr):
                        stmt.value = self._box_variant_expr(target.resolved_type, stmt.value)
                    self._check_assignable(target.resolved_type, stmt.value.resolved_type)
                self._assigned.add(stmt.target.name)
                self._mark_ref_reassigned(stmt.target.name)
            elif isinstance(stmt.target, HirTupleLiteral):
                if not isinstance(stmt.value.resolved_type, HirTupleType):
                    raise TypeInferError("Cannot destructure non-tuple value")
                if len(stmt.target.elements) != len(stmt.value.resolved_type.elements):
                    raise TypeInferError("Tuple destructuring arity mismatch")
                for target_expr, value_type in zip(stmt.target.elements, stmt.value.resolved_type.elements):
                    if isinstance(target_expr, HirNameRef):
                        target = target_expr.resolved_def
                        if isinstance(target, HirVarDecl) and target.resolved_type:
                            if getattr(target, "is_const", False):
                                raise TypeInferError(f"Cannot reassign const variable {target_expr.name}")
                            if isinstance(self._resolve_type(target.resolved_type), HirCrefType):
                                raise TypeInferError(f"Cannot reassign cref variable {target_expr.name}")
                            self._check_assignable(target.resolved_type, value_type)
                        elif isinstance(target, HirVarDecl):
                            target.resolved_type = value_type
                        self._assigned.add(target_expr.name)
                        self._mark_ref_reassigned(target_expr.name)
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
            if isinstance(inner, HirArrayType):
                self._mark_deleted_ref_name(stmt.target)
                return
            if not isinstance(inner, HirUnresolvedType) or inner.name not in self._classes:
                raise TypeInferError("del currently supports only ref[class] and ref[array[T, N]]")
            self._mark_deleted_ref_name(stmt.target)
        elif isinstance(stmt, HirIf):
            self._infer_if_stmt(stmt)
        elif isinstance(stmt, HirWhile):
            self._infer_while_stmt(stmt)
        elif isinstance(stmt, HirFor):
            self._infer_for_stmt_flow(stmt)
        elif isinstance(stmt, HirTry):
            self._infer_try_stmt(stmt)
        elif isinstance(stmt, HirRaise):
            self._infer_raise_stmt(stmt)
        elif isinstance(stmt, HirNonlocal):
            pass
        elif isinstance(stmt, HirGlobal):
            pass
        elif isinstance(stmt, HirFunction):
            self._infer_function(stmt)
