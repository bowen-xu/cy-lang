"""Non-call expression form inference helpers."""

from __future__ import annotations

from cyc.hir.nodes import *
from cyc.hir.semantic_analysis.call_resolution import (
    lookup_method_overloads,
    lookup_module_decl,
    resolve_call_overload,
)


class ExpressionFormInferenceMixin:
    """Infer concrete expression forms used by the main expression dispatcher."""

    def _infer_ref_expr(self, expr: HirRefExpr):
        if not self._is_lvalue_expr(expr.target):
            raise self._type_error_cls("ref(...) target must be an addressable lvalue")
        self._infer_expr(expr.target)
        expr.resolved_type = HirRefType(inner=expr.target.resolved_type or HirUnresolvedType(name="?"))

    def _infer_cref_expr(self, expr: HirCrefExpr):
        if not self._is_lvalue_expr(expr.target):
            raise self._type_error_cls("cref(...) target must be an addressable lvalue")
        self._infer_expr(expr.target)
        expr.resolved_type = HirCrefType(inner=expr.target.resolved_type or HirUnresolvedType(name="?"))

    def _infer_cref_load_expr(self, expr: HirCrefLoadExpr):
        self._infer_expr(expr.source)
        source_type = self._resolve_type(expr.source.resolved_type)
        if not isinstance(source_type, HirCrefType):
            raise self._type_error_cls(f"Cannot implicitly load non-cref value {source_type}")
        expr.resolved_type = source_type.inner
        expr._readonly = True

    def _infer_vref_expr(self, expr: HirVrefExpr):
        self._infer_expr(expr.target)
        target_type = self._resolve_type(expr.target_type)
        source_type = expr.target.resolved_type
        if isinstance(source_type, HirRefType):
            source_type = source_type.inner
        if source_type is not None:
            self._check_assignable(target_type, source_type)
        expr.target_type = target_type
        expr.resolved_type = HirVrefType(inner=target_type)

    def _infer_unsafe_cast_expr(self, expr: HirUnsafeCastExpr):
        self._infer_expr(expr.value)
        expr.target_type = self._resolve_type(expr.target_type)
        if not isinstance(expr.target_type, HirRefType):
            raise self._type_error_cls("unsafe_cast target must be ref[T]")
        source_type = self._resolve_type(expr.value.resolved_type)
        if not isinstance(source_type, (HirUrefType, HirVrefType)):
            raise self._type_error_cls("unsafe_cast from non-uref/vref value is not supported")
        expr.resolved_type = expr.target_type

    def _infer_new_expr(self, expr: HirNewExpr):
        target_type = self._resolve_type(expr.target_type)
        if isinstance(target_type, HirArrayType):
            self._infer_new_array_expr(expr, target_type)
            return
        if not isinstance(target_type, HirUnresolvedType) or target_type.name not in self._classes:
            raise self._type_error_cls("new currently supports only class types")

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
                error_type=self._type_error_cls,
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
            raise self._type_error_cls(f"{target_type.name} has no __init__ accepting arguments")
        expr.target_type = target_type
        expr.resolved_type = HirRefType(inner=target_type)

    def _infer_new_array_expr(self, expr: HirNewExpr, target_type: HirArrayType):
        if expr.kwargs:
            raise self._type_error_cls("new array[T, N] does not accept keyword arguments")
        if len(expr.args) > 1:
            raise self._type_error_cls("new array[T, N] expects either no arguments or one list literal")
        initializer_elements = None
        if expr.args:
            if not isinstance(expr.args[0], HirListLiteral):
                raise self._type_error_cls("new array[T, N] initializer must be a list literal")
            initializer_elements = expr.args[0].elements
            for element in initializer_elements:
                self._infer_expr(element)
                self._check_assignable(target_type.inner, element.resolved_type)
        size = self._resolve_array_size(target_type.size)
        if size == '...' and initializer_elements is not None:
            size = len(initializer_elements)
            target_type.size = size
        if size == '...' or size is None:
            raise self._type_error_cls("new array[T, N]() requires a concrete compile-time size")
        if not isinstance(size, int):
            raise self._type_error_cls("new array[T, N]() requires a concrete compile-time size")
        if size < 0:
            raise self._type_error_cls("Array size cannot be negative")
        if initializer_elements is not None and len(initializer_elements) != size:
            raise self._type_error_cls(f"Array constructor expected {size} elements, got {len(initializer_elements)}")

        elem_type = self._resolve_type(target_type.inner)
        if isinstance(elem_type, HirUnresolvedType) and elem_type.name in self._classes and initializer_elements is None:
            cls = self._classes[elem_type.name]
            ctor = getattr(cls, '_method_defs', {}).get("__init__")
            if ctor:
                params = ctor.params[1:] if ctor.params and ctor.params[0].name == 'self' else ctor.params
                required = [
                    param for param in params
                    if not param.is_args and not param.is_kwargs and param.default is None
                ]
                if required:
                    raise self._type_error_cls(f"new array[{elem_type.name}, N]() requires elements with a default constructor")
                expr.resolved_elem_ctor = ctor
        expr.target_type = target_type
        expr.resolved_type = HirRefType(inner=target_type)

    def _infer_attr_expr(self, expr: HirAttr):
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

    def _infer_subscript_expr(self, expr: HirSubscript):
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
            raise self._type_error_cls(f"Slice subscript is not supported for {obj_type}")
        if isinstance(obj_type, HirListType):
            expr.resolved_type = obj_type.inner
        elif isinstance(obj_type, HirArrayType):
            expr.resolved_type = obj_type.inner
            if isinstance(idx, HirLiteral) and idx.kind == 'int':
                size = self._resolve_array_size(obj_type.size)
                if isinstance(size, int) and not (0 <= idx.value < size):
                    raise self._type_error_cls(f"Array index {idx.value} out of bounds for {obj_type}")
        elif isinstance(obj_type, HirSetType):
            raise self._type_error_cls("set[T] does not support subscript access; use 'value in set' or set.contains(value)")
        elif isinstance(obj_type, HirDictType):
            self._check_hashable_runtime_type(obj_type.key, "dict key")
            self._check_assignable(obj_type.key, idx.resolved_type)
            expr.resolved_type = obj_type.value
        elif isinstance(obj_type, HirTupleType) and isinstance(idx, HirLiteral) and idx.kind == 'int':
            if 0 <= idx.value < len(obj_type.elements):
                expr.resolved_type = obj_type.elements[int(idx.value)]
            else:
                raise self._type_error_cls(f"Tuple index {idx.value} out of bounds for {obj_type}")
        elif isinstance(obj_type, HirTupleType):
            self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), idx.resolved_type)
            expr.resolved_type = self._tuple_iter_value_type(obj_type)
        else:
            getitem = self._resolve_sequence_getitem(obj_type, expr)
            if getitem is not None:
                expr.resolved_func = getitem
                expr.resolved_type = self._resolve_type(getitem.return_type) if getitem.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            else:
                expr.resolved_type = HirUnresolvedType(name='?')

    def _infer_array_cons_expr(self, expr: HirArrayConsExpr):
        element_type = self._resolve_type(expr.element_type)
        for element in expr.elements:
            self._infer_expr(element)
            self._check_assignable(element_type, element.resolved_type)
        size = self._resolve_array_size(expr.size)
        if size == '...':
            size = len(expr.elements)
            expr.size = size
        if not isinstance(size, int):
            raise self._type_error_cls("Array size must be a compile-time integer")
        if size < 0:
            raise self._type_error_cls("Array size cannot be negative")
        if not expr.default_initialized and len(expr.elements) != size:
            raise self._type_error_cls(f"Array constructor expected {size} elements, got {len(expr.elements)}")
        expr.element_type = element_type
        expr.resolved_type = HirArrayType(inner=element_type, size=size)

    def _infer_variant_cons_expr(self, expr: HirVariantConsExpr):
        self._infer_expr(expr.value)
        variant_type = self._resolve_type(expr.variant_type)
        if not isinstance(variant_type, HirVariantType):
            raise self._type_error_cls("variant constructor target must be variant[...]")
        selected_index = self._select_variant_member(variant_type, expr.value.resolved_type)
        if selected_index is None:
            raise self._type_error_cls(f"Cannot construct {variant_type} from {expr.value.resolved_type}")
        expr.variant_type = variant_type
        expr.selected_index = selected_index
        expr.resolved_type = variant_type

    def _infer_list_literal(self, expr: HirListLiteral):
        elem_type = None
        for element in expr.elements:
            self._infer_expr(element)
            elem_type = elem_type or element.resolved_type
            if elem_type and element.resolved_type:
                self._check_assignable(elem_type, element.resolved_type)
        expr.resolved_type = HirListType(inner=elem_type or HirUnresolvedType(name='?'))

    def _infer_tuple_literal(self, expr: HirTupleLiteral):
        element_types = []
        for element in expr.elements:
            self._infer_expr(element)
            element_types.append(element.resolved_type or HirUnresolvedType(name='?'))
        expr.resolved_type = HirTupleType(elements=element_types)

    def _infer_dict_literal(self, expr: HirDictLiteral):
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

    def _infer_set_literal(self, expr: HirSetLiteral):
        elem_type = None
        for element in expr.elements:
            self._infer_expr(element)
            elem_type = elem_type or element.resolved_type
            if elem_type and element.resolved_type:
                self._check_assignable(elem_type, element.resolved_type)
        expr.resolved_type = HirSetType(inner=elem_type or HirUnresolvedType(name='?'))
        self._check_hashable_runtime_type(expr.resolved_type.inner, "set element")
