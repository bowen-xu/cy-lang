"""Semantic analysis helpers for raw-pointer builtin calls, methods, and type checks."""

from __future__ import annotations

from typing import Protocol, cast, overload

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirCrefType,
    HirExpression,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirType,
    HirTypeObjectType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.hir.type_identity import semantic_types_equal

__all__: list[str] = [
    "PtrBuiltinCallHost",
    "PtrBuiltinCallSupport",
    "check_int64_ptr_arg",
    "check_same_ptr_element_types",
    "infer_ptr_attr_call",
    "infer_ptr_free_call",
    "is_none_or_void_primitive",
    "require_resolved_ptr_type",
]

_TYPE_ARG_REQUIRED_INTRINSICS: frozenset[str] = frozenset(
    {"sizeof", "alignof", "type_desc", "ptr_init", "ptr_destroy"}
)

_READONLY_PTR_METHODS: frozenset[str] = frozenset(
    {"is_null", "as_uref", "as_ref", "as_cref", "realloc"}
)


class PtrBuiltinCallHost(Protocol):
    """Minimal semantic host capabilities required for ``ptr[T]`` builtin calls."""

    _type_error_cls: type[Exception]

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...
    @overload
    def _resolve_type(self, typ: None) -> None: ...
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None: ...
    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression: ...


def is_none_or_void_primitive(typ: HirType | None) -> bool:
    """Return whether ``typ`` is ``NoneType`` or ``void``."""

    return isinstance(typ, HirPrimitiveType) and typ.kind in {
        PrimitiveKind.NONETYPE,
        PrimitiveKind.VOID,
    }


