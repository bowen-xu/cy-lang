"""Semantic analysis for generic bracket intrinsics (``sizeof[T]``, ``ptr[T]``, ``ptr_init[T]``)."""

from __future__ import annotations

from typing import Protocol, cast

from cyc.hir.call_resolution import lookup_method_overloads, resolve_call_overload
from cyc.hir.expression_nodes import HirPtrIntrinsicKind
from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirCall,
    HirClass,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirNameRef,
    HirParam,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirSlice,
    HirSubscript,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.ptr_intrinsic_calls import (
    PtrBuiltinCallHost,
    PtrBuiltinCallSupport,
    is_none_or_void_primitive,
)

__all__: list[str] = [
    "PtrGenericIntrinsicHost",
    "infer_ptr_generic_cons_expr",
    "infer_ptr_generic_type_object_expr",
]

_GENERIC_INTRINSIC_NAMES: frozenset[str] = frozenset(
    {
        "sizeof",
        "alignof",
        "type_desc",
        "ptr",
        "ptr_init",
        "ptr_destroy",
        "alloc",
        "realloc",
    }
)


class PtrGenericIntrinsicHost(PtrBuiltinCallHost, Protocol):
    """Semantic host capabilities required for ``NAME[T](...)`` pointer intrinsics."""

    @property
    def _classes(self) -> dict[str, HirClass]: ...
    def _infer_expr(self, expr: HirExpression) -> None: ...
    def _infer_class(self, cls: HirClass) -> None: ...
    def _box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr: ...
    def _complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ) -> None: ...


def _is_direct_constructor_for_class(expr: HirExpression, cls: HirClass) -> bool:
    call: HirExpression = expr
    if isinstance(expr, HirGenericClassConsExpr):
        candidate = expr.call_metadata.fallback or expr.resolved_call
        if candidate is None:
            return False
        call = candidate
    return (
        isinstance(call, HirCall)
        and isinstance(call.callee, HirNameRef)
        and isinstance(call.callee.resolved_def, HirClass)
        and call.callee.resolved_def.name == cls.name
    )


def _make_intrinsic_fallback_call(
    expr: HirGenericClassConsExpr,
    *,
    kind: HirPtrIntrinsicKind,
    element_type: HirType,
    resolved_type: HirType,
) -> HirCall:
    callee = HirNameRef(name=expr.class_name)
    callee.scope = expr.scope
    fallback = HirCall(
        callee=callee,
        args=list(expr.args),
        kwargs={},
        kw_unpack_args=[],
        source_entries=list(expr.source_entries),
    )
    fallback.scope = expr.scope
    fallback.ptr_intrinsic_kind = kind
    fallback.ptr_intrinsic_element_type = element_type
    fallback.resolved_type = resolved_type
    expr.intrinsic_kind = kind
    expr.call_metadata.fallback = fallback
    expr.resolved_type = resolved_type
    return fallback


