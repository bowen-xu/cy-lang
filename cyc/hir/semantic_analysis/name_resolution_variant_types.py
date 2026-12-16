"""Infers static member types required for variant joins."""

from __future__ import annotations

import copy
from typing import cast, override

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirGenericClassType,
    HirNameRef,
    HirPrimitiveType,
    HirScope,
    HirSetLiteral,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.name_resolution_statement_host import (
    StatementNameResolutionMixinBase,
)
from cyc.hir.type_identity import is_str_hir_type

__all__: list[str] = ["VariantTypeNameResolutionMixin"]


class VariantTypeNameResolutionMixin(StatementNameResolutionMixinBase):
    """Encapsulates name-binding rules related to variant_union."""

    @override
    def _static_dict_literal_variant_member_type(
        self, expr: HirDictLiteral
    ) -> HirType | None:
        if not expr.entries:
            return None
        key_type = None
        value_type = None
        for key, value in expr.entries:
            current_key = self._variant_union_member_type(key)
            current_value = self._variant_union_member_type(value)
            if current_key is None or current_value is None:
                return None
            if key_type is None:
                key_type = current_key
                if not self._static_hashable_variant_member_type(key_type):
                    return None
            else:
                if not self._static_variant_member_types_match(key_type, current_key):
                    return None
            if value_type is None:
                value_type = current_value
            else:
                if not self._static_variant_member_types_match(
                    value_type, current_value
                ):
                    return None
        assert key_type is not None
        assert value_type is not None
        return HirGenericClassType(
            name="dict",
            type_args=[copy.deepcopy(key_type), copy.deepcopy(value_type)],
        )

    @override
    def _static_set_literal_variant_member_type(
        self, expr: HirSetLiteral
    ) -> HirType | None:
        if not expr.elements:
            return None
        elem_type = None
        for element in expr.elements:
            current = self._variant_union_member_type(element)
            if current is None:
                return None
            if elem_type is None:
                elem_type = current
                if not self._static_hashable_variant_member_type(elem_type):
                    return None
                continue
            if not self._static_variant_member_types_match(elem_type, current):
                return None
        assert elem_type is not None
        return HirGenericClassType(
            name="set", type_args=[copy.deepcopy(elem_type)]
        )

    @override
    def _static_variant_member_types_match(self, left: HirType, right: HirType) -> bool:
        return repr(left) == repr(right)

    @override
    def _static_trivial_variant_member_type(self, typ: HirType) -> bool:
        if is_str_hir_type(typ):
            return True
        if isinstance(typ, HirPrimitiveType):
            return True
        if isinstance(typ, HirTypeObjectType):
            return True
        if isinstance(typ, HirTupleType):
            return all(
                self._static_trivial_variant_member_type(element)
                for element in typ.elements
            )
        return False

    def _static_hashable_variant_member_type(self, typ: HirType) -> bool:
        if is_str_hir_type(typ):
            return True
        if not isinstance(typ, HirPrimitiveType):
            return False
        return typ.kind in {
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
        }

    @override
    def _static_call_return_variant_member_type(self, expr: HirCall) -> HirType | None:
        if not isinstance(expr.callee, HirNameRef):
            return None
        target = expr.callee.resolved_def or self._current_scope.lookup(
            expr.callee.name
        )
        if isinstance(target, HirVarDecl) and isinstance(
            target.function_alias_target,
            HirFunction,
        ):
            target = target.function_alias_target
        if not isinstance(target, HirFunction) or target.return_type is None:
            return None
        return_type = copy.deepcopy(target.return_type)
        self._resolve_type_exprs(return_type)
        member_type = self._static_type_annotation_variant_member_type(return_type)
        if member_type is not None:
            return member_type
        return None

    @override
    def _static_name_ref_variant_member_type(self, expr: HirNameRef) -> HirType | None:
        target = expr.resolved_def or self._current_scope.lookup(expr.name)
        if not isinstance(target, HirVarDecl):
            return None
        annotation = target.resolved_type or target.type_annotation
        if annotation is None:
            return None
        annotation = copy.deepcopy(annotation)
        self._resolve_type_exprs(annotation)
        member_type = self._static_type_annotation_variant_member_type(annotation)
        if member_type is None or not self._static_trivial_variant_member_type(
            member_type
        ):
            return None
        return member_type

    def _static_type_annotation_variant_member_type(
        self, typ: HirType
    ) -> HirType | None:
        if isinstance(typ, HirUnresolvedType):
            if is_str_hir_type(typ):
                return typ
            primitive = self._primitive_variant_union_member_type(typ.name)
            if primitive is not None:
                return primitive
            type_scope = (
                cast(HirScope, cast(object, typ.scope))
                if typ.scope is not None
                else self._current_scope
            )
            if isinstance(type_scope.lookup(typ.name), HirClass):
                return typ
            return None
        if isinstance(typ, HirGenericClassType) and typ.name in {"list", "dict", "set"}:
            return typ
        if isinstance(typ, HirTupleType) and self._static_trivial_variant_member_type(
            typ
        ):
            return typ
        if self._is_trivial_variant_union_member_type(typ):
            return typ
        return None

    def _primitive_variant_union_member_type(
        self, name: str
    ) -> HirPrimitiveType | None:
        if name == "NoneType":
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        primitive_kind = PrimitiveKind.__members__.get(name.upper())
        if isinstance(primitive_kind, PrimitiveKind):
            return HirPrimitiveType(kind=primitive_kind)
        return None

    def _is_trivial_variant_union_member_type(self, typ: HirType) -> bool:
        if is_str_hir_type(typ):
            return True
        if isinstance(typ, HirPrimitiveType):
            return True
        return isinstance(typ, HirTypeObjectType)

    @override
    def _constructor_class_for_name_ref_call(
        self, expr: HirExpression
    ) -> HirClass | None:
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef):
            return None
        target = self._current_scope.lookup(expr.callee.name)
        if isinstance(target, HirClass):
            return target
        if isinstance(target, HirVarDecl) and isinstance(
            target.class_alias_target,
            HirClass,
        ):
            return target.class_alias_target
        return None

    @override
    def _class_target_name_ref(self, expr: HirExpression) -> HirClass | None:
        if not isinstance(expr, HirNameRef):
            return None
        target = self._current_scope.lookup(expr.name)
        return target if isinstance(target, HirClass) else None
