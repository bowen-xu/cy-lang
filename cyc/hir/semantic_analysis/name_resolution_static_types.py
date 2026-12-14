"""Static expression and type-annotation normalization for control-flow name resolution."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirCrefType,
    HirExpression,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    PrimitiveKind,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.name_resolution_flow_contract import (
        FlowNameResolutionContext,
    )

    class _FlowNameResolutionMixinBase(FlowNameResolutionContext, ABC):
        pass
else:

    class _FlowNameResolutionMixinBase:
        pass


__all__: list[str] = ["StaticTypeNameResolutionMixin"]


class StaticTypeNameResolutionMixin(_FlowNameResolutionMixinBase, ABC):
    """Provides static type checks during name resolution without relying on the type inferencer."""

    @override
    def _static_expr_type(
        self: FlowNameResolutionContext,
        expr: HirExpression,
    ) -> HirType | None:
        if isinstance(expr, HirLiteral):
            return self._literal_type(expr)
        if isinstance(expr, HirNameRef):
            target = expr.resolved_def or self._current_scope.lookup(expr.name)
            if isinstance(target, HirVarDecl):
                annotation = (
                    target.static_name_resolution_type
                    or target.resolved_type
                    or target.type_annotation
                )
                if annotation is not None:
                    return self._static_type_annotation(annotation)
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            target = expr.callee.resolved_def or self._current_scope.lookup(
                expr.callee.name
            )
            if isinstance(target, HirClass):
                return HirUnresolvedType(name=target.name)
            if isinstance(target, HirVarDecl) and isinstance(
                target.class_alias_target,
                HirClass,
            ):
                return HirUnresolvedType(name=target.class_alias_target.name)
        return None

    @override
    def _literal_type(
        self: FlowNameResolutionContext,
        expr: HirLiteral,
    ) -> HirPrimitiveType:
        if expr.kind == "int":
            return HirPrimitiveType(kind=PrimitiveKind.INT64)
        if expr.kind == "float":
            return HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
        if expr.kind == "str":
            return HirPrimitiveType(kind=PrimitiveKind.STR)
        if expr.kind == "bool":
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)
        return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    @override
    def _static_type_annotation(
        self: FlowNameResolutionContext,
        typ: HirType,
    ) -> HirType | None:
        if isinstance(typ, HirUnresolvedType):
            primitive = self._primitive_type_for_name(typ.name)
            if primitive is not None:
                return primitive
            return typ
        if isinstance(typ, HirPtrType):
            inner = self._static_type_annotation(typ.inner)
            if inner is None:
                return None
            return HirPtrType(inner=inner)
        if isinstance(typ, HirRefType):
            inner = self._static_type_annotation(typ.inner)
            if inner is None:
                return None
            return HirRefType(inner=inner)
        if isinstance(typ, HirCrefType):
            inner = self._static_type_annotation(typ.inner)
            if inner is None:
                return None
            return HirCrefType(inner=inner)
        if isinstance(typ, HirVariantType):
            members: list[HirType] = []
            for member in typ.members:
                resolved_member = self._static_type_annotation(member)
                if resolved_member is None:
                    return None
                members.append(resolved_member)
            return HirVariantType(members=members)
        if isinstance(typ, HirUnionType):
            members = []
            for member in typ.members:
                resolved_member = self._static_type_annotation(member)
                if resolved_member is None:
                    return None
                members.append(resolved_member)
            return HirUnionType(members=members)
        if isinstance(typ, HirPrimitiveType):
            return typ
        return None

    @override
    def _primitive_type_for_name(
        self: FlowNameResolutionContext,
        name: str,
    ) -> HirPrimitiveType | None:
        primitives = {
            "int8": PrimitiveKind.INT8,
            "int16": PrimitiveKind.INT16,
            "int32": PrimitiveKind.INT32,
            "int64": PrimitiveKind.INT64,
            "uint8": PrimitiveKind.UINT8,
            "uint16": PrimitiveKind.UINT16,
            "uint32": PrimitiveKind.UINT32,
            "uint64": PrimitiveKind.UINT64,
            "float32": PrimitiveKind.FLOAT32,
            "float64": PrimitiveKind.FLOAT64,
            "bool": PrimitiveKind.BOOL,
            "str": PrimitiveKind.STR,
            "None": PrimitiveKind.NONETYPE,
            "NoneType": PrimitiveKind.NONETYPE,
        }
        kind = primitives.get(name)
        if kind is None:
            return None
        return HirPrimitiveType(kind=kind)