class _PtrGenericIntrinsicSupport(PtrBuiltinCallSupport, PtrGenericIntrinsicHost, Protocol):
    """Execute ``NAME[T](...)`` pointer intrinsic inference within the semantic host hierarchy."""

    def infer_type_object_expr(self, expr: HirGenericClassTypeObjectExpr) -> bool:
        """Infer ``ptr[T]`` when used as a type-object receiver (e.g. ``ptr[T].null()``)."""

        if (
            isinstance(expr.resolved_def, (HirClass, HirVarDecl, HirParam))
            or expr.class_name != "ptr"
        ):
            return False
        if len(expr.type_args) != 1:
            raise self._type_error_cls("ptr[T] expects exactly 1 type argument")
        elem_type = PtrBuiltinCallSupport.require_resolved_type(
            self, expr.type_args[0], "ptr[T] element type has no resolution"
        )
        if isinstance(elem_type, HirUnresolvedType) and elem_type.name in self._classes:
            self._infer_class(self._classes[elem_type.name])
        expr.type_args[0] = elem_type
        expr.resolved_type = HirTypeObjectType(inner=HirPtrType(inner=elem_type))
        return True

    def infer_cons_expr(self, expr: HirGenericClassConsExpr) -> bool:
        """Infer ``sizeof[T]()``, ``alignof[T]()``, ``ptr[T]()``, ``ptr_init[T]``, and peers."""

        if (
            isinstance(expr.resolved_def, (HirClass, HirVarDecl, HirParam))
            or expr.class_name not in _GENERIC_INTRINSIC_NAMES
        ):
            return False
        name = expr.class_name
        if expr.kwargs or expr.kw_unpack_args:
            raise self._type_error_cls(f"{name}[T] does not accept keyword arguments")
        if len(expr.type_args) != 1:
            raise self._type_error_cls(f"{name}[T] expects exactly 1 type argument")

        for arg in expr.args:
            self._infer_expr(arg)

        elem_type = PtrBuiltinCallSupport.require_resolved_type(
            self, expr.type_args[0], f"{name}[T] type argument has no resolution"
        )
        expr.type_args[0] = elem_type
        _PtrGenericIntrinsicSupport._infer_nested_class_types(self, elem_type, set())

        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        none_type = HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        ptr_type = HirPtrType(inner=elem_type)

        if name == "type_desc":
            if expr.args:
                raise self._type_error_cls("type_desc[T]() expects no arguments")
            _ = _make_intrinsic_fallback_call(
                expr,
                kind="type_desc",
                element_type=elem_type,
                resolved_type=HirUrefType(),
            )
            return True

        if name in {"sizeof", "alignof"}:
            if expr.args:
                raise self._type_error_cls(f"{name}[T]() expects no arguments")
            kind: HirPtrIntrinsicKind = "sizeof" if name == "sizeof" else "alignof"
            _ = _make_intrinsic_fallback_call(
                expr,
                kind=kind,
                element_type=elem_type,
                resolved_type=int64_type,
            )
            return True

        if name == "ptr":
            if len(expr.args) == 1:
                coerced = self._coerce_cref_rvalue(expr.args[0])
                arg_type = PtrBuiltinCallSupport.require_resolved_type(
                    self, coerced.resolved_type, "ptr[T] argument has no inferred type"
                )
                if not is_none_or_void_primitive(arg_type):
                    raise self._type_error_cls(
                        "ptr[T]() accepts no arguments or None; "
                        + "use ptr[T].from_uref(...) for raw casts"
                    )
                expr.args = []
            elif expr.args:
                raise self._type_error_cls("ptr[T]() expects no arguments")
            _ = _make_intrinsic_fallback_call(
                expr,
                kind="null",
                element_type=elem_type,
                resolved_type=ptr_type,
            )
            return True

        if name == "alloc":
            if len(expr.args) != 1:
                raise self._type_error_cls("alloc[T] expects exactly one count argument")
            expr.args[0] = PtrBuiltinCallSupport.check_int64_arg(
                self, expr.args[0], "alloc[T] count"
            )
            _ = _make_intrinsic_fallback_call(
                expr,
                kind="alloc",
                element_type=elem_type,
                resolved_type=ptr_type,
            )
            return True

        if name == "realloc":
            if len(expr.args) != 2:
                raise self._type_error_cls("realloc[T] expects (ptr[T], count)")
            expr.args[0] = self._coerce_cref_rvalue(expr.args[0])
            ptr_arg_type = PtrBuiltinCallSupport.require_resolved_type(
                self,
                expr.args[0].resolved_type,
                "realloc[T] pointer has no inferred type",
            )
            self._check_assignable(ptr_type, ptr_arg_type)
            expr.args[1] = PtrBuiltinCallSupport.check_int64_arg(
                self, expr.args[1], "realloc[T] count"
            )
            _ = _make_intrinsic_fallback_call(
                expr,
                kind="realloc",
                element_type=elem_type,
                resolved_type=ptr_type,
            )
            return True

        if name == "ptr_destroy":
            if len(expr.args) != 1:
                raise self._type_error_cls("ptr_destroy[T] expects exactly one ptr[T] argument")
            expr.args[0] = self._coerce_cref_rvalue(expr.args[0])
            dst_type = PtrBuiltinCallSupport.require_resolved_type(
                self,
                expr.args[0].resolved_type,
                "ptr_destroy[T] destination has no inferred type",
            )
            if is_none_or_void_primitive(dst_type):
                raise self._type_error_cls("ptr_destroy[T] destination cannot be None")
            self._check_assignable(ptr_type, dst_type)
            _ = _make_intrinsic_fallback_call(
                expr,
                kind="destroy",
                element_type=elem_type,
                resolved_type=none_type,
            )
            return True

        _PtrGenericIntrinsicSupport._infer_ptr_init(
            self, expr, elem_type=elem_type, ptr_type=ptr_type
        )
        return True

    def _infer_nested_class_types(self, typ: HirType, visited: set[str]) -> None:
        if isinstance(typ, HirUnresolvedType):
            if typ.name in self._classes and typ.name not in visited:
                visited.add(typ.name)
                self._infer_class(self._classes[typ.name])
            return
        if isinstance(typ, (HirPtrType, HirRefType, HirCrefType, HirArrayType)):
            _PtrGenericIntrinsicSupport._infer_nested_class_types(self, typ.inner, visited)
            return
        if isinstance(typ, HirTupleType):
            for elem in typ.elements:
                _PtrGenericIntrinsicSupport._infer_nested_class_types(self, elem, visited)
            return
        if isinstance(typ, (HirVariantType, HirUnionType)):
            for member in typ.members:
                _PtrGenericIntrinsicSupport._infer_nested_class_types(self, member, visited)

    def _infer_ptr_init(
        self,
        expr: HirGenericClassConsExpr,
        *,
        elem_type: HirType,
        ptr_type: HirPtrType,
    ) -> None:
        if len(expr.args) != 2:
            raise self._type_error_cls("ptr_init[T] expects (dst: ptr[T], value: T)")
        expr.args[0] = self._coerce_cref_rvalue(expr.args[0])
        dst_type = PtrBuiltinCallSupport.require_resolved_type(
            self,
            expr.args[0].resolved_type,
            "ptr_init[T] destination has no inferred type",
        )
        if is_none_or_void_primitive(dst_type):
            raise self._type_error_cls("ptr_init[T] destination cannot be None")
        self._check_assignable(ptr_type, dst_type)

        raw_value_expr = expr.args[1]
        value_expr = self._coerce_cref_rvalue(raw_value_expr, elem_type)
        expr.args[1] = value_expr
        value_type = PtrBuiltinCallSupport.require_resolved_type(
            self, value_expr.resolved_type, "ptr_init[T] value has no inferred type"
        )
        self._check_assignable(elem_type, value_type)
        if (
            isinstance(elem_type, (HirVariantType, HirUnionType))
            and not isinstance(value_expr, HirVariantConsExpr)
            and not isinstance(value_type, (HirVariantType, HirUnionType))
        ):
            value_expr = self._box_variant_expr(elem_type, value_expr)
            expr.args[1] = value_expr

        none_type = HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        fallback = _make_intrinsic_fallback_call(
            expr,
            kind="init",
            element_type=elem_type,
            resolved_type=none_type,
        )
        raw_value_type = PtrBuiltinCallSupport.resolve_optional_type(
            self, raw_value_expr.resolved_type
        )
        assign_source_expr = (
            raw_value_expr
            if isinstance(raw_value_type, HirCrefType)
            else expr.args[1]
        )
        _PtrGenericIntrinsicSupport._resolve_ptr_init_class_assign(
            self, fallback, elem_type, assign_source_expr
        )

    def _can_bind_cref_directly(self, expr: HirExpression) -> bool:
        candidate = expr
        if (
            isinstance(candidate, HirGenericClassTypeObjectExpr)
            and candidate.subscript_fallback is not None
        ):
            candidate = candidate.subscript_fallback
        expr_type = PtrBuiltinCallSupport.resolve_optional_type(self, candidate.resolved_type)
        if isinstance(expr_type, HirCrefType):
            return True
        if isinstance(candidate, HirSubscript):
            if isinstance(candidate.index, HirSlice):
                return False
            if isinstance(candidate.resolved_getitem_function, HirFunction):
                ret = PtrBuiltinCallSupport.resolve_optional_type(
                    self, candidate.resolved_getitem_function.return_type
                )
                return isinstance(ret, (HirRefType, HirCrefType))
            return True
        if isinstance(candidate, (HirNameRef, HirAttr)):
            return True
        if isinstance(candidate, HirCall) and not candidate.args and not candidate.kwargs:
            callee_type = PtrBuiltinCallSupport.resolve_optional_type(
                self, candidate.callee.resolved_type
            )
            return isinstance(callee_type, HirRefType) or isinstance(expr_type, HirRefType)
        return False

    def _resolve_ptr_init_class_assign(
        self,
        fallback: HirCall,
        elem_type: HirType,
        value_expr: HirExpression,
    ) -> None:
        if not isinstance(elem_type, HirUnresolvedType):
            return
        cls = self._classes.get(elem_type.name)
        if cls is None or _is_direct_constructor_for_class(value_expr, cls):
            return
        overloads = lookup_method_overloads(cls, "__assign__", self._classes)
        if overloads is None:
            return

        def resolve_non_null(typ: HirType) -> HirType:
            return PtrBuiltinCallSupport.require_resolved_type(
                self, typ, "ptr_init class assignment type has no resolution"
            )

        fake_call = HirCall(
            callee=HirNameRef(name="__assign__"),
            args=[value_expr],
            kwargs={},
        )
        fake_call.args[0].resolved_type = value_expr.resolved_type
        assign_func = resolve_call_overload(
            overloads,
            f"{cls.name}.__assign__",
            fake_call,
            resolve_type=resolve_non_null,
            check_assignable=self._check_assignable,
            skip_self=True,
            error_type=self._type_error_cls,
        )
        if len(assign_func.params) >= 2:
            param_type = PtrBuiltinCallSupport.resolve_optional_type(
                self,
                assign_func.params[1].type_annotation or assign_func.params[1].resolved_type,
            )
            if isinstance(
                param_type, HirCrefType
            ) and not _PtrGenericIntrinsicSupport._can_bind_cref_directly(self, value_expr):
                placeholder = HirNameRef(name="__ptr_init_rvalue_src__")
                placeholder.resolved_type = param_type
                fake_call.args[0] = placeholder
                self._complete_and_coerce_call_args(fake_call, assign_func, skip_self=True)
                fake_call.args[0] = value_expr
                fallback.class_assign_function = assign_func
                fallback.class_assign_arguments = fake_call.args
                return
        self._complete_and_coerce_call_args(fake_call, assign_func, skip_self=True)
        fallback.class_assign_function = assign_func
        fallback.class_assign_arguments = fake_call.args


def infer_ptr_generic_type_object_expr(
    host: object,
    expr: HirGenericClassTypeObjectExpr,
) -> bool:
    """Infer ``ptr[T]`` when used as a type-object receiver (e.g. ``ptr[T].null()``)."""

    return _PtrGenericIntrinsicSupport.infer_type_object_expr(
        cast(_PtrGenericIntrinsicSupport, host), expr
    )


def infer_ptr_generic_cons_expr(
    host: object,
    expr: HirGenericClassConsExpr,
) -> bool:
    """Infer generic intrinsic calls ``sizeof[T]()``, ``ptr[T]()``, ``ptr_init[T]``, and peers."""

    return _PtrGenericIntrinsicSupport.infer_cons_expr(
        cast(_PtrGenericIntrinsicSupport, host), expr
    )
