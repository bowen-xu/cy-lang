"""Sequence and iterator protocol method resolution."""

from __future__ import annotations

from collections.abc import Mapping
from typing import override

from cyc.hir.call_resolution import lookup_method_overloads, resolve_call_overload
from cyc.hir.decorators import (
    decorators_mark_const_method,
    decorators_mark_staticmethod,
)
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirSlice,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.protocol_host import ProtocolInferenceMixinBase
from cyc.hir.type_identity import (
    is_std_prelude_class,
    semantic_types_equal,
    std_class_template_name,
)

__all__: list[str] = ["ProtocolSequenceIteratorMixin"]


def _is_slice_hir_type(
    typ: HirType | None,
    classes: Mapping[str, HirClass],
) -> bool:
    """Return whether ``typ`` denotes a stdlib ``slice`` value."""

    if isinstance(typ, HirCrefType):
        return _is_slice_hir_type(typ.inner, classes)
    if isinstance(typ, HirUnresolvedType):
        cls = classes.get(typ.name)
        return (
            cls is not None
            and is_std_prelude_class(cls)
            and std_class_template_name(cls) == "slice"
        )
    return False


class ProtocolSequenceIteratorMixin(ProtocolInferenceMixinBase):
    """Resolve sequence and iterator convention methods."""

    @override
    def _sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        owner_type = self._protocol_owner_type(typ)
        cls = (
            self._classes.get(owner_type.name)
            if isinstance(owner_type, HirUnresolvedType)
            else None
        )
        if cls is None:
            return None
        len_method = self._resolve_method_by_call(
            cls, "__len__", HirCall(callee=HirNameRef(name="__len__"), args=[])
        )
        getitem_call = HirCall(
            callee=HirNameRef(name="__getitem__"),
            args=[HirLiteral(value=0, kind="int")],
        )
        getitem_call.args[0].resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        getitem = self._resolve_method_by_call(cls, "__getitem__", getitem_call)
        if len_method is None or getitem is None:
            return None
        if len_method.return_type is None:
            raise self._type_error_cls(f"{cls.name}.__len__ must declare a return type")
        self._check_assignable(
            HirPrimitiveType(kind=PrimitiveKind.INT64),
            self._resolve_type(len_method.return_type),
        )
        return len_method, getitem

    @override
    def _sequence_item_type(self, return_type: HirType | None) -> HirType:
        item_type = (
            self._resolve_type(return_type)
            if return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        if isinstance(item_type, (HirRefType, HirCrefType)):
            return self._resolve_type(item_type.inner)
        return item_type

    @override
    def _resolve_sequence_getitem(
        self, obj_type: HirType, expr: HirSubscript
    ) -> HirFunction | None:
        const_receiver = (
            isinstance(self._resolve_type(obj_type), HirCrefType)
            or expr.obj.is_readonly
        )
        owner_type = self._protocol_owner_type(obj_type)
        cls = (
            self._classes.get(owner_type.name)
            if isinstance(owner_type, HirUnresolvedType)
            else None
        )
        if cls is None:
            return None
        call = HirCall(callee=HirNameRef(name="__getitem__"), args=[expr.index])
        overloads = lookup_method_overloads(
            cls,
            "__getitem__",
            self._classes,
            predicate=(
                lambda func: (
                    decorators_mark_const_method(func.decorator_calls)
                    or decorators_mark_staticmethod(func.decorator_calls)
                )
            )
            if const_receiver
            else None,
        )
        if overloads is not None:
            return resolve_call_overload(
                overloads,
                f"{cls.name}.__getitem__",
                call,
                resolve_type=self._resolve_type,
                check_assignable=self._check_assignable,
                skip_self=True,
                prefer_mutable_method=not const_receiver,
                error_type=self._type_error_cls,
            )
        if const_receiver and lookup_method_overloads(
            cls, "__getitem__", self._classes
        ):
            raise self._type_error_cls("Cannot call non-const __getitem__ through cref")
        method = cls.method_definitions.get("__getitem__")
        if (
            method is not None
            and const_receiver
            and not (
                decorators_mark_const_method(method.decorator_calls)
                or decorators_mark_staticmethod(method.decorator_calls)
            )
        ):
            raise self._type_error_cls("Cannot call non-const __getitem__ through cref")
        return method

    @override
    def _resolve_sequence_setitem(
        self,
        obj_type: HirType,
        expr: HirSubscript,
        value: HirExpression,
    ) -> HirFunction | None:
        const_receiver = (
            isinstance(self._resolve_type(obj_type), HirCrefType)
            or expr.obj.is_readonly
        )
        owner_type = self._protocol_owner_type(obj_type)
        cls = (
            self._classes.get(owner_type.name)
            if isinstance(owner_type, HirUnresolvedType)
            else None
        )
        if cls is None:
            return None
        if const_receiver:
            if (
                lookup_method_overloads(cls, "__setitem__", self._classes) is not None
                or "__setitem__" in cls.method_definitions
            ):
                raise self._type_error_cls("Cannot assign through cref")
            return None
        overloads = lookup_method_overloads(cls, "__setitem__", self._classes)
        resolved_index_type = (
            self._resolve_type(expr.index.resolved_type)
            if expr.index.resolved_type is not None
            else None
        )
        index_is_slice = isinstance(expr.index, HirSlice) or _is_slice_hir_type(
            resolved_index_type, self._classes
        )
        if not index_is_slice and overloads is not None and overloads.funcs:
            all_slice_only = all(
                len(candidate.params) >= 2
                and candidate.params[1].type_annotation is not None
                and _is_slice_hir_type(
                    self._resolve_type(candidate.params[1].type_annotation),
                    self._classes,
                )
                for candidate in overloads.funcs
            )
            if all_slice_only:
                return None
        call = HirCall(callee=HirNameRef(name="__setitem__"), args=[expr.index, value])
        return self._resolve_method_by_call(cls, "__setitem__", call)

    @override
    def _iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        owner_type = self._protocol_owner_type(typ)
        cls = (
            self._classes.get(owner_type.name)
            if isinstance(owner_type, HirUnresolvedType)
            else None
        )
        if cls is None:
            return None
        iter_method = self._resolve_method_by_call(
            cls, "__iter__", HirCall(callee=HirNameRef(name="__iter__"), args=[])
        )
        if iter_method is None:
            return None
        iter_return = (
            self._resolve_type(iter_method.return_type)
            if iter_method.return_type
            else None
        )
        if iter_return is None:
            raise self._type_error_cls(
                f"{cls.name}.__iter__ must return an iterator value"
            )
        iter_owner = self._protocol_owner_type(iter_return)
        iter_cls = (
            self._classes.get(iter_owner.name)
            if isinstance(iter_owner, HirUnresolvedType)
            else None
        )
        if iter_cls is None:
            return None
        next_method = self._resolve_method_by_call(
            iter_cls, "__next__", HirCall(callee=HirNameRef(name="__next__"), args=[])
        )
        if next_method is None:
            return None
        return iter_method, next_method

    @override
    def _iterator_protocol_for_dispatch(
        self,
        typ: HirType,
        iter_method: HirFunction,
        next_method: HirFunction,
    ) -> tuple[HirFunction, HirFunction | None]:
        elem_type = (
            self._resolve_type(next_method.return_type)
            if next_method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        owner_type = self._protocol_owner_type(typ)
        owner_cls = (
            self._classes.get(owner_type.name)
            if isinstance(owner_type, HirUnresolvedType)
            else None
        )
        if owner_cls is not None:
            for_iter_method = self._resolve_method_by_call(
                owner_cls,
                "__for_iter__",
                HirCall(callee=HirNameRef(name="__for_iter__"), args=[]),
            )
            if for_iter_method is not None:
                cursor_next_opt = self._resolve_next_opt_on_return(
                    for_iter_method, elem_type
                )
                if cursor_next_opt is not None:
                    return for_iter_method, cursor_next_opt
        return iter_method, self._resolve_next_opt_on_return(iter_method, elem_type)

    def _resolve_next_opt_on_return(
        self,
        iter_method: HirFunction,
        elem_type: HirType,
    ) -> HirFunction | None:
        iter_return = (
            self._resolve_type(iter_method.return_type)
            if iter_method.return_type
            else None
        )
        if iter_return is None:
            return None
        iter_owner = self._protocol_owner_type(iter_return)
        iter_cls = (
            self._classes.get(iter_owner.name)
            if isinstance(iter_owner, HirUnresolvedType)
            else None
        )
        if iter_cls is None:
            return None
        probe_arg = HirLiteral(value=None, kind="none")
        probe_arg.resolved_type = HirPtrType(inner=elem_type)
        probe_call = HirCall(
            callee=HirNameRef(name="__next_opt__"),
            args=[probe_arg],
        )
        candidate = self._resolve_method_by_call(
            iter_cls, "__next_opt__", probe_call
        )
        if candidate is None or len(candidate.params) != 2:
            return None
        param_annotation = candidate.params[1].type_annotation
        if param_annotation is None:
            return None
        param_type = self._resolve_type(param_annotation)
        if not isinstance(param_type, HirPtrType):
            return None
        if not semantic_types_equal(self._resolve_type(param_type.inner), elem_type):
            return None
        ret_type = (
            self._resolve_type(candidate.return_type)
            if candidate.return_type is not None
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        if not (
            isinstance(ret_type, HirPrimitiveType)
            and ret_type.kind == PrimitiveKind.BOOL
        ):
            return None
        return candidate

    @override
    def _protocol_owner_type(self, typ: HirType) -> HirType | None:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirPtrType):
            return None
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            typ = self._resolve_type(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._classes:
            return typ
        return None
