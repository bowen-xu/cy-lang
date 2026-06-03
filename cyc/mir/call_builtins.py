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
        return None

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
        obj_var, _ = self._lower_expr(expr.args[0])
        if getattr(expr, 'resolved_func', None) is not None:
            len_method = expr.resolved_func
            self._emit_sequence_protocol_method_call(obj_var, len_method, [], v)
            return v, expr.resolved_type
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
        obj_var, _ = self._lower_expr(expr.args[0])
        if iter_method is None and self._is_list_iterator_type(expr.resolved_type):
            return self._lower_list_iter_call(expr, obj_var)
        if iter_method is None and self._is_array_iterator_type(expr.resolved_type):
            return self._lower_array_iter_call(expr)
        if iter_method is None and self._is_hash_iterator_type(expr.resolved_type):
            return self._lower_hash_iter_call(expr, obj_var)
        if iter_method is None and self._is_dict_view_iterator_type(expr.resolved_type):
            return self._lower_dict_view_iter_call(expr, obj_var)
        if iter_method is None:
            raise NotImplementedError("unresolved iter(...) protocol call")
        v = self._current_func.new_var("iter")
        v.type = expr.resolved_type
        self._emit_sequence_protocol_method_call(obj_var, iter_method, [], v)
        return v, expr.resolved_type

    def _lower_list_iter_call(self, expr: HirCall, obj_var):
        iterator_var = self._current_func.new_var("list_iter")
        iterator_var.type = self._list_iterator_storage_type(expr.resolved_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA,
            dest=iterator_var,
        ))

        list_slot = self._list_iterator_list_slot(iterator_var, expr.resolved_type)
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

        tuple_slot = self._tuple_iterator_tuple_slot(iterator_var, expr.resolved_type)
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

    def _lower_hash_iter_call(self, expr: HirCall, obj_var):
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

    def _lower_dict_view_iter_call(self, expr: HirCall, obj_var):
        iterator_var = self._current_func.new_var("dict_view_iter")
        iterator_var.type = self._dict_view_iterator_storage_type(expr.resolved_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA,
            dest=iterator_var,
        ))

        dict_slot = self._dict_view_iterator_dict_slot(iterator_var)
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
        return iterator_var, expr.resolved_type
