"""Generic call inference and monomorphization helpers."""

from __future__ import annotations

import copy

from cyc.hir.nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFunction,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)


class GenericCallInferenceMixin:
    """Infer generic call type arguments and build concrete function copies."""

    def _infer_generic_args(self, func: HirFunction, args: list) -> dict[str, HirType] | None:
        """Infer concrete types for generic params from call arguments."""
        if len(func.generic_params) == 0:
            return None
        type_args = {}
        for i, gp in enumerate(func.generic_params):
            if i < len(args):
                arg = args[i]
                if isinstance(arg, HirLiteral):
                    k = arg.kind
                    if k == 'int':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.INT64)
                    elif k == 'float':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
                    elif k == 'bool':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.BOOL)
                    elif k == 'str':
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.STR)
                elif isinstance(arg, HirNameRef) and arg.resolved_def:
                    if isinstance(arg.resolved_def, HirVarDecl) and arg.resolved_def.resolved_type:
                        type_args[gp.name] = arg.resolved_def.resolved_type
        return type_args if len(type_args) == len(func.generic_params) else None

    def _monomorphize(self, func: HirFunction, type_args: dict[str, HirType]) -> HirFunction | None:
        """Create a monomorphized copy of a generic function."""
        key = func.name + "_" + "_".join(str(v).replace(' ', '') for v in type_args.values())
        instance = copy.deepcopy(func)
        instance.name = key
        instance.generic_params = []
        instance.is_template = False
        instance.return_type = self._substitute_type_args(instance.return_type, type_args) if instance.return_type else None
        for param in instance.params:
            if param.type_annotation is not None:
                param.type_annotation = self._substitute_type_args(param.type_annotation, type_args)
        instance._monomorphized = True
        return instance

    def _substitute_type_args(self, typ: HirType, type_args: dict[str, HirType]) -> HirType:
        typ = copy.deepcopy(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in type_args:
            return copy.deepcopy(type_args[typ.name])
        if isinstance(typ, (HirRefType, HirCrefType, HirUrefType, HirVrefType, HirConstType, HirListType, HirSetType)):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._substitute_type_args(typ.key, type_args)
            typ.value = self._substitute_type_args(typ.value, type_args)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [self._substitute_type_args(element, type_args) for element in typ.elements]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [self._substitute_type_args(member, type_args) for member in typ.members]
            return typ
        return typ
