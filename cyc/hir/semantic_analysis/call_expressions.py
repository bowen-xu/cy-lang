"""Call-expression inference helpers."""

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import *
from cyc.mir.exception_abi import function_uses_exception_abi, method_uses_exception_abi
from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads, resolve_call_overload

BUILTIN_CALL_NAMES = {"range", "len", "enumerate", "iter"}


class CallExpressionInferenceMixin:
    """Infer function, method, constructor, and pointer-load call expressions."""

    def _infer_call_expr(self, expr: HirCall) -> None:
        self._infer_expr(expr.callee)
        for arg in expr.args:
            self._infer_expr(arg)
        for arg in expr.kwargs.values():
            self._infer_expr(arg)

        if self._infer_nullary_ref_load(expr):
            return

        if isinstance(expr.callee, HirAttr):
            self._infer_attr_call_expr(expr)
        elif isinstance(expr.callee, HirNameRef):
            self._infer_name_call_expr(expr)

        if expr.resolved_type is None:
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

    def _infer_nullary_ref_load(self, expr: HirCall) -> bool:
        if expr.args or expr.kwargs:
            return False
        callee_type = self._resolve_type(expr.callee.resolved_type)
        if not isinstance(callee_type, (HirRefType, HirCrefType)):
            return False
        expr.resolved_type = callee_type.inner
        if isinstance(callee_type, HirCrefType):
            expr._readonly = True
        return True

    def _infer_attr_call_expr(self, expr: HirCall) -> None:
        if self._resolve_module_attr_call(expr):
            return
        if self._infer_builtin_attr_call(expr):
            return

        obj_type = expr.callee.obj.resolved_type
        if isinstance(self._resolve_type(obj_type), HirCrefType):
            original_obj = expr.callee.obj
            expr.callee.obj = self._coerce_cref_rvalue(expr.callee.obj)
            expr._cref_method_receiver = original_obj
            obj_type = expr.callee.obj.resolved_type

        variant_method = self._resolve_variant_method_call(expr, obj_type)
        if variant_method:
            expr._variant_method_cases = variant_method
            first_method = variant_method[0][2]
            expr.resolved_type = (
                self._resolve_type(first_method.return_type)
                if first_method.return_type
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )
            return

        if isinstance(obj_type, (HirUnresolvedType, HirVrefType, HirRefType)):
            self._infer_class_method_call(expr, obj_type)

    def _infer_class_method_call(self, expr: HirCall, obj_type: HirType) -> None:
        method_owner_type = obj_type.inner if isinstance(obj_type, (HirVrefType, HirRefType)) else obj_type
        if isinstance(obj_type, HirVrefType) and self._is_protocol_type(method_owner_type):
            self._infer_protocol_vref_method_call(expr, method_owner_type)
            return
        cls = self._classes.get(method_owner_type.name) if isinstance(method_owner_type, HirUnresolvedType) else None
        if cls is None:
            return

        const_receiver = getattr(expr, "_cref_method_receiver", None) is not None
        method_overloads = lookup_method_overloads(
            cls,
            expr.callee.name,
            self._classes,
            predicate=(lambda func: "const" in getattr(func, "decorators", [])) if const_receiver else None,
        )
        method = None
        if method_overloads:
            method = resolve_call_overload(
                method_overloads,
                f"{method_owner_type.name}.{expr.callee.name}",
                expr,
                resolve_type=self._resolve_type,
                check_assignable=self._check_assignable,
                skip_self=True,
                error_type=self._type_error_cls,
            )
        if method is None:
            method = getattr(cls, "_method_defs", {}).get(expr.callee.name)
        if method is None:
            return

        if const_receiver and "const" not in getattr(method, "decorators", []):
            raise self._type_error_cls("Cannot call non-const method through cref")
        expr.resolved_func = method
        self._complete_and_coerce_call_args(expr, method, skip_self=True)
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(method)

    def _infer_protocol_vref_method_call(self, expr: HirCall, protocol_type: HirUnresolvedType) -> None:
        methods = [
            method for method in self._protocol_interface_methods(protocol_type)
            if (method.source_name or method.name) == expr.callee.name
        ]
        method = None
        for candidate in reversed(methods):
            try:
                self._complete_and_coerce_call_args(expr, candidate, skip_self=True)
                method = candidate
                break
            except Exception:
                continue
        if method is None:
            return
        expr.resolved_func = method
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(method)

    def _infer_name_call_expr(self, expr: HirCall) -> None:
        target = expr.callee.resolved_def
        if self._infer_builtin_name_call(expr):
            return
        if isinstance(target, HirVarDecl) and getattr(target, "_function_alias", None) is not None:
            target = target._function_alias
        if isinstance(target, HirFunction):
            self._infer_function_call_expr(expr, target)
        elif isinstance(target, HirClass):
            self._infer_constructor_call_expr(expr, target)
        elif isinstance(target, HirVarDecl) and isinstance(self._resolve_type(target.resolved_type), HirFuncType):
            self._infer_function_value_call_expr(expr, self._resolve_type(target.resolved_type))
        elif (
            target is None
            and expr.callee.name not in BUILTIN_CALL_NAMES
            and expr.callee.name not in BUILTIN_EXCEPTIONS
            and not self._grounding.is_function(expr.callee.name)
        ):
            raise self._type_error_cls(f"Undefined function: {expr.callee.name}")

    def _infer_function_value_call_expr(self, expr: HirCall, func_type: HirFuncType) -> None:
        if self._current_function_is_destructor():
            raise self._type_error_cls("__del__ cannot call runtime function values in the current exception ABI")
        if expr.kwargs:
            raise self._type_error_cls("function value calls do not support keyword arguments yet")
        if len(expr.args) != len(func_type.params):
            raise self._type_error_cls(f"function value expects {len(func_type.params)} arguments, got {len(expr.args)}")
        for arg, param_type in zip(expr.args, func_type.params):
            self._infer_expr(arg)
            self._check_assignable(param_type, arg.resolved_type)
        expr.resolved_type = self._resolve_type(func_type.return_type) if func_type.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    def _infer_function_call_expr(self, expr: HirCall, target: HirFunction) -> None:
        selected = target if getattr(target, "_local_function", False) else self._resolve_function_call(expr) or target
        if selected.generic_params:
            type_args = self._infer_generic_args(selected, expr.args)
            if type_args and not hasattr(selected, "_monomorphized"):
                mono = self._monomorphize(selected, type_args)
                if mono:
                    self._mono_instances.append(mono)
                    selected = mono
        expr.resolved_func = selected
        expr.callee.resolved_def = selected
        self._complete_and_coerce_call_args(expr, selected)
        expr.resolved_type = (
            self._resolve_type(selected.return_type)
            if selected.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(selected)

    def _infer_constructor_call_expr(self, expr: HirCall, target: HirClass) -> None:
        ctor = self._resolve_constructor(target, target.name, expr)
        if ctor:
            expr.resolved_ctor = ctor
            self._check_destructor_call_boundary(ctor)
        elif expr.args or expr.kwargs:
            raise self._type_error_cls(f"{target.name} has no __init__ accepting arguments")
        expr.resolved_type = HirUnresolvedType(name=target.name)
        expr.resolved_type._field_types = getattr(target, "_field_types", {})

    def _check_destructor_call_boundary(self, target: HirFunction | None) -> None:
        if target is None or not self._current_function_is_destructor():
            return
        if getattr(target, "_owner_class_name", None) or (target.params and target.params[0].name == "self"):
            uses_exception_abi = method_uses_exception_abi(target)
        else:
            uses_exception_abi = function_uses_exception_abi(target)
        if uses_exception_abi:
            public_name = getattr(target, "source_name", None) or getattr(target, "name", None)
            raise self._type_error_cls(f"__del__ cannot call exception-propagating function {public_name}")
