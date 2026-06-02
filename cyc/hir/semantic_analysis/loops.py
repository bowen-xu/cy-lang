"""HIR semantic checks for for-loop forms."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirDictType,
    HirExpression,
    HirFor,
    HirListType,
    HirNameRef,
    HirPrimitiveType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)


class LoopInferenceMixin:
    """Infer loop target types and attach lowering metadata for supported iterables."""

    def _infer_for_stmt(self, stmt: HirFor) -> None:
        self._infer_expr(stmt.iterable)
        if self._is_enumerate_call(stmt.iterable):
            stmt.iterable.args[0] = self._coerce_cref_rvalue(stmt.iterable.args[0])
        else:
            stmt.iterable = self._coerce_cref_rvalue(stmt.iterable)
        iter_type = self._resolve_type(stmt.iterable.resolved_type)
        target_decls = self._loop_target_decls(stmt)

        if self._is_range_call(stmt.iterable):
            self._infer_range_for(stmt, target_decls)
        elif self._is_enumerate_call(stmt.iterable):
            self._infer_enumerate_for(stmt, target_decls)
        elif isinstance(iter_type, HirListType):
            self._infer_single_target_for(stmt, target_decls, iter_type.inner, "for over list expects one target; use enumerate(list) for index and item")
        elif isinstance(iter_type, HirDictType):
            self._infer_single_target_for(stmt, target_decls, iter_type.key, "for over dict expects one key target")
        elif self._is_dict_view_type(iter_type):
            self._infer_single_target_for(stmt, target_decls, self._iterable_value_type(iter_type), f"for over {iter_type.name} expects one target")
        elif isinstance(iter_type, HirSetType):
            self._infer_single_target_for(stmt, target_decls, iter_type.inner, "for over set expects one element target")
        elif isinstance(iter_type, HirArrayType):
            self._infer_single_target_for(stmt, target_decls, iter_type.inner, "for over array expects one target")
        elif isinstance(iter_type, HirTupleType):
            self._infer_single_target_for(stmt, target_decls, self._iterable_value_type(iter_type), "for over tuple expects one target")
        else:
            sequence_methods = self._sequence_protocol_methods(iter_type)
            if sequence_methods:
                self._infer_sequence_protocol_for(stmt, target_decls, sequence_methods)
            else:
                iterator_methods = self._iterator_protocol_methods(iter_type)
                if iterator_methods:
                    self._infer_iterator_protocol_for(stmt, target_decls, iterator_methods)
                else:
                    if len(stmt.targets) != 1:
                        raise self._type_error_cls("generic for currently expects one target")
                    raise self._type_error_cls(
                        "for currently supports list[T], array[T, N], tuple[...], dict[K, V], dict views, set[T], sequence protocol objects, and iterator protocol objects"
                    )

        for target in stmt.targets:
            self._assigned.add(target)
            self._mark_ref_reassigned(target)
        incoming_deleted_refs = set(self._deleted_refs)
        for s in stmt.body:
            self._infer_stmt(s)
        self._deleted_refs = incoming_deleted_refs

    def _loop_target_decls(self, stmt: HirFor) -> list:
        target_decls = getattr(stmt, '_target_decls', None)
        if target_decls:
            return target_decls
        target_decl = getattr(stmt, '_target_decl', None)
        return [target_decl] if target_decl is not None else []

    def _infer_range_for(self, stmt: HirFor, target_decls: list) -> None:
        if len(stmt.targets) != 1:
            raise self._type_error_cls("range for expects one target")
        if target_decls:
            target_decls[0].resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

    def _infer_enumerate_for(self, stmt: HirFor, target_decls: list) -> None:
        if len(stmt.targets) != 2:
            raise self._type_error_cls("enumerate(...) expects two loop targets")
        source_type = self._resolve_type(stmt.iterable.args[0].resolved_type)
        sequence_methods = self._sequence_protocol_methods(source_type)
        iterator_methods = self._iterator_protocol_methods(source_type) if not sequence_methods else None
        if not self._is_supported_for_iterable_type(source_type) and not sequence_methods and not iterator_methods:
            raise self._type_error_cls(
                "enumerate currently supports list[T], array[T, N], tuple[...], dict[K, V], dict.values(), dict.items(), set[T], sequence protocol objects, and iterator protocol objects"
            )
        if len(target_decls) < 2:
            return
        target_decls[0].resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        if sequence_methods:
            len_method, getitem = sequence_methods
            stmt._sequence_len_func = len_method
            stmt._sequence_getitem_func = getitem
            target_decls[1].resolved_type = self._resolve_type(getitem.return_type) if getitem.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        elif iterator_methods:
            iter_method, next_method = iterator_methods
            stmt._iterator_iter_func = iter_method
            stmt._iterator_next_func = next_method
            target_decls[1].resolved_type = self._resolve_type(next_method.return_type) if next_method.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        else:
            target_decls[1].resolved_type = self._iterable_value_type(source_type)

    def _infer_single_target_for(self, stmt: HirFor, target_decls: list, value_type: HirType, error_message: str) -> None:
        if len(stmt.targets) != 1:
            raise self._type_error_cls(error_message)
        if target_decls:
            target_decls[0].resolved_type = value_type

    def _infer_sequence_protocol_for(self, stmt: HirFor, target_decls: list, sequence_methods: tuple) -> None:
        if len(stmt.targets) != 1:
            raise self._type_error_cls("for over sequence protocol expects one target")
        len_method, getitem = sequence_methods
        stmt._sequence_len_func = len_method
        stmt._sequence_getitem_func = getitem
        if target_decls:
            target_decls[0].resolved_type = self._resolve_type(getitem.return_type) if getitem.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    def _infer_iterator_protocol_for(self, stmt: HirFor, target_decls: list, iterator_methods: tuple) -> None:
        if len(stmt.targets) != 1:
            raise self._type_error_cls("for over iterator protocol expects one target")
        iter_method, next_method = iterator_methods
        stmt._iterator_iter_func = iter_method
        stmt._iterator_next_func = next_method
        if target_decls:
            target_decls[0].resolved_type = self._resolve_type(next_method.return_type) if next_method.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    def _is_enumerate_call(self, expr: HirExpression) -> bool:
        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == 'enumerate'
            and len(expr.args) == 1
            and not expr.kwargs
        )

    def _is_range_call(self, expr: HirExpression) -> bool:
        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == 'range'
            and len(expr.args) >= 1
            and not expr.kwargs
        )

    def _dict_view_type(self, dict_type: HirDictType, view_name: str) -> HirUnresolvedType:
        view_type = HirUnresolvedType(name=f"dict.{view_name}")
        view_type.key = dict_type.key
        view_type.value = dict_type.value
        return view_type

    def _is_dict_view_type(self, typ: HirType) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name in {'dict.values', 'dict.items'}

    def _is_supported_for_iterable_type(self, typ: HirType) -> bool:
        return isinstance(typ, (HirListType, HirArrayType, HirTupleType, HirDictType, HirSetType)) or self._is_dict_view_type(typ)

    def _iterable_value_type(self, typ: HirType) -> HirType:
        typ = self._resolve_type(typ)
        if isinstance(typ, (HirListType, HirArrayType)):
            return typ.inner
        if isinstance(typ, HirTupleType):
            return self._tuple_iter_value_type(typ)
        if isinstance(typ, HirDictType):
            return typ.key
        if self._is_dict_view_type(typ):
            if typ.name == 'dict.values':
                return typ.value
            return HirTupleType(elements=[typ.key, typ.value])
        if isinstance(typ, HirSetType):
            return typ.inner
        raise self._type_error_cls(f"Unsupported iterable type {typ}")

    def _homogeneous_tuple_value_type(self, typ: HirTupleType) -> HirType:
        if not typ.elements:
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        element_type = typ.elements[0]
        for other_type in typ.elements[1:]:
            self._check_assignable(element_type, other_type)
        return element_type

    def _tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        if not typ.elements:
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        try:
            return self._homogeneous_tuple_value_type(typ)
        except self._type_error_cls:
            return self._make_tuple_variant_type(typ)

    def _make_tuple_variant_type(self, typ: HirTupleType) -> HirType:
        from cyc.hir.nodes import HirVariantType

        return HirVariantType(members=list(typ.elements))
