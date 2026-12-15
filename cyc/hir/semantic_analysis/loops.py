"""HIR semantic checks for for-loop forms."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, override

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirCrefType,
    HirDictType,
    HirDictViewTypeMetadata,
    HirExpression,
    HirFor,
    HirFunction,
    HirIteratorTypeMetadata,
    HirListType,
    HirNameRef,
    HirPrimitiveType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.loop_host import LoopInferenceHost

    _LoopInferenceHostBase = LoopInferenceHost
else:

    class _LoopInferenceHostBase:
        pass

__all__: list[str] = ["LoopInferenceMixin"]


class LoopInferenceMixin(_LoopInferenceHostBase):
    """Infer loop target types and attach lowering metadata for supported iterables."""

    def _infer_for_stmt(self, stmt: HirFor) -> None:
        state = self._state
        self._infer_expr(stmt.iterable)
        target_decls = self._loop_target_decls(stmt)
        self._infer_for_iterable_targets(stmt, target_decls)
        self._check_for_target_redefinitions(target_decls)

        for target in stmt.targets:
            self._assigned.add(target)
            self._mark_ref_reassigned(target)
        incoming_deleted_refs = set(self._deleted_refs)
        prev_destructor_local_receivers = set(
            state.destructor_local_constructor_receivers
        )
        prev_destructor_self_ref_receivers = set(state.destructor_self_ref_receivers)
        target_names = set(stmt.targets)
        state.destructor_local_constructor_receivers = (
            prev_destructor_local_receivers - target_names
        )
        state.destructor_self_ref_receivers = (
            prev_destructor_self_ref_receivers - target_names
        )
        try:
            for s in stmt.body:
                self._infer_stmt(s)
        finally:
            state.deleted_refs = incoming_deleted_refs
            state.destructor_local_constructor_receivers = (
                prev_destructor_local_receivers
            )
            state.destructor_self_ref_receivers = prev_destructor_self_ref_receivers

    def _infer_for_iterable_targets(
        self,
        stmt: HirFor,
        target_decls: list[HirVarDecl],
    ) -> None:
        """Normalize the iterable and infer loop target types by iterable family."""

        if self._is_enumerate_call(stmt.iterable):
            if not isinstance(stmt.iterable, HirCall):
                raise self._type_error_cls("enumerate call shape was not preserved")
            original_iterable_arg = stmt.iterable.args[0]
            stmt.iterable.args[0] = self._coerce_cref_rvalue(stmt.iterable.args[0])
            if stmt.iterable.args[0] is not original_iterable_arg:
                stmt.loop_dispatch.cref_receiver = original_iterable_arg
            elif stmt.iterable.cref_protocol_receiver is not None:
                stmt.loop_dispatch.cref_receiver = stmt.iterable.cref_protocol_receiver
        else:
            original_iterable = stmt.iterable
            stmt.iterable = self._coerce_cref_rvalue(stmt.iterable)
            if stmt.iterable is not original_iterable:
                stmt.loop_dispatch.cref_receiver = original_iterable
        if stmt.iterable.resolved_type is None:
            raise self._type_error_cls("for iterable has no resolved type")
        iter_type = cast(
            HirType | None, self._resolve_type(stmt.iterable.resolved_type)
        )
        if iter_type is None:
            raise self._type_error_cls("for iterable resolved type is unavailable")
        self._infer_for_iterable_family(stmt, target_decls, iter_type)

    def _infer_for_iterable_family(
        self,
        stmt: HirFor,
        target_decls: list[HirVarDecl],
        iter_type: HirType,
    ) -> None:
        """Infer loop targets for a normalized iterable family."""

        if self._is_range_call(stmt.iterable):
            self._infer_range_for(stmt, target_decls)
        elif self._is_enumerate_call(stmt.iterable):
            self._infer_enumerate_for(stmt, target_decls)
        elif self._infer_builtin_iterable_family(stmt, target_decls, iter_type):
            return
        else:
            iterator_methods = self._iterator_protocol_methods(iter_type)
            if iterator_methods:
                self._infer_iterator_protocol_for(
                    stmt, target_decls, iterator_methods
                )
            else:
                sequence_methods = self._sequence_protocol_methods(iter_type)
                if sequence_methods:
                    self._infer_sequence_protocol_for(
                        stmt, target_decls, sequence_methods
                    )
                else:
                    if len(stmt.targets) != 1:
                        raise self._type_error_cls(
                            "generic for currently expects one target"
                        )
                    raise self._type_error_cls(
                        "for currently supports list[T], array[T, N], tuple[...], "
                        + "dict[K, V], dict views, set[T], sequence protocol objects, "
                        + "and iterator protocol objects"
                    )

    def _infer_builtin_iterable_family(
        self,
        stmt: HirFor,
        target_decls: list[HirVarDecl],
        iter_type: HirType,
    ) -> bool:
        """Infer targets for builtin containers and their iterator views."""

        if isinstance(iter_type, HirListType):
            self._infer_value_targets_for(
                stmt,
                target_decls,
                iter_type.inner,
                "for over list expects one target or tuple-arity targets",
            )
        elif self._is_list_iterator_type(iter_type):
            self._infer_value_targets_for(
                stmt,
                target_decls,
                self._list_iterator_value_type(iter_type),
                "for over list iterator expects one target or tuple-arity targets",
            )
        elif isinstance(iter_type, HirDictType):
            self._infer_value_targets_for(
                stmt,
                target_decls,
                iter_type.key,
                "for over dict expects one key target or tuple-arity key targets",
            )
        elif self._is_dict_iterator_type(iter_type):
            self._infer_value_targets_for(
                stmt,
                target_decls,
                self._dict_iterator_value_type(iter_type),
                "for over dict iterator expects one target or tuple-arity key targets",
            )
        elif self._is_dict_view_type(iter_type):
            self._infer_dict_view_for(stmt, target_decls, iter_type)
        elif self._is_dict_view_iterator_type(iter_type):
            self._infer_dict_view_iterator_for(stmt, target_decls, iter_type)
        elif isinstance(iter_type, HirSetType):
            self._infer_value_targets_for(
                stmt,
                target_decls,
                iter_type.inner,
                "for over set expects one element target or tuple-arity element targets",
            )
        elif self._is_set_iterator_type(iter_type):
            self._infer_value_targets_for(
                stmt,
                target_decls,
                self._set_iterator_value_type(iter_type),
                "for over set iterator expects one target or tuple-arity element targets",
            )
        elif isinstance(iter_type, HirArrayType):
            self._infer_value_targets_for(
                stmt,
                target_decls,
                iter_type.inner,
                "for over array expects one target or tuple-arity targets",
            )
        elif self._is_array_iterator_type(iter_type):
            self._infer_value_targets_for(
                stmt,
                target_decls,
                self._array_iterator_value_type(iter_type),
                "for over array iterator expects one target or tuple-arity targets",
            )
        elif isinstance(iter_type, HirTupleType):
            self._infer_single_target_for(
                stmt,
                target_decls,
                self._iterable_value_type(iter_type),
                "for over tuple expects one target",
            )
        elif self._is_tuple_iterator_type(iter_type):
            self._infer_single_target_for(
                stmt,
                target_decls,
                self._tuple_iterator_value_type(iter_type),
                "for over tuple iterator expects one target",
            )
        else:
            return False
        return True

    def _loop_target_decls(self, stmt: HirFor) -> list[HirVarDecl]:
        if stmt.target_declarations:
            return stmt.target_declarations
        target = stmt.primary_target_declaration
        return [target] if target is not None else []

    def _check_for_target_redefinitions(self, target_decls: list[HirVarDecl]) -> None:
        """Validate immutability and type compatibility when a for target overwrites an existing variable in function scope."""

        for target_decl in target_decls:
            if not target_decl.is_redefinition:
                continue
            redefined = target_decl.redefined_target
            if not isinstance(redefined, HirVarDecl):
                continue
            if redefined.is_const:
                raise self._type_error_cls(
                    f"Cannot reassign const variable {target_decl.name}"
                )
            if redefined.resolved_type is not None:
                if isinstance(
                    self._resolve_type(redefined.resolved_type), HirCrefType
                ):
                    raise self._type_error_cls(
                        f"Cannot reassign cref variable {target_decl.name}"
                    )
                if target_decl.resolved_type is not None:
                    self._check_assignable(
                        redefined.resolved_type, target_decl.resolved_type
                    )
                    target_decl.resolved_type = redefined.resolved_type
            elif target_decl.resolved_type is not None:
                redefined.resolved_type = target_decl.resolved_type

    def _infer_range_for(
        self,
        stmt: HirFor,
        target_decls: list[HirVarDecl],
    ) -> None:
        if len(stmt.targets) != 1:
            raise self._type_error_cls("range for expects one target")
        if target_decls:
            target_decls[0].resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

    def _infer_enumerate_for(
        self,
        stmt: HirFor,
        target_decls: list[HirVarDecl],
    ) -> None:
        if len(stmt.targets) != 2:
            raise self._type_error_cls("enumerate(...) expects two loop targets")
        if not isinstance(stmt.iterable, HirCall):
            raise self._type_error_cls("enumerate call shape was not preserved")
        if stmt.iterable.args[0].resolved_type is None:
            raise self._type_error_cls("enumerate source has no resolved type")
        source_type = self._resolve_type(stmt.iterable.args[0].resolved_type)
        iterator_methods = self._iterator_protocol_methods(source_type)
        sequence_methods = (
            self._sequence_protocol_methods(source_type)
            if not iterator_methods
            else None
        )
        if (
            not self._is_supported_for_iterable_type(source_type)
            and not iterator_methods
            and not sequence_methods
        ):
            raise self._type_error_cls(
                "enumerate currently supports list[T], array[T, N], tuple[...], "
                + "dict[K, V], dict.values(), dict.items(), set[T], sequence protocol "
                + "objects, and iterator protocol objects"
            )
        if len(target_decls) < 2:
            return
        target_decls[0].resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        if iterator_methods:
            iter_method, next_method = iterator_methods
            effective_iter, next_opt = self._iterator_protocol_for_dispatch(
                source_type, iter_method, next_method
            )
            stmt.loop_dispatch.iterator_iter_function = effective_iter
            stmt.loop_dispatch.iterator_next_function = next_method
            stmt.loop_dispatch.iterator_next_opt_function = next_opt
            target_decls[1].resolved_type = (
                self._resolve_type(next_method.return_type)
                if next_method.return_type
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )
        elif sequence_methods:
            len_method, getitem = sequence_methods
            stmt.loop_dispatch.sequence_len_function = len_method
            stmt.loop_dispatch.sequence_getitem_function = getitem
            target_decls[1].resolved_type = self._sequence_item_type(
                getitem.return_type
            )
        else:
            target_decls[1].resolved_type = self._iterable_value_type(source_type)

    def _infer_single_target_for(
        self,
        stmt: HirFor,
        target_decls: list[HirVarDecl],
        value_type: HirType,
        error_message: str,
    ) -> None:
        if len(stmt.targets) != 1:
            raise self._type_error_cls(error_message)
        if target_decls:
            target_decls[0].resolved_type = value_type

    def _infer_value_targets_for(
        self,
        stmt: HirFor,
        target_decls: list[HirVarDecl],
        value_type: HirType,
        error_message: str,
    ) -> None:
        if len(stmt.targets) == 1:
            if target_decls:
                target_decls[0].resolved_type = value_type
            return
        value_type = self._resolve_type(value_type)
        if not isinstance(value_type, HirTupleType) or len(stmt.targets) != len(
            value_type.elements
        ):
            raise self._type_error_cls(error_message)
        for target_decl, element_type in zip(target_decls, value_type.elements):
            target_decl.resolved_type = element_type

    def _infer_dict_view_for(
        self,
        stmt: HirFor,
        target_decls: list[HirVarDecl],
        view_type: HirType,
    ) -> None:
        if (
            isinstance(view_type, HirUnresolvedType)
            and view_type.name == "dict.items"
            and len(stmt.targets) == 2
        ):
            self._infer_dict_items_targets(target_decls, view_type)
            return
        self._infer_value_targets_for(
            stmt,
            target_decls,
            self._iterable_value_type(view_type),
            f"for over {view_type} expects one target or tuple-arity targets",
        )

    def _infer_dict_view_iterator_for(
        self,
        stmt: HirFor,
        target_decls: list[HirVarDecl],
        iterator_type: HirType,
    ) -> None:
        if (
            isinstance(iterator_type, HirUnresolvedType)
            and iterator_type.name == "dict.items.iterator"
            and len(stmt.targets) == 2
        ):
            metadata = self._iterator_type_metadata(iterator_type)
            if len(target_decls) >= 2:
                target_decls[0].resolved_type = metadata.key
                target_decls[1].resolved_type = metadata.value
            return
        self._infer_value_targets_for(
            stmt,
            target_decls,
            self._dict_view_iterator_value_type(iterator_type),
            f"for over {iterator_type} expects one target or tuple-arity targets",
        )

    def _infer_dict_items_targets(
        self,
        target_decls: list[HirVarDecl],
        typ: HirUnresolvedType,
    ) -> None:
        if len(target_decls) < 2:
            return
        metadata = typ.dict_view_metadata
        target_decls[0].resolved_type = metadata.key
        target_decls[1].resolved_type = metadata.value

    def _infer_sequence_protocol_for(
        self,
        stmt: HirFor,
        target_decls: list[HirVarDecl],
        sequence_methods: tuple[HirFunction, HirFunction],
    ) -> None:
        len_method, getitem = sequence_methods
        stmt.loop_dispatch.sequence_len_function = len_method
        stmt.loop_dispatch.sequence_getitem_function = getitem
        self._infer_value_targets_for(
            stmt,
            target_decls,
            self._sequence_item_type(getitem.return_type),
            "for over sequence protocol expects one target or tuple-arity targets",
        )

    def _infer_iterator_protocol_for(
        self,
        stmt: HirFor,
        target_decls: list[HirVarDecl],
        iterator_methods: tuple[HirFunction, HirFunction],
    ) -> None:
        iter_method, next_method = iterator_methods
        iterable_type = (
            self._resolve_type(stmt.iterable.resolved_type)
            if stmt.iterable.resolved_type is not None
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        effective_iter, next_opt = self._iterator_protocol_for_dispatch(
            iterable_type, iter_method, next_method
        )
        stmt.loop_dispatch.iterator_iter_function = effective_iter
        stmt.loop_dispatch.iterator_next_function = next_method
        stmt.loop_dispatch.iterator_next_opt_function = next_opt
        value_type = (
            self._resolve_type(next_method.return_type)
            if next_method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._infer_value_targets_for(
            stmt,
            target_decls,
            value_type,
            "for over iterator protocol expects one target or tuple-arity targets",
        )

    def _is_enumerate_call(self, expr: HirExpression) -> bool:
        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "enumerate"
            and len(expr.args) == 1
            and not expr.kwargs
        )

    def _is_range_call(self, expr: HirExpression) -> bool:
        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "range"
            and len(expr.args) >= 1
            and not expr.kwargs
        )

    def _dict_view_type(
        self, dict_type: HirDictType, view_name: str
    ) -> HirUnresolvedType:
        view_type = HirUnresolvedType(name=f"dict.{view_name}")
        view_type.dict_view_metadata.key = dict_type.key
        view_type.dict_view_metadata.value = dict_type.value
        return view_type

    def _list_iterator_type(self, list_type: HirListType) -> HirUnresolvedType:
        iterator_type = HirUnresolvedType(name="list.iterator")
        iterator_type.iterator_metadata.inner = list_type.inner
        return iterator_type

    def _array_iterator_type(self, array_type: HirArrayType) -> HirUnresolvedType:
        if isinstance(array_type.size, bool) or not isinstance(array_type.size, int):
            raise self._type_error_cls(
                "array iterator requires a concrete integer size"
            )
        iterator_type = HirUnresolvedType(name="array.iterator")
        iterator_type.iterator_metadata.inner = array_type.inner
        iterator_type.iterator_metadata.array_size = array_type.size
        return iterator_type

    def _dict_iterator_type(self, dict_type: HirDictType) -> HirUnresolvedType:
        iterator_type = HirUnresolvedType(name="dict.iterator")
        iterator_type.iterator_metadata.key = dict_type.key
        iterator_type.iterator_metadata.value = dict_type.value
        return iterator_type

    def _set_iterator_type(self, set_type: HirSetType) -> HirUnresolvedType:
        iterator_type = HirUnresolvedType(name="set.iterator")
        iterator_type.iterator_metadata.inner = set_type.inner
        return iterator_type

    def _dict_view_iterator_type(
        self, view_type: HirUnresolvedType
    ) -> HirUnresolvedType:
        iterator_type = HirUnresolvedType(name=f"{view_type.name}.iterator")
        view_metadata = self._dict_view_type_metadata(view_type)
        iterator_type.iterator_metadata.key = view_metadata.key
        iterator_type.iterator_metadata.value = view_metadata.value
        return iterator_type

    def _tuple_iterator_type(self, tuple_type: HirTupleType) -> HirUnresolvedType:
        iterator_type = HirUnresolvedType(name="tuple.iterator")
        iterator_type.iterator_metadata.elements = tuple(tuple_type.elements)
        iterator_type.iterator_metadata.value_type = self._tuple_iter_value_type(
            tuple_type
        )
        return iterator_type

    def _iterator_type_metadata(self, typ: HirType) -> HirIteratorTypeMetadata:
        if not isinstance(typ, HirUnresolvedType):
            raise self._type_error_cls(f"Expected an iterator type, got {typ}")
        return typ.iterator_metadata

    def _dict_view_type_metadata(self, typ: HirType) -> HirDictViewTypeMetadata:
        if not isinstance(typ, HirUnresolvedType):
            raise self._type_error_cls(f"Expected a dict view type, got {typ}")
        return typ.dict_view_metadata

    def _is_dict_view_type(self, typ: HirType) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name in {
            "dict.values",
            "dict.items",
        }

    def _is_list_iterator_type(self, typ: HirType) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name == "list.iterator"

    def _is_array_iterator_type(self, typ: HirType) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name == "array.iterator"

    def _is_dict_iterator_type(self, typ: HirType) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name == "dict.iterator"

    def _is_set_iterator_type(self, typ: HirType) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name == "set.iterator"

    def _is_hash_iterator_type(self, typ: HirType) -> bool:
        return self._is_dict_iterator_type(typ) or self._is_set_iterator_type(typ)

    def _is_dict_view_iterator_type(self, typ: HirType) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name in {
            "dict.values.iterator",
            "dict.items.iterator",
        }

    def _is_tuple_iterator_type(self, typ: HirType) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name == "tuple.iterator"

    @override
    def _is_supported_for_iterable_type(self, typ: HirType) -> bool:
        return (
            isinstance(
                typ, (HirListType, HirArrayType, HirTupleType, HirDictType, HirSetType)
            )
            or self._is_dict_view_type(typ)
            or self._is_list_iterator_type(typ)
            or self._is_array_iterator_type(typ)
            or self._is_hash_iterator_type(typ)
            or self._is_dict_view_iterator_type(typ)
            or self._is_tuple_iterator_type(typ)
        )

    def _iterable_value_type(self, typ: HirType) -> HirType:
        typ = self._resolve_type(typ)
        if isinstance(typ, (HirListType, HirArrayType)):
            return typ.inner
        if self._is_list_iterator_type(typ):
            return self._list_iterator_value_type(typ)
        if self._is_array_iterator_type(typ):
            return self._array_iterator_value_type(typ)
        if isinstance(typ, HirTupleType):
            return self._tuple_iter_value_type(typ)
        if self._is_tuple_iterator_type(typ):
            return self._tuple_iterator_value_type(typ)
        if isinstance(typ, HirDictType):
            return typ.key
        if self._is_dict_iterator_type(typ):
            return self._dict_iterator_value_type(typ)
        if self._is_dict_view_type(typ):
            metadata = self._dict_view_type_metadata(typ)
            if metadata.key is None or metadata.value is None:
                raise self._type_error_cls(f"{typ} is missing its key/value type")
            if isinstance(typ, HirUnresolvedType) and typ.name == "dict.values":
                return metadata.value
            return HirTupleType(elements=[metadata.key, metadata.value])
        if self._is_dict_view_iterator_type(typ):
            return self._dict_view_iterator_value_type(typ)
        if isinstance(typ, HirSetType):
            return typ.inner
        if self._is_set_iterator_type(typ):
            return self._set_iterator_value_type(typ)
        raise self._type_error_cls(f"Unsupported iterable type {typ}")

    def _list_iterator_value_type(self, typ: HirType) -> HirType:
        inner = self._iterator_type_metadata(typ).inner
        if inner is None:
            raise self._type_error_cls("list.iterator is missing its element type")
        return inner

    def _array_iterator_value_type(self, typ: HirType) -> HirType:
        inner = self._iterator_type_metadata(typ).inner
        if inner is None:
            raise self._type_error_cls("array.iterator is missing its element type")
        return inner

    def _dict_iterator_value_type(self, typ: HirType) -> HirType:
        key = self._iterator_type_metadata(typ).key
        if key is None:
            raise self._type_error_cls("dict.iterator is missing its key type")
        return key

    def _set_iterator_value_type(self, typ: HirType) -> HirType:
        inner = self._iterator_type_metadata(typ).inner
        if inner is None:
            raise self._type_error_cls("set.iterator is missing its element type")
        return inner

    def _dict_view_iterator_value_type(self, typ: HirType) -> HirType:
        metadata = self._iterator_type_metadata(typ)
        key = metadata.key
        value = metadata.value
        if key is None or value is None:
            raise self._type_error_cls(f"{typ} is missing its key/value type")
        if isinstance(typ, HirUnresolvedType) and typ.name == "dict.values.iterator":
            return value
        return HirTupleType(elements=[key, value])

    def _tuple_iterator_value_type(self, typ: HirType) -> HirType:
        value_type = self._iterator_type_metadata(typ).value_type
        if value_type is None:
            raise self._type_error_cls("tuple.iterator is missing its value type")
        return value_type
