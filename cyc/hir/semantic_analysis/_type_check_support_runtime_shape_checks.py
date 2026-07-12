"""Type-check support 的 runtime_shape_checks 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.type_checks import (
    ConstEvalError,
    HirCrefType,
    HirExpression,
    HirFuncType,
    HirLiteral,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
    direct_nominal_base_names,
    eval_const_expr,
    lookup_method_overloads,
)


class _TypeCheckSupportRuntimeShapeChecks:
    """封装类型检查的 runtime_shape_checks 能力。"""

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
        if isinstance(t, HirVariantType):
            for member in t.members:
                self._check_hashable_runtime_type(member, f"{role} variant member")
            return
        if isinstance(t, HirFuncType):
            raise self._type_error_cls(
                f"{role} callable type {t} is not hashable; runtime callable uses std::function-style copied closure values"
            )
        if isinstance(t, HirUnresolvedType) and t.name in self._classes:
            self._check_hashable_class_type(t, role)
            return
        raise self._type_error_cls(f"{role} type {t} is not supported by the current raw-buffer hash runtime")

    def _check_hashable_class_type(self, typ: HirUnresolvedType, role: str) -> None:
        cls = self._classes.get(typ.name)
        if cls is None:
            raise self._type_error_cls(f"{role} type {typ} is not a known class")

        hash_overloads = lookup_method_overloads(cls, "__hash__", self._classes)
        if hash_overloads is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __hash__(self) -> int64")
        hash_func = hash_overloads.resolve(
            [],
            {},
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
        )
        if hash_func is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __hash__(self) -> int64")
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), hash_func.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE))

        eq_overloads = lookup_method_overloads(cls, "__eq__", self._classes)
        if eq_overloads is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __eq__(self, other: cref[{typ.name}]) -> bool")
        eq_func = eq_overloads.resolve(
            [HirCrefType(inner=typ)],
            {},
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
        )
        if eq_func is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __eq__(self, other: cref[{typ.name}]) -> bool")
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.BOOL), eq_func.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE))

    def _resolve_array_size(self, size):
        if size == '...' or size is None:
            return size
        if isinstance(size, int):
            return size
        if isinstance(size, HirLiteral) and size.kind == 'int':
            return int(size.value)
        if isinstance(size, HirExpression):
            try:
                value = eval_const_expr(size)
            except ConstEvalError as exc:
                raise self._type_error_cls("Array size must be a compile-time integer") from exc
            if isinstance(value, bool) or not isinstance(value, int):
                raise self._type_error_cls("Array size must be a compile-time integer")
            return int(value)
        raise self._type_error_cls("Array size must be a compile-time integer")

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
