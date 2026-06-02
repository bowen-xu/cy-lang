"""Structural protocol helpers used by HIR type inference."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirCall,
    HirFunction,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirCrefType,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVrefType,
    PrimitiveKind,
)


class ProtocolInferenceMixin:
    """Resolve currently supported structural sequence/iterator protocols."""

    def _sequence_protocol_methods(self, typ: HirType) -> tuple[HirFunction, HirFunction] | None:
        owner_type = self._protocol_owner_type(typ)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        len_method = self._resolve_method_by_call(cls, "__len__", HirCall(callee=HirNameRef(name="__len__"), args=[]))
        getitem_call = HirCall(
            callee=HirNameRef(name="__getitem__"),
            args=[HirLiteral(value=0, kind="int")],
        )
        getitem_call.args[0].resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        getitem = self._resolve_method_by_call(cls, "__getitem__", getitem_call)
        if len_method is None or getitem is None:
            return None
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), self._resolve_type(len_method.return_type))
        return len_method, getitem

    def _resolve_sequence_getitem(self, obj_type: HirType, expr: HirSubscript) -> HirFunction | None:
        owner_type = self._protocol_owner_type(obj_type)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), expr.index.resolved_type)
        call = HirCall(callee=HirNameRef(name="__getitem__"), args=[expr.index])
        return self._resolve_method_by_call(cls, "__getitem__", call)

    def _iterator_protocol_methods(self, typ: HirType) -> tuple[HirFunction, HirFunction] | None:
        owner_type = self._protocol_owner_type(typ)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        iter_method = self._resolve_method_by_call(cls, "__iter__", HirCall(callee=HirNameRef(name="__iter__"), args=[]))
        next_method = self._resolve_method_by_call(cls, "__next__", HirCall(callee=HirNameRef(name="__next__"), args=[]))
        if iter_method is None or next_method is None:
            return None
        iter_return = self._resolve_type(iter_method.return_type) if iter_method.return_type else None
        if iter_return is None:
            raise self._type_error_cls(f"{cls.name}.__iter__ must return an iterator value")
        return iter_method, next_method

    def _protocol_owner_type(self, typ: HirType) -> HirType | None:
        typ = self._resolve_type(typ)
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            typ = self._resolve_type(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._classes:
            return typ
        return None