class PtrBuiltinCallSupport(PtrBuiltinCallHost, Protocol):
    """Execute ``ptr[T]`` builtin and method inference inside the semantic host hierarchy."""

    def resolve_optional_type(self, typ: HirType | None) -> HirType | None:
        """Resolve an optional HIR type without exposing ``Any``."""

        if typ is None:
            return None
        return self._resolve_type(typ)

    def require_resolved_type(self, typ: HirType | None, message: str) -> HirType:
        """Return a non-null resolved HIR type or raise the semantic error."""

        resolved = PtrBuiltinCallSupport.resolve_optional_type(self, typ)
        if resolved is None:
            raise self._type_error_cls(message)
        return resolved

    def check_int64_arg(self, expr: HirExpression, label: str) -> HirExpression:
        """Coerce ``expr`` from ``cref`` and validate ``int64`` assignability."""

        coerced = self._coerce_cref_rvalue(expr)
        arg_type = PtrBuiltinCallSupport.require_resolved_type(
            self, coerced.resolved_type, f"{label} has no inferred type"
        )
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), arg_type)
        return coerced

    def infer_free_call(self, expr: HirCall, name: str) -> bool:
        """Infer ``alloc``, ``realloc``, ``dealloc``, descriptor helpers, and diagnostics."""

        if name in _TYPE_ARG_REQUIRED_INTRINSICS:
            raise self._type_error_cls(f"{name} requires an explicit type argument: {name}[T](...)")
        if name == "alloc":
            PtrBuiltinCallSupport._infer_alloc_free_call(self, expr)
            return True
        if name == "realloc":
            PtrBuiltinCallSupport._infer_realloc_free_call(self, expr)
            return True
        if name == "dealloc":
            PtrBuiltinCallSupport._infer_dealloc_free_call(self, expr)
            return True
        if name in {
            "type_desc_copy_init",
            "type_desc_drop",
            "type_desc_hash",
            "type_desc_eq",
            "ptr_memcpy",
            "ptr_memmove",
            "ptr_trap",
            "eh_is_active_unwind",
            "eh_terminate",
        }:
            PtrBuiltinCallSupport._infer_runtime_witness_free_call(self, expr, name)
            return True
        return False

    def _check_uref_arg(self, expr: HirExpression, label: str) -> HirExpression:
        coerced = self._coerce_cref_rvalue(expr)
        arg_type = PtrBuiltinCallSupport.require_resolved_type(
            self, coerced.resolved_type, f"{label} has no inferred type"
        )
        if not (isinstance(arg_type, HirUrefType) or is_none_or_void_primitive(arg_type)):
            self._check_assignable(HirUrefType(), arg_type)
        return coerced

    def _check_bool_arg(self, expr: HirExpression, label: str) -> HirExpression:
        coerced = self._coerce_cref_rvalue(expr)
        arg_type = PtrBuiltinCallSupport.require_resolved_type(
            self, coerced.resolved_type, f"{label} has no inferred type"
        )
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.BOOL), arg_type)
        return coerced

    def _infer_runtime_witness_free_call(self, expr: HirCall, name: str) -> None:
        if expr.kwargs or expr.kw_unpack_args:
            raise self._type_error_cls(f"{name} does not accept keyword arguments")
        none_type = HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        if name == "type_desc_copy_init":
            if len(expr.args) != 3:
                raise self._type_error_cls(
                    "type_desc_copy_init expects (desc: uref, dst: uref, src: uref)"
                )
            expr.args[0] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[0], "desc")
            expr.args[1] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[1], "dst")
            expr.args[2] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[2], "src")
            expr.ptr_intrinsic_kind = "type_desc_copy_init"
            expr.resolved_type = none_type
            return
        if name == "type_desc_drop":
            if len(expr.args) != 3:
                raise self._type_error_cls(
                    "type_desc_drop expects (desc: uref, slot: uref, active_unwind: bool)"
                )
            expr.args[0] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[0], "desc")
            expr.args[1] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[1], "slot")
            expr.args[2] = PtrBuiltinCallSupport._check_bool_arg(
                self, expr.args[2], "active_unwind"
            )
            expr.ptr_intrinsic_kind = "type_desc_drop"
            expr.resolved_type = none_type
            return
        if name == "type_desc_hash":
            if len(expr.args) != 2:
                raise self._type_error_cls("type_desc_hash expects (desc: uref, slot: uref)")
            expr.args[0] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[0], "desc")
            expr.args[1] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[1], "slot")
            expr.ptr_intrinsic_kind = "type_desc_hash"
            expr.resolved_type = int64_type
            return
        if name == "type_desc_eq":
            if len(expr.args) != 3:
                raise self._type_error_cls(
                    "type_desc_eq expects (desc: uref, lhs: uref, rhs: uref)"
                )
            expr.args[0] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[0], "desc")
            expr.args[1] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[1], "lhs")
            expr.args[2] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[2], "rhs")
            expr.ptr_intrinsic_kind = "type_desc_eq"
            expr.resolved_type = bool_type
            return
        if name in {"ptr_memcpy", "ptr_memmove"}:
            if len(expr.args) != 3:
                raise self._type_error_cls(
                    f"{name} expects (dst: uref, src: uref, byte_len: int64)"
                )
            expr.args[0] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[0], "dst")
            expr.args[1] = PtrBuiltinCallSupport._check_uref_arg(self, expr.args[1], "src")
            expr.args[2] = PtrBuiltinCallSupport.check_int64_arg(self, expr.args[2], "byte_len")
            expr.ptr_intrinsic_kind = "ptr_memcpy" if name == "ptr_memcpy" else "ptr_memmove"
            expr.resolved_type = none_type
            return
        if name == "eh_is_active_unwind":
            if expr.args:
                raise self._type_error_cls("eh_is_active_unwind() expects no arguments")
            expr.ptr_intrinsic_kind = "eh_is_active_unwind"
            expr.resolved_type = bool_type
            return
        if expr.args:
            raise self._type_error_cls(f"{name}() expects no arguments")
        expr.ptr_intrinsic_kind = "ptr_trap" if name == "ptr_trap" else "eh_terminate"
        expr.resolved_type = none_type

    def _infer_alloc_free_call(self, expr: HirCall) -> None:
        if expr.kwargs or expr.kw_unpack_args:
            raise self._type_error_cls("alloc does not accept keyword arguments")
        if len(expr.args) == 1:
            expr.args[0] = PtrBuiltinCallSupport.check_int64_arg(
                self, expr.args[0], "alloc byte count"
            )
            expr.ptr_intrinsic_kind = "bytes_alloc"
            expr.ptr_intrinsic_element_type = HirPrimitiveType(kind=PrimitiveKind.UINT8)
            expr.resolved_type = HirUrefType()
            return
        if len(expr.args) != 2:
            raise self._type_error_cls("alloc expects alloc(Type, count) or alloc(bytes)")
        type_arg_type = PtrBuiltinCallSupport.resolve_optional_type(
            self, expr.args[0].resolved_type
        )
        if not isinstance(type_arg_type, HirTypeObjectType):
            raise self._type_error_cls("alloc first argument must be a type object")
        expr.args[1] = PtrBuiltinCallSupport.check_int64_arg(self, expr.args[1], "alloc count")
        elem_type = PtrBuiltinCallSupport.require_resolved_type(
            self, type_arg_type.inner, "alloc element type has no resolution"
        )
        expr.alloc_element_type = elem_type
        expr.resolved_type = HirRefType(inner=elem_type)

    def _infer_realloc_free_call(self, expr: HirCall) -> None:
        if expr.kwargs or expr.kw_unpack_args or len(expr.args) != 2:
            raise self._type_error_cls(
                "realloc expects realloc(ptr[T], count) or realloc(uref, bytes)"
            )
        expr.args[0] = self._coerce_cref_rvalue(expr.args[0])
        ptr_type = PtrBuiltinCallSupport.require_resolved_type(
            self, expr.args[0].resolved_type, "realloc pointer has no inferred type"
        )
        expr.args[1] = PtrBuiltinCallSupport.check_int64_arg(self, expr.args[1], "realloc count")
        if isinstance(ptr_type, HirPtrType):
            elem_type = PtrBuiltinCallSupport.require_resolved_type(
                self, ptr_type.inner, "realloc element type has no resolution"
            )
            expr.ptr_intrinsic_kind = "realloc"
            expr.ptr_intrinsic_element_type = elem_type
            expr.resolved_type = HirPtrType(inner=elem_type)
            return
        if isinstance(ptr_type, HirUrefType):
            expr.ptr_intrinsic_kind = "bytes_realloc"
            expr.ptr_intrinsic_element_type = HirPrimitiveType(kind=PrimitiveKind.UINT8)
            expr.resolved_type = HirUrefType()
            return
        raise self._type_error_cls("realloc first argument must be ptr[T] or uref")

    def _infer_dealloc_free_call(self, expr: HirCall) -> None:
        if expr.kwargs or expr.kw_unpack_args or len(expr.args) != 1:
            raise self._type_error_cls("dealloc expects exactly one pointer/ref argument")
        expr.args[0] = self._coerce_cref_rvalue(expr.args[0])
        arg_type = PtrBuiltinCallSupport.require_resolved_type(
            self, expr.args[0].resolved_type, "dealloc argument has no inferred type"
        )
        if not isinstance(arg_type, (HirPtrType, HirRefType, HirUrefType)):
            raise self._type_error_cls("dealloc argument must be ptr[T], uref, or ref[T]")
        expr.dealloc_reference_type = arg_type
        expr.ptr_intrinsic_kind = "dealloc"
        expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    def infer_attr_call(self, expr: HirCall) -> bool:
        """Infer ``ptr[T]`` type-object methods and ``ptr[T]`` instance methods."""

        if not isinstance(expr.callee, HirAttr):
            return False
        callee = expr.callee
        resolved_obj_type = PtrBuiltinCallSupport.resolve_optional_type(
            self, callee.obj.resolved_type
        )

        if isinstance(resolved_obj_type, HirTypeObjectType) and isinstance(
            resolved_obj_type.inner, HirPtrType
        ):
            ptr_type = HirPtrType(
                inner=PtrBuiltinCallSupport.require_resolved_type(
                    self,
                    resolved_obj_type.inner.inner,
                    "ptr[T] element type has no resolution",
                )
            )
            return PtrBuiltinCallSupport._infer_type_object_method(
                self, expr, callee.name, ptr_type
            )

        if isinstance(resolved_obj_type, HirCrefType) and isinstance(
            PtrBuiltinCallSupport.resolve_optional_type(self, resolved_obj_type.inner),
            HirPtrType,
        ):
            if callee.name not in _READONLY_PTR_METHODS:
                raise self._type_error_cls(f"ptr[T] has no method {callee.name}")
            callee.obj = self._coerce_cref_rvalue(callee.obj)
            resolved_obj_type = PtrBuiltinCallSupport.resolve_optional_type(
                self, callee.obj.resolved_type
            )

        if isinstance(resolved_obj_type, HirPtrType):
            elem_type = PtrBuiltinCallSupport.require_resolved_type(
                self, resolved_obj_type.inner, "ptr[T] element type has no resolution"
            )
            return PtrBuiltinCallSupport._infer_instance_method(
                self,
                expr,
                callee.name,
                HirPtrType(inner=elem_type),
            )
        return False

    def _infer_type_object_method(
        self,
        expr: HirCall,
        method_name: str,
        ptr_type: HirPtrType,
    ) -> bool:
        if expr.kwargs or expr.kw_unpack_args:
            raise self._type_error_cls(f"ptr[T].{method_name} does not accept keyword arguments")
        if method_name == "null":
            if expr.args:
                raise self._type_error_cls("ptr[T].null() expects no arguments")
            expr.ptr_intrinsic_kind = "null"
            expr.ptr_intrinsic_element_type = ptr_type.inner
            expr.resolved_type = ptr_type
            return True
        if method_name == "from_uref":
            if len(expr.args) != 1:
                raise self._type_error_cls("ptr[T].from_uref expects exactly one uref argument")
            expr.args[0] = self._coerce_cref_rvalue(expr.args[0])
            raw_type = PtrBuiltinCallSupport.require_resolved_type(
                self,
                expr.args[0].resolved_type,
                "from_uref argument has no inferred type",
            )
            if not (isinstance(raw_type, HirUrefType) or is_none_or_void_primitive(raw_type)):
                raise self._type_error_cls("ptr[T].from_uref argument must be uref")
            expr.ptr_intrinsic_kind = "from_uref"
            expr.ptr_intrinsic_element_type = ptr_type.inner
            expr.resolved_type = ptr_type
            return True
        if method_name == "from_cref":
            if len(expr.args) != 1:
                raise self._type_error_cls("ptr[T].from_cref expects exactly one cref[T] argument")
            arg_type = PtrBuiltinCallSupport.require_resolved_type(
                self,
                expr.args[0].resolved_type,
                "from_cref argument has no inferred type",
            )
            if not isinstance(arg_type, HirCrefType):
                raise self._type_error_cls(
                    f"ptr[{ptr_type.inner}].from_cref argument must be cref[{ptr_type.inner}]"
                )
            PtrBuiltinCallSupport.check_same_element_types(
                self,
                ptr_type,
                HirPtrType(inner=arg_type.inner),
                "from_cref",
            )
            expr.ptr_intrinsic_kind = "from_cref"
            expr.ptr_intrinsic_element_type = ptr_type.inner
            expr.resolved_type = ptr_type
            return True
        if method_name == "alloc":
            if len(expr.args) != 1:
                raise self._type_error_cls("ptr[T].alloc expects exactly one count argument")
            expr.args[0] = PtrBuiltinCallSupport.check_int64_arg(
                self, expr.args[0], "ptr[T].alloc count"
            )
            expr.ptr_intrinsic_kind = "alloc"
            expr.ptr_intrinsic_element_type = ptr_type.inner
            expr.resolved_type = ptr_type
            return True
        raise self._type_error_cls(f"type[ptr[T]] has no method {method_name}")

    def _infer_instance_method(
        self,
        expr: HirCall,
        method_name: str,
        ptr_type: HirPtrType,
    ) -> bool:
        if expr.kwargs or expr.kw_unpack_args:
            raise self._type_error_cls(f"ptr[T].{method_name} does not accept keyword arguments")
        if method_name == "is_null":
            if expr.args:
                raise self._type_error_cls("ptr[T].is_null() expects no arguments")
            expr.ptr_intrinsic_kind = "is_null"
            expr.ptr_intrinsic_element_type = ptr_type.inner
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            return True
        if method_name == "as_uref":
            if expr.args:
                raise self._type_error_cls("ptr[T].as_uref() expects no arguments")
            expr.ptr_intrinsic_kind = "as_uref"
            expr.ptr_intrinsic_element_type = ptr_type.inner
            expr.resolved_type = HirUrefType()
            return True
        if method_name == "as_ref":
            if expr.args:
                raise self._type_error_cls("ptr[T].as_ref() expects no arguments")
            expr.ptr_intrinsic_kind = "as_ref"
            expr.ptr_intrinsic_element_type = ptr_type.inner
            expr.resolved_type = HirRefType(inner=ptr_type.inner)
            return True
        if method_name == "as_cref":
            if expr.args:
                raise self._type_error_cls("ptr[T].as_cref() expects no arguments")
            expr.ptr_intrinsic_kind = "as_cref"
            expr.ptr_intrinsic_element_type = ptr_type.inner
            expr.resolved_type = HirCrefType(inner=ptr_type.inner)
            return True
        if method_name == "realloc":
            if len(expr.args) != 1:
                raise self._type_error_cls("ptr[T].realloc expects exactly one count argument")
            expr.args[0] = PtrBuiltinCallSupport.check_int64_arg(
                self, expr.args[0], "ptr[T].realloc count"
            )
            expr.ptr_intrinsic_kind = "realloc"
            expr.ptr_intrinsic_element_type = ptr_type.inner
            expr.resolved_type = ptr_type
            return True
        raise self._type_error_cls(f"ptr[{ptr_type.inner}] has no method {method_name}")

    def check_same_element_types(
        self,
        left: HirPtrType,
        right: HirPtrType,
        op: str,
    ) -> None:
        """Ensure two ``ptr[T]`` operands point to identical resolved element types."""

        if not semantic_types_equal(
            PtrBuiltinCallSupport.require_resolved_type(
                self, left.inner, "pointer element type unresolved"
            ),
            PtrBuiltinCallSupport.require_resolved_type(
                self, right.inner, "pointer element type unresolved"
            ),
        ):
            raise self._type_error_cls(
                f"Incompatible raw pointer types for {op}: {left} and {right}"
            )


