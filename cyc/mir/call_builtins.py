"""MIR lowering for built-in call expressions."""

from __future__ import annotations

from typing import cast

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFunction,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.type_identity import is_std_prelude_class, std_class_template_name
from cyc.mir.call_ordered_args import (
    OrderedCallLoweringHost,
    ensure_remaining_call_unpack_temps,
)
from cyc.mir.callable_storage_abi import project_callable_storage_fields_for_abi
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.std_container_literals import stage_rvalue_class_receiver

__all__: list[str] = ["BuiltinCallLoweringMixin"]


class BuiltinCallLoweringMixin:
    """Lower built-in free functions with MIR-level special forms."""

    def _lower_builtin_call_expr(
        self: FunctionLoweringHost,
        expr: HirCall,
        callee_name: str,
    ) -> tuple[MirVar, HirType | None] | None:
        if callee_name in {"len", "iter", "alloc", "dealloc"}:
            ensure_remaining_call_unpack_temps(
                cast(OrderedCallLoweringHost, cast(object, self)), expr
            )
        if callee_name == "len":
            return self._lower_len_call(expr)
        if callee_name == "iter":
            return self._lower_iter_call(expr)
        if callee_name == "alloc":
            return self._lower_alloc_call(expr)
        if callee_name == "dealloc":
            return self._lower_dealloc_call(expr)
        return None

    def _lower_alloc_call(
        self: FunctionLoweringHost, expr: HirCall
    ) -> tuple[MirVar, HirType | None]:
        count_var, _ = self._lower_expr(expr.args[1])
        v = self._current_func.new_var("raw_alloc")
        v.type = expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.RAW_ALLOC,
                dest=v,
                lhs=MirOperand(kind="var", value=count_var),
                rhs=MirOperand(kind="const", value=expr.alloc_element_type),
            )
        )
        return v, expr.resolved_type

    def _lower_dealloc_call(
        self: FunctionLoweringHost, expr: HirCall
    ) -> tuple[MirVar, HirType | None]:
        ptr_var, _ = self._lower_expr(expr.args[0])
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.RAW_DEALLOC,
                lhs=MirOperand(kind="var", value=ptr_var),
            )
        )
        v = self._current_func.new_var("raw_dealloc")
        v.type = expr.resolved_type
        return v, expr.resolved_type

    def _lower_len_call(
        self: FunctionLoweringHost, expr: HirCall
    ) -> tuple[MirVar, HirType | None]:
        v = self._current_func.new_var("list_len")
        v.type = expr.resolved_type
        arg_type = self._canonical_type(expr.args[0].resolved_type)
        if isinstance(arg_type, HirArrayType):
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.ADD,
                    dest=v,
                    lhs=MirOperand(
                        kind="const",
                        value=self._array_size(arg_type),
                        type=expr.resolved_type,
                    ),
                    rhs=MirOperand(kind="const", value=0, type=expr.resolved_type),
                )
            )
            return v, expr.resolved_type
        if isinstance(arg_type, HirTupleType):
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.ADD,
                    dest=v,
                    lhs=MirOperand(
                        kind="const",
                        value=len(arg_type.elements),
                        type=expr.resolved_type,
                    ),
                    rhs=MirOperand(kind="const", value=0, type=expr.resolved_type),
                )
            )
            return v, expr.resolved_type
        if (
            isinstance(arg_type, HirPrimitiveType)
            and arg_type.kind == PrimitiveKind.STR
        ):
            obj_var, _ = self._lower_expr(expr.args[0])
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STR_LEN,
                    dest=v,
                    lhs=MirOperand(kind="var", value=obj_var),
                )
            )
            return v, expr.resolved_type
        if self._is_dict_view_type(arg_type):
            dict_var = self._lower_dict_view_source(expr.args[0])
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.DICT_LEN,
                    dest=v,
                    lhs=MirOperand(kind="var", value=dict_var),
                )
            )
            return v, expr.resolved_type
        if isinstance(expr.resolved_func, HirFunction):
            receiver = expr.cref_protocol_receiver or expr.args[0]
            obj_var, _ = self._lower_expr(receiver)
            len_method = expr.resolved_func
            self._emit_sequence_protocol_method_call(obj_var, len_method, [], v)
            return v, expr.resolved_type
        obj_var, _ = self._lower_expr(expr.args[0])
        if isinstance(arg_type, HirDictType):
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.DICT_LEN,
                    dest=v,
                    lhs=MirOperand(kind="var", value=obj_var),
                )
            )
            return v, expr.resolved_type
        if isinstance(arg_type, HirSetType):
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.SET_LEN,
                    dest=v,
                    lhs=MirOperand(kind="var", value=obj_var),
                )
            )
            return v, expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LIST_LEN,
                dest=v,
                lhs=MirOperand(kind="var", value=obj_var),
            )
        )
        return v, expr.resolved_type

    def _lower_iter_call(
        self: FunctionLoweringHost, expr: HirCall
    ) -> tuple[MirVar, HirType | None]:
        iter_method = (
            expr.resolved_func if isinstance(expr.resolved_func, HirFunction) else None
        )
        if iter_method is None and self._is_tuple_iterator_type(expr.resolved_type):
            return self._lower_tuple_iter_call(expr)
        # Array iterators need the source's original address or a temporary slot, evaluated once via a dedicated path.
        if iter_method is None and self._is_array_iterator_type(expr.resolved_type):
            return self._lower_array_iter_call(expr)
        if iter_method is None and self._is_dict_view_iterator_type(expr.resolved_type):
            owns_source = False
            if isinstance(expr.args[0], HirCall):
                owns_source = self._iterator_source_is_owned(
                    self._dict_view_source_expr(expr.args[0])
                )
            obj_var = self._lower_dict_view_source(expr.args[0])
            return self._lower_dict_view_iter_call(expr, obj_var, owns_source)
        receiver = expr.cref_protocol_receiver or expr.args[0]
        obj_var, _ = self._lower_expr(receiver)
        if iter_method is None and self._is_list_iterator_type(expr.resolved_type):
            return self._lower_list_iter_call(
                expr, obj_var, self._iterator_source_is_owned(expr.args[0])
            )
        if iter_method is None and self._is_hash_iterator_type(expr.resolved_type):
            return self._lower_hash_iter_call(
                expr, obj_var, self._iterator_source_is_owned(expr.args[0])
            )
        if iter_method is None:
            raise NotImplementedError("unresolved iter(...) protocol call")
        receiver_cls_name = self._class_name_from_type(
            self._canonical_type(receiver.resolved_type)
        )
        if receiver_cls_name is not None:
            obj_var, is_expiring_rvalue = stage_rvalue_class_receiver(
                self, receiver, obj_var, receiver_cls_name
            )
            if is_expiring_rvalue:
                recv_cls = self._classes.get(receiver_cls_name)
                if (
                    recv_cls is not None
                    and is_std_prelude_class(recv_cls)
                    and std_class_template_name(recv_cls) in {"list", "dict", "set"}
                ):
                    take_iter = recv_cls.method_definitions.get("__iter_take__")
                    if isinstance(take_iter, HirFunction):
                        iter_method = take_iter
        v = self._current_func.new_var("iter")
        v.type = expr.resolved_type
        self._mark_callable_result_storage_abi_from_function(
            v, expr.resolved_type, iter_method
        )
        self._emit_sequence_protocol_method_call(obj_var, iter_method, [], v)
        return v, expr.resolved_type

    def _lower_list_iter_call(
        self: FunctionLoweringHost,
        expr: HirCall,
        obj_var: MirVar,
        owns_source: bool = False,
    ) -> tuple[MirVar, HirType | None]:
        iterator_var = self._current_func.new_var("list_iter")
        iterator_type = cast(HirType, expr.resolved_type)
        storage_type = self._list_iterator_storage_type(iterator_type)
        iterator_var.type = storage_type
        self._copy_callable_storage_abi(iterator_var, obj_var)
        # Heap-allocate a ref-counted control block so saved iterators share the cursor and release safely across copies, escaping returns, and exception cleanup.
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.HEAP_ALLOC_TEMP,
                dest=iterator_var,
                rhs=MirOperand(kind="const", value=storage_type),
            )
        )

        list_slot = self._list_iterator_list_slot(iterator_var, iterator_type)
        self._copy_callable_storage_abi(list_slot, obj_var)
        if not owns_source:
            # When borrowing an existing container, store its handle directly without copying or extending its lifetime.
            list_slot.borrowed_container_slot = True
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="var", value=list_slot),
            )
        )

        index_slot = self._list_iterator_index_slot(iterator_var, iterator_type)
        zero = self._zero_value(
            self._current_func, HirPrimitiveType(kind=PrimitiveKind.INT64)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=index_slot),
            )
        )
        self._store_iterator_owned_flag(
            self._list_iterator_owned_slot(iterator_var, iterator_type),
            owns_source,
        )
        _store_iterator_initial_refcount(self, iterator_var)
        iterator_var.mark_cleanup_resource_owned("iterator")
        return iterator_var, expr.resolved_type

    def _lower_tuple_iter_call(
        self: FunctionLoweringHost,
        expr: HirCall,
    ) -> tuple[MirVar, HirType | None]:
        iterator_var = self._current_func.new_var("tuple_iter")
        iterator_type = cast(HirType, expr.resolved_type)
        iterator_var.type = self._tuple_iterator_storage_type(iterator_type)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ALLOCA,
                dest=iterator_var,
            )
        )

        tuple_expr = expr.args[0]
        if self._is_lowerable_lvalue_expr(tuple_expr):
            tuple_var = self._lower_lvalue_addr(tuple_expr)
        else:
            tuple_var, _ = self._lower_expr(tuple_expr)
            tuple_var = self._materialize_iterator_rvalue_source(
                tuple_var,
                self._tuple_iterator_tuple_type(iterator_type),
                "tuple_iter_source",
            )

        self._copy_callable_storage_abi(iterator_var, tuple_var)
        tuple_slot = self._tuple_iterator_tuple_slot(iterator_var, iterator_type)
        self._copy_callable_storage_abi(tuple_slot, tuple_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=tuple_var),
                rhs=MirOperand(kind="var", value=tuple_slot),
            )
        )

        index_slot = self._tuple_iterator_index_slot(iterator_var)
        zero = self._zero_value(
            self._current_func, HirPrimitiveType(kind=PrimitiveKind.INT64)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=index_slot),
            )
        )
        return iterator_var, expr.resolved_type

    def _list_iterator_storage_type(
        self: FunctionLoweringHost,
        iterator_type: HirType,
    ) -> HirUnresolvedType:
        storage_type = HirUnresolvedType(name="list.iterator.storage")
        storage_type.iterator_metadata.inner = self._list_iterator_value_type(
            iterator_type
        )
        return storage_type

    def _lower_array_iter_call(
        self: FunctionLoweringHost,
        expr: HirCall,
    ) -> tuple[MirVar, HirType | None]:
        iterator_var = self._current_func.new_var("array_iter")
        iterator_type = cast(HirType, expr.resolved_type)
        iterator_var.type = self._array_iterator_storage_type(iterator_type)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ALLOCA,
                dest=iterator_var,
            )
        )

        array_expr = expr.args[0]
        if self._is_lowerable_lvalue_expr(
            array_expr
        ) or self._is_ref_array_iterator_source_expr(array_expr):
            array_var = self._lower_lvalue_addr(array_expr)
        else:
            array_var, _ = self._lower_expr(array_expr)
            array_var = self._materialize_iterator_rvalue_source(
                array_var,
                self._array_iterator_array_type(iterator_type),
                "array_iter_source",
            )
        array_type = self._array_iterator_array_type(iterator_type)
        self._apply_array_iterator_source_callable_storage_abi(
            iterator_var, array_var, array_type
        )

        array_slot = self._array_iterator_array_slot(iterator_var, iterator_type)
        self._apply_array_iterator_source_callable_storage_abi(
            array_slot, array_var, array_type
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=array_var),
                rhs=MirOperand(kind="var", value=array_slot),
            )
        )

        index_slot = self._array_iterator_index_slot(iterator_var)
        zero = self._zero_value(
            self._current_func, HirPrimitiveType(kind=PrimitiveKind.INT64)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=index_slot),
            )
        )
        return iterator_var, expr.resolved_type

    def _is_ref_array_iterator_source_expr(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        if not isinstance(expr, HirCall) or expr.args or expr.kwargs:
            return False
        callee_type = self._canonical_type(expr.callee.resolved_type)
        result_type = self._canonical_type(expr.resolved_type)
        return isinstance(callee_type, (HirRefType, HirCrefType)) and isinstance(
            result_type, HirArrayType
        )

    def _apply_array_iterator_source_callable_storage_abi(
        self: FunctionLoweringHost,
        target: MirVar,
        source: MirVar,
        array_type: HirArrayType,
    ) -> None:
        source_type = self._canonical_type(cast(HirType | None, source.type))
        ref_inner_abi = source.ref_inner_callable_storage_abi
        callable_storage_abi = (
            ref_inner_abi
            if isinstance(source_type, (HirRefType, HirCrefType))
            and ref_inner_abi is not None
            else source.callable_storage_abi or ref_inner_abi
        )
        if callable_storage_abi is None:
            self._copy_callable_storage_abi(target, source)
            return
        target.callable_storage_abi = callable_storage_abi
        self._apply_projected_callable_storage_metadata(
            target,
            array_type,
            project_callable_storage_fields_for_abi(callable_storage_abi),
        )

    def _array_iterator_storage_type(
        self: FunctionLoweringHost,
        iterator_type: HirType,
    ) -> HirUnresolvedType:
        storage_type = HirUnresolvedType(name="array.iterator.storage")
        storage_type.iterator_metadata.inner = self._array_iterator_value_type(
            iterator_type
        )
        storage_type.iterator_metadata.array_size = (
            cast(HirUnresolvedType, iterator_type).iterator_metadata.array_size
        )
        return storage_type

    def _materialize_iterator_rvalue_source(
        self: FunctionLoweringHost,
        value_var: MirVar,
        source_type: HirType,
        name: str,
    ) -> MirVar:
        if self._is_pointer_like_mir_var(value_var):
            return value_var
        slot = self._current_func.new_var(name)
        slot.type = source_type
        self._copy_callable_storage_abi(slot, value_var)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=slot)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="var", value=slot),
            )
        )
        return slot

    def _is_pointer_like_mir_var(
        self: FunctionLoweringHost, value_var: MirVar
    ) -> bool:
        return (
            value_var.is_address_value
            or isinstance(value_var.type, HirRefType)
            or value_var.type_hint is not None
        )

    def _lower_hash_iter_call(
        self: FunctionLoweringHost,
        expr: HirCall,
        obj_var: MirVar,
        owns_source: bool = False,
    ) -> tuple[MirVar, HirType | None]:
        iterator_var = self._current_func.new_var("hash_iter")
        iterator_type = cast(HirUnresolvedType, expr.resolved_type)
        storage_type = self._hash_iterator_storage_type(iterator_type)
        iterator_var.type = storage_type
        self._copy_callable_storage_abi(iterator_var, obj_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.HEAP_ALLOC_TEMP,
                dest=iterator_var,
                rhs=MirOperand(kind="const", value=storage_type),
            )
        )

        spec = self._hash_iterator_spec(iterator_type)
        collection_slot = self._hash_iterator_collection_slot(
            iterator_var, iterator_type, spec
        )
        self._copy_callable_storage_abi(collection_slot, obj_var)
        if not owns_source:
            collection_slot.borrowed_container_slot = True
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="var", value=collection_slot),
            )
        )

        index_slot = self._hash_iterator_index_slot(iterator_var, spec)
        zero = self._zero_value(
            self._current_func, HirPrimitiveType(kind=PrimitiveKind.INT64)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=index_slot),
            )
        )
        self._store_iterator_owned_flag(
            self._hash_iterator_owned_slot(iterator_var, spec),
            owns_source,
        )
        _store_iterator_initial_refcount(self, iterator_var)
        iterator_var.mark_cleanup_resource_owned("iterator")
        return iterator_var, expr.resolved_type

    def _hash_iterator_storage_type(
        self: FunctionLoweringHost,
        iterator_type: HirUnresolvedType,
    ) -> HirUnresolvedType:
        storage_type = HirUnresolvedType(name=f"{iterator_type.name}.storage")
        if self._is_dict_iterator_type(iterator_type):
            storage_type.iterator_metadata.key = iterator_type.iterator_metadata.key
            storage_type.iterator_metadata.value = iterator_type.iterator_metadata.value
        elif self._is_set_iterator_type(iterator_type):
            storage_type.iterator_metadata.inner = self._set_iterator_value_type(
                iterator_type
            )
        else:
            raise TypeError(f"Unsupported hash iterator type {iterator_type}")
        return storage_type

    def _lower_dict_view_iter_call(
        self: FunctionLoweringHost,
        expr: HirCall,
        obj_var: MirVar,
        owns_source: bool = False,
    ) -> tuple[MirVar, HirType | None]:
        iterator_var = self._current_func.new_var("dict_view_iter")
        iterator_type = cast(HirType, expr.resolved_type)
        storage_type = self._dict_view_iterator_storage_type(iterator_type)
        iterator_var.type = storage_type
        self._copy_callable_storage_abi(iterator_var, obj_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.HEAP_ALLOC_TEMP,
                dest=iterator_var,
                rhs=MirOperand(kind="const", value=storage_type),
            )
        )

        dict_slot = self._dict_view_iterator_dict_slot(iterator_var)
        self._copy_callable_storage_abi(dict_slot, obj_var)
        if not owns_source:
            dict_slot.borrowed_container_slot = True
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="var", value=dict_slot),
            )
        )

        index_slot = self._dict_view_iterator_index_slot(iterator_var)
        zero = self._zero_value(
            self._current_func, HirPrimitiveType(kind=PrimitiveKind.INT64)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=index_slot),
            )
        )
        self._store_iterator_owned_flag(
            self._dict_view_iterator_owned_slot(iterator_var),
            owns_source,
        )
        _store_iterator_initial_refcount(self, iterator_var)
        iterator_var.mark_cleanup_resource_owned("iterator")
        return iterator_var, expr.resolved_type

    def _iterator_source_is_owned(
        self: FunctionLoweringHost, source: HirExpression
    ) -> bool:
        return not self._is_lowerable_lvalue_expr(source)

    def _store_iterator_owned_flag(
        self: FunctionLoweringHost, owned_slot: MirVar, owns_source: bool
    ) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        flag = self._current_func.new_var("iter_owned")
        flag.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=flag,
                lhs=MirOperand(
                    kind="const", value=1 if owns_source else 0, type=int64_type
                ),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=flag),
                rhs=MirOperand(kind="var", value=owned_slot),
            )
        )


def _store_iterator_initial_refcount(
    host: FunctionLoweringHost,
    iterator_var: MirVar,
) -> None:
    """Initialize the reference count of a newly heap-allocated iterator control block to 1."""

    int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
    rc_slot = host._current_func.new_var("iter_rc_slot")
    rc_slot.type = int64_type
    one = host._current_func.new_var("iter_rc_one")
    one.type = int64_type
    host._current_block.instructions.extend(
        (
            MirInstr(
                opcode=Opcode.GEP,
                dest=rc_slot,
                lhs=MirOperand(kind="var", value=iterator_var),
                rhs=MirOperand(kind="const", value=3),
            ),
            MirInstr(
                opcode=Opcode.ADD,
                dest=one,
                lhs=MirOperand(kind="const", value=1, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=one),
                rhs=MirOperand(kind="var", value=rc_slot),
            ),
        )
    )
