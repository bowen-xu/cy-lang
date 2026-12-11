"""Validate runtime container shape constraints for HIR types."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast, override

from cyc.hir.call_resolution import lookup_method_overloads
from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.nodes import (
    HirCrefType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirLiteral,
    HirNode,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase

__all__: list[str] = ["RuntimeShapeTypeCheckMixin"]


type _ArraySize = int | str | HirNode | None


class _MethodOverloadResolver(Protocol):
    """Declare the overload lookup capability used by runtime shape checks."""

    def resolve(
        self,
        arg_types: list[HirType],
        kwargs: dict[str, HirType] | None = None,
        *,
        resolve_type: Callable[[HirType], HirType],
        check_assignable: Callable[[HirType, HirType], None],
        skip_self: bool = False,
    ) -> HirFunction | None:
        """Return the overload satisfying the argument constraints."""
        ...


class RuntimeShapeTypeCheckMixin(TypeCheckMixinBase):
    """Validate the runtime shape of container elements, array lengths, and nominal subclasses."""

    @override
    def _is_none_type(self, typ: HirType) -> bool:
        typ = self._resolve_type(typ)
        return isinstance(typ, HirPrimitiveType) and typ.kind == PrimitiveKind.NONETYPE

    @override
    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None:
        t = self._resolve_type(t)
        supported = {
            PrimitiveKind.INT8,
            PrimitiveKind.INT16,
            PrimitiveKind.INT32,
            PrimitiveKind.INT64,
            PrimitiveKind.UINT8,
            PrimitiveKind.UINT16,
            PrimitiveKind.UINT32,
            PrimitiveKind.UINT64,
            PrimitiveKind.FLOAT32,
            PrimitiveKind.FLOAT64,
            PrimitiveKind.BOOL,
            PrimitiveKind.STR,
        }
        if isinstance(t, HirUnresolvedType) and t.name == "?":
            return
        if isinstance(t, HirPrimitiveType) and t.kind in supported:
            return
        if isinstance(t, HirVariantType):
            for member in t.members:
                self._check_hashable_runtime_type(member, f"{role} variant member")
            return
        if isinstance(t, HirFuncType):
            raise self._type_error_cls(
                f"{role} callable type {t} is not hashable; runtime callable uses "
                + "std::function-style copied closure values"
            )
        if isinstance(t, HirUnresolvedType) and t.name in self._classes:
            self._check_hashable_class_type(t, role)
            return
        raise self._type_error_cls(
            f"{role} type {t} is not supported by the current raw-buffer hash runtime"
        )

    def _check_hashable_class_type(self, typ: HirUnresolvedType, role: str) -> None:
        cls = self._classes.get(typ.name)
        if cls is None:
            raise self._type_error_cls(f"{role} type {typ} is not a known class")

        hash_overloads = lookup_method_overloads(cls, "__hash__", self._classes)
        if hash_overloads is None:
            raise self._type_error_cls(
                f"{role} type {typ.name} must define __hash__(self) -> int64"
            )
        hash_func = cast(_MethodOverloadResolver, hash_overloads).resolve(
            [],
            {},
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
        )
        if hash_func is None:
            raise self._type_error_cls(
                f"{role} type {typ.name} must define __hash__(self) -> int64"
            )
        hash_return_type = hash_func.return_type or HirPrimitiveType(
            kind=PrimitiveKind.NONETYPE
        )
        self._check_assignable(
            HirPrimitiveType(kind=PrimitiveKind.INT64),
            hash_return_type,
        )

        eq_overloads = lookup_method_overloads(cls, "__eq__", self._classes)
        expected_signature = f"__eq__(self, other: cref[{typ.name}]) -> bool"
        if eq_overloads is None:
            raise self._type_error_cls(
                f"{role} type {typ.name} must define {expected_signature}"
            )
        eq_func = cast(_MethodOverloadResolver, eq_overloads).resolve(
            [HirCrefType(inner=typ)],
            {},
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
        )
        if eq_func is None:
            raise self._type_error_cls(
                f"{role} type {typ.name} must define {expected_signature}"
            )
        equality_return_type = eq_func.return_type or HirPrimitiveType(
            kind=PrimitiveKind.NONETYPE
        )
        self._check_assignable(
            HirPrimitiveType(kind=PrimitiveKind.BOOL),
            equality_return_type,
        )

    @override
    def _resolve_array_size(self, size: _ArraySize) -> int | str | None:
        if size is None:
            return None
        if isinstance(size, str):
            if size == "...":
                return size
            raise self._type_error_cls("Array size must be a compile-time integer")
        if isinstance(size, int):
            return size
        if (
            isinstance(size, HirLiteral)
            and size.kind == "int"
            and isinstance(size.value, int)
            and not isinstance(size.value, bool)
        ):
            return size.value
        if isinstance(size, HirExpression):
            try:
                value = eval_const_expr(size)
            except ConstEvalError as exc:
                raise self._type_error_cls(
                    "Array size must be a compile-time integer"
                ) from exc
            if isinstance(value, bool) or not isinstance(value, int):
                raise self._type_error_cls("Array size must be a compile-time integer")
            return int(value)
        raise self._type_error_cls("Array size must be a compile-time integer")

    @override
    def _is_subclass(self, cls_name: str, base_name: str) -> bool:
        if cls_name == base_name:
            return True
        seen: set[str] = set()
        stack = [cls_name]
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            seen.add(current_name)
            current = self._classes.get(current_name)
            if current is None:
                continue
            for parent in direct_nominal_base_names(current):
                if parent == base_name:
                    return True
                stack.append(parent)
        return False