def require_resolved_ptr_type(
    host: PtrBuiltinCallHost, typ: HirType | None, message: str
) -> HirType:
    """Resolve ``typ`` against ``host`` and reject ``None``."""

    return PtrBuiltinCallSupport.require_resolved_type(
        cast(PtrBuiltinCallSupport, host), typ, message
    )


def check_int64_ptr_arg(host: PtrBuiltinCallHost, expr: HirExpression, label: str) -> HirExpression:
    """Coerce ``expr`` from ``cref`` and check ``int64`` assignability."""

    return PtrBuiltinCallSupport.check_int64_arg(cast(PtrBuiltinCallSupport, host), expr, label)


def infer_ptr_free_call(
    host: PtrBuiltinCallHost,
    expr: HirCall,
    name: str,
) -> bool:
    """Infer ``alloc``, ``realloc``, ``dealloc``, and bare intrinsic diagnostics."""

    return PtrBuiltinCallSupport.infer_free_call(cast(PtrBuiltinCallSupport, host), expr, name)


def infer_ptr_attr_call(host: PtrBuiltinCallHost, expr: HirCall) -> bool:
    """Infer ``ptr[T]`` type-object methods and ``ptr[T]`` instance methods."""

    return PtrBuiltinCallSupport.infer_attr_call(cast(PtrBuiltinCallSupport, host), expr)


def check_same_ptr_element_types(
    host: PtrBuiltinCallHost,
    left: HirPtrType,
    right: HirPtrType,
    op: str,
) -> None:
    """Ensure two ``ptr[T]`` operands point to identical resolved element types."""

    PtrBuiltinCallSupport.check_same_element_types(
        cast(PtrBuiltinCallSupport, host), left, right, op
    )
