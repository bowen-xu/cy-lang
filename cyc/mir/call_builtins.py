"""MIR lowering for built-in call expressions."""

from __future__ import annotations

from cyc.hir.nodes import *
from cyc.mir.ir import MirInstr, MirOperand, Opcode


class BuiltinCallLoweringMixin:
    """Lower built-in free functions with MIR-level special forms."""

    def _lower_builtin_call_expr(self, expr: HirCall, callee_name: str):
        if callee_name == 'len':
            return self._lower_len_call(expr)
        if callee_name == 'iter':
            return self._lower_iter_call(expr)
        if callee_name == 'alloc':
            return self._lower_alloc_call(expr)
        if callee_name == 'dealloc':
            return self._lower_dealloc_call(expr)
        return None

    def _lower_alloc_call(self, expr: HirCall):
        count_var, _ = self._lower_expr(expr.args[1])
        v = self._current_func.new_var("raw_alloc")
        v.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.RAW_ALLOC,
            dest=v,
            lhs=MirOperand(kind="var", value=count_var),
            rhs=MirOperand(kind="const", value=getattr(expr, "_alloc_element_type", None)),
        ))
        return v, expr.resolved_type

    def _lower_dealloc_call(self, expr: HirCall):
        ptr_var, _ = self._lower_expr(expr.args[0])
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.RAW_DEALLOC,
            lhs=MirOperand(kind="var", value=ptr_var),
        ))
        v = self._current_func.new_var("raw_dealloc")
        v.type = expr.resolved_type
        return v, expr.resolved_type

    def _lower_len_call(self, expr: HirCall):
        v = self._current_func.new_var("list_len")
        v.type = expr.resolved_type
        arg_type = self._canonical_type(expr.args[0].resolved_type)
        if isinstance(arg_type, HirArrayType):
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD,
                dest=v,
                lhs=MirOperand(kind='const', value=self._array_size(arg_type), type=expr.resolved_type),
                rhs=MirOperand(kind='const', value=0, type=expr.resolved_type),
            ))
            return v, expr.resolved_type
        if isinstance(arg_type, HirTupleType):
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD,
                dest=v,
                lhs=MirOperand(kind='const', value=len(arg_type.elements), type=expr.resolved_type),
                rhs=MirOperand(kind='const', value=0, type=expr.resolved_type),
            ))
            return v, expr.resolved_type
        if isinstance(arg_type, HirPrimitiveType) and arg_type.kind == PrimitiveKind.STR:
            obj_var, _ = self._lower_expr(expr.args[0])
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STR_LEN,
                dest=v,
                lhs=MirOperand(kind='var', value=obj_var),
            ))
            return v, expr.resolved_type
        if self._is_dict_view_type(arg_type):
            dict_var = self._lower_dict_view_source(expr.args[0])
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.DICT_LEN,
                dest=v,
                lhs=MirOperand(kind='var', value=dict_var),
            ))
            return v, expr.resolved_type
        if getattr(expr, 'resolved_func', None) is not None:
            receiver = getattr(expr, "_cref_protocol_receiver", expr.args[0])
            obj_var, _ = self._lower_expr(receiver)
            len_method = expr.resolved_func
            self._emit_sequence_protocol_method_call(obj_var, len_method, [], v)
            return v, expr.resolved_type
        obj_var, _ = self._lower_expr(expr.args[0])
        if isinstance(arg_type, HirDictType):
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.DICT_LEN,
                dest=v,
                lhs=MirOperand(kind='var', value=obj_var),
            ))
            return v, expr.resolved_type
        if isinstance(arg_type, HirSetType):
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.SET_LEN,
                dest=v,
                lhs=MirOperand(kind='var', value=obj_var),
            ))
            return v, expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LIST_LEN,
            dest=v,
            lhs=MirOperand(kind='var', value=obj_var),
        ))
        return v, expr.resolved_type

    def _lower_iter_call(self, expr: HirCall):
        iter_method = getattr(expr, 'resolved_func', None)
        if iter_method is None and self._is_tuple_iterator_type(expr.resolved_type):
            return self._lower_tuple_iter_call(expr)
        if iter_method is None and self._is_dict_view_iterator_type(expr.resolved_type):
            owns_source = False
            if isinstance(expr.args[0], HirCall):
                owns_source = self._iterator_source_is_owned(self._dict_view_source_expr(expr.args[0]))
            obj_var = self._lower_dict_view_source(expr.args[0])
            return self._lower_dict_view_iter_call(expr, obj_var, owns_source)
        receiver = getattr(expr, "_cref_protocol_receiver", expr.args[0])
        obj_var, _ = self._lower_expr(receiver)
        if iter_method is None and self._is_list_iterator_type(expr.resolved_type):
            return self._lower_list_iter_call(expr, obj_var, self._iterator_source_is_owned(expr.args[0]))
        if iter_method is None and self._is_array_iterator_type(expr.resolved_type):
            return self._lower_array_iter_call(expr)
        if iter_method is None and self._is_hash_iterator_type(expr.resolved_type):
            return self._lower_hash_iter_call(expr, obj_var, self._iterator_source_is_owned(expr.args[0]))
        if iter_method is None:
            raise NotImplementedError("unresolved iter(...) protocol call")
        v = self._current_func.new_var("iter")
        v.type = expr.resolved_type
        self._emit_sequence_protocol_method_call(obj_var, iter_method, [], v)
        return v, expr.resolved_type

    def _lower_list_iter_call(self, expr: HirCall, obj_var, owns_source: bool = False):
        iterator_var = self._current_func.new_var("list_iter")
        iterator_var.type = self._list_iterator_storage_type(expr.resolved_type)
        iterator_var.list_elem_callable_abi = getattr(obj_var, "list_elem_callable_abi", None)
        iterator_var.list_elem_list_elem_callable_abi = getattr(obj_var, "list_elem_list_elem_callable_abi", None)
        iterator_var.list_elem_tuple_elem_callable_abis = getattr(
            obj_var,
            "list_elem_tuple_elem_callable_abis",
            None,
        )
        iterator_var.list_elem_dict_value_callable_abi = getattr(obj_var, "list_elem_dict_value_callable_abi", None)
        iterator_var.list_elem_dict_value_list_elem_callable_abi = getattr(
            obj_var,
            "list_elem_dict_value_list_elem_callable_abi",
            None,
        )
        iterator_var.list_elem_dict_value_tuple_elem_callable_abis = getattr(
            obj_var,
            "list_elem_dict_value_tuple_elem_callable_abis",
            None,
        )
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA,
            dest=iterator_var,
        ))

        list_slot = self._list_iterator_list_slot(iterator_var, expr.resolved_type)
        list_slot.list_elem_callable_abi = getattr(obj_var, "list_elem_callable_abi", None)
        list_slot.list_elem_list_elem_callable_abi = getattr(obj_var, "list_elem_list_elem_callable_abi", None)
        list_slot.list_elem_tuple_elem_callable_abis = getattr(
            obj_var,
            "list_elem_tuple_elem_callable_abis",
            None,
        )
        list_slot.list_elem_dict_value_callable_abi = getattr(obj_var, "list_elem_dict_value_callable_abi", None)
        list_slot.list_elem_dict_value_list_elem_callable_abi = getattr(
            obj_var,
            "list_elem_dict_value_list_elem_callable_abi",
            None,
        )
        list_slot.list_elem_dict_value_tuple_elem_callable_abis = getattr(
            obj_var,
            "list_elem_dict_value_tuple_elem_callable_abis",
            None,
        )
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=obj_var),
            rhs=MirOperand(kind='var', value=list_slot),
        ))

        index_slot = self._list_iterator_index_slot(iterator_var, expr.resolved_type)
        zero = self._zero_value(self._current_func, HirPrimitiveType(kind=PrimitiveKind.INT64))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero),
            rhs=MirOperand(kind='var', value=index_slot),
        ))
        self._store_iterator_owned_flag(
            self._list_iterator_owned_slot(iterator_var, expr.resolved_type),
            owns_source,
        )
        return iterator_var, expr.resolved_type

    def _lower_tuple_iter_call(self, expr: HirCall):
        iterator_var = self._current_func.new_var("tuple_iter")
        iterator_var.type = self._tuple_iterator_storage_type(expr.resolved_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA,
            dest=iterator_var,
        ))

        tuple_expr = expr.args[0]
        if self._is_lowerable_lvalue_expr(tuple_expr):
            tuple_var = self._lower_lvalue_addr(tuple_expr)
        else:
            tuple_var, _ = self._lower_expr(tuple_expr)
            tuple_var = self._materialize_iterator_rvalue_source(
                tuple_var,
                self._tuple_iterator_tuple_type(expr.resolved_type),
                "tuple_iter_source",
            )

        iterator_var.tuple_elem_callable_abis = getattr(tuple_var, "tuple_elem_callable_abis", None)
        tuple_slot = self._tuple_iterator_tuple_slot(iterator_var, expr.resolved_type)
        tuple_slot.tuple_elem_callable_abis = getattr(tuple_var, "tuple_elem_callable_abis", None)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=tuple_var),
            rhs=MirOperand(kind='var', value=tuple_slot),
        ))

        index_slot = self._tuple_iterator_index_slot(iterator_var)
        zero = self._zero_value(self._current_func, HirPrimitiveType(kind=PrimitiveKind.INT64))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero),
            rhs=MirOperand(kind='var', value=index_slot),
        ))
        return iterator_var, expr.resolved_type

    def _list_iterator_storage_type(self, iterator_type):
        storage_type = HirUnresolvedType(name="list.iterator.storage")
        storage_type.inner = self._list_iterator_value_type(iterator_type)
        return storage_type

    def _lower_array_iter_call(self, expr: HirCall):
        iterator_var = self._current_func.new_var("array_iter")
        iterator_var.type = self._array_iterator_storage_type(expr.resolved_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA,
            dest=iterator_var,
        ))

        array_expr = expr.args[0]
        if self._is_lowerable_lvalue_expr(array_expr):
            array_var = self._lower_lvalue_addr(array_expr)
        else:
            array_var, _ = self._lower_expr(array_expr)
            array_var = self._materialize_iterator_rvalue_source(
                array_var,
                self._array_iterator_array_type(expr.resolved_type),
                "array_iter_source",
            )

        array_slot = self._array_iterator_array_slot(iterator_var, expr.resolved_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=array_var),
            rhs=MirOperand(kind='var', value=array_slot),
        ))

        index_slot = self._array_iterator_index_slot(iterator_var)
        zero = self._zero_value(self._current_func, HirPrimitiveType(kind=PrimitiveKind.INT64))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero),
            rhs=MirOperand(kind='var', value=index_slot),
        ))
        return iterator_var, expr.resolved_type

    def _array_iterator_storage_type(self, iterator_type):
        storage_type = HirUnresolvedType(name="array.iterator.storage")
        storage_type.inner = self._array_iterator_value_type(iterator_type)
        storage_type.size = getattr(iterator_type, "size", None)
        return storage_type

    def _materialize_iterator_rvalue_source(self, value_var: MirVar, source_type, name: str) -> MirVar:
        if self._is_pointer_like_mir_var(value_var):
            return value_var
        slot = self._current_func.new_var(name)
        slot.type = source_type
        slot.tuple_elem_callable_abis = getattr(value_var, "tuple_elem_callable_abis", None)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=slot))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=value_var),
            rhs=MirOperand(kind="var", value=slot),
        ))
        return slot

    def _is_pointer_like_mir_var(self, value_var: MirVar) -> bool:
        return (
            getattr(value_var, "_address_value", False)
            or isinstance(getattr(value_var, "type", None), HirRefType)
            or getattr(value_var, "type_hint", None) is not None
        )

    def _lower_hash_iter_call(self, expr: HirCall, obj_var, owns_source: bool = False):
        iterator_var = self._current_func.new_var("hash_iter")
        iterator_var.type = self._hash_iterator_storage_type(expr.resolved_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA,
            dest=iterator_var,
        ))

        spec = self._hash_iterator_spec(expr.resolved_type)
        collection_slot = self._hash_iterator_collection_slot(iterator_var, expr.resolved_type, spec)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=obj_var),
            rhs=MirOperand(kind='var', value=collection_slot),
        ))

        index_slot = self._hash_iterator_index_slot(iterator_var, spec)
        zero = self._zero_value(self._current_func, HirPrimitiveType(kind=PrimitiveKind.INT64))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero),
            rhs=MirOperand(kind='var', value=index_slot),
        ))
        self._store_iterator_owned_flag(
            self._hash_iterator_owned_slot(iterator_var, spec),
            owns_source,
        )
        return iterator_var, expr.resolved_type

    def _hash_iterator_storage_type(self, iterator_type):
        storage_type = HirUnresolvedType(name=f"{iterator_type.name}.storage")
        if self._is_dict_iterator_type(iterator_type):
            storage_type.key = getattr(iterator_type, "key", None)
            storage_type.value = getattr(iterator_type, "value", None)
        elif self._is_set_iterator_type(iterator_type):
            storage_type.inner = self._set_iterator_value_type(iterator_type)
        else:
            raise TypeError(f"Unsupported hash iterator type {iterator_type}")
        return storage_type

    def _lower_dict_view_iter_call(self, expr: HirCall, obj_var, owns_source: bool = False):
        iterator_var = self._current_func.new_var("dict_view_iter")
        iterator_var.type = self._dict_view_iterator_storage_type(expr.resolved_type)
        iterator_var.dict_value_callable_abi = getattr(obj_var, "dict_value_callable_abi", None)
        iterator_var.dict_value_list_elem_callable_abi = getattr(obj_var, "dict_value_list_elem_callable_abi", None)
        iterator_var.dict_value_tuple_elem_callable_abis = getattr(obj_var, "dict_value_tuple_elem_callable_abis", None)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA,
            dest=iterator_var,
        ))

        dict_slot = self._dict_view_iterator_dict_slot(iterator_var)
        dict_slot.dict_value_callable_abi = getattr(obj_var, "dict_value_callable_abi", None)
        dict_slot.dict_value_list_elem_callable_abi = getattr(obj_var, "dict_value_list_elem_callable_abi", None)
        dict_slot.dict_value_tuple_elem_callable_abis = getattr(obj_var, "dict_value_tuple_elem_callable_abis", None)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=obj_var),
            rhs=MirOperand(kind='var', value=dict_slot),
        ))

        index_slot = self._dict_view_iterator_index_slot(iterator_var)
        zero = self._zero_value(self._current_func, HirPrimitiveType(kind=PrimitiveKind.INT64))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero),
            rhs=MirOperand(kind='var', value=index_slot),
        ))
        self._store_iterator_owned_flag(
            self._dict_view_iterator_owned_slot(iterator_var),
            owns_source,
        )
        return iterator_var, expr.resolved_type

    def _iterator_source_is_owned(self, source: HirExpression) -> bool:
        return not self._is_lowerable_lvalue_expr(source)

    def _store_iterator_owned_flag(self, owned_slot: MirVar, owns_source: bool) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        flag = self._current_func.new_var("iter_owned")
        flag.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=flag,
            lhs=MirOperand(kind="const", value=1 if owns_source else 0, type=int64_type),
            rhs=MirOperand(kind="const", value=0, type=int64_type),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=flag),
            rhs=MirOperand(kind="var", value=owned_slot),
        ))
