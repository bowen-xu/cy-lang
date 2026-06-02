"""Type/class helper methods shared by MIR lowering."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirBinOp,
    HirCrefType,
    HirDictType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_normalization import normalize_variant_type


class MirTypeHelperMixin:
    """Pure-ish type helpers for ``MirLowerer``.

    The host lowerer owns ``_classes``, ``_class_fields``, ``_class_methods``,
    and ``_grounding``.
    """

    def _type_matches(self, actual: HirType | None, expected: HirType | None) -> bool:
        """Static type compatibility used by the current isinstance implementation."""
        if actual is None or expected is None:
            return False
        actual = self._canonical_type(actual)
        expected = self._canonical_type(expected)
        if isinstance(actual, (HirRefType, HirCrefType, HirVrefType)):
            actual = self._canonical_type(actual.inner)
        if isinstance(expected, (HirRefType, HirCrefType, HirVrefType)):
            expected = self._canonical_type(expected.inner)
        if isinstance(actual, HirPrimitiveType) and isinstance(expected, HirPrimitiveType):
            return actual.kind == expected.kind
        if isinstance(actual, HirUnresolvedType) and isinstance(expected, HirUnresolvedType):
            if actual.name == expected.name:
                return True
            return self._is_subclass_name(actual.name, expected.name)
        return repr(actual) == repr(expected)

    def _canonical_type(self, typ: HirType | None) -> HirType | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnresolvedType) and typ.name in ('None', 'NoneType'):
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        if isinstance(typ, HirArrayType):
            typ.inner = self._canonical_type(typ.inner)
            return typ
        if isinstance(typ, HirListType):
            typ.inner = self._canonical_type(typ.inner)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._canonical_type(typ.key)
            typ.value = self._canonical_type(typ.value)
            return typ
        if isinstance(typ, HirSetType):
            typ.inner = self._canonical_type(typ.inner)
            return typ
        if isinstance(typ, HirVrefType):
            typ.inner = self._canonical_type(typ.inner)
            return typ
        if isinstance(typ, HirVariantType):
            typ.members = [self._canonical_type(member) for member in typ.members]
            return normalize_variant_type(typ, self._canonical_type)
        if isinstance(typ, HirUnionType):
            return normalize_variant_type(
                HirVariantType(members=[self._canonical_type(member) for member in typ.members]),
                self._canonical_type,
            )
        return typ

    def _is_subclass_name(self, cls_name: str, base_name: str) -> bool:
        if cls_name == base_name:
            return True
        seen = {cls_name}
        current = self._classes.get(cls_name)
        while isinstance(getattr(current, "base_type", None), HirUnresolvedType):
            parent_name = current.base_type.name
            if parent_name == base_name:
                return True
            if parent_name in seen:
                return False
            seen.add(parent_name)
            current = self._classes.get(parent_name)
            if current is None:
                return False
        return False

    def _class_has_member(self, cls_name: str, member_name: str) -> bool:
        seen: set[str] = set()
        current_name = cls_name
        while current_name and current_name not in seen:
            seen.add(current_name)
            fields = self._class_fields.get(current_name, {})
            if member_name in fields:
                return True
            methods = self._class_methods.get(current_name, set())
            if member_name in methods or f"{current_name}__{member_name}" in methods:
                return True
            current = self._classes.get(current_name)
            base_type = getattr(current, "base_type", None)
            if not isinstance(base_type, HirUnresolvedType):
                break
            current_name = base_type.name
        return False

    def _type_has_member(self, typ: HirType | None, member_name: str) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            return self._type_has_member(typ.inner, member_name)
        if isinstance(typ, HirPrimitiveType):
            return member_name == "__str__"
        if isinstance(typ, HirUnresolvedType):
            return self._class_has_member(typ.name, member_name)
        return False

    def _type_id(self, typ: HirType | None) -> int:
        """Stable compile-time type id for the current static type model."""
        if typ is None:
            name = 'unknown'
        elif isinstance(typ, HirPrimitiveType):
            name = typ.kind.name.lower()
        elif isinstance(typ, HirUnresolvedType):
            name = typ.name
        else:
            name = repr(typ)
        result = 1469598103934665603
        for ch in name:
            result ^= ord(ch)
            result *= 1099511628211
            result &= 0x7fffffffffffffff
        return result

    def _runtime_type_id(self, typ: HirType | None) -> int:
        """Type id exposed by ``type(expr)`` for runtime wrapper types."""
        typ = self._canonical_type(typ)
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            return self._type_id(self._canonical_type(typ.inner))
        return self._type_id(typ)

    def _variant_member_index(self, variant_type: HirVariantType, target_type: HirType) -> int | None:
        indexes = self._variant_member_indexes(variant_type, target_type)
        return indexes[0] if indexes else None

    def _variant_member_indexes(self, variant_type: HirVariantType, target_type: HirType) -> list[int]:
        target_type = self._canonical_type(target_type)
        indexes: list[int] = []
        for index, member in enumerate(variant_type.members):
            if self._type_matches(member, target_type):
                indexes.append(index)
        return indexes

    def _types_match(self, left: HirType | None, right: HirType | None) -> bool:
        return repr(self._canonical_type(left)) == repr(self._canonical_type(right))

    def _primitive_method_target(self, obj_type, method_name: str):
        if not isinstance(obj_type, HirPrimitiveType):
            return False
        return self._grounding.primitive_method(obj_type.kind.name.lower(), method_name)

    def _primitive_binop_target(self, expr: HirBinOp):
        method_name = self._get_operator_method(expr.op)
        if method_name not in {'__add__', '__sub__', '__mul__', '__truncdiv__', '__div__'}:
            return None
        left_type = self._primitive_type_name(expr.left.resolved_type)
        right_type = self._primitive_type_name(expr.right.resolved_type)
        if left_type is None or right_type is None:
            return None
        target = self._grounding.primitive_method_function(left_type, method_name, (right_type,))
        if target is False or target is None:
            return None
        return target

    def _primitive_type_name(self, typ) -> str | None:
        if isinstance(typ, HirPrimitiveType):
            return typ.kind.name.lower()
        return None
