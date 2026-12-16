"""MIR lowering for built-in call expressions."""

from __future__ import annotations

from typing import cast

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirPrimitiveType,
    HirRefType,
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
        if isinstance(expr.resolved_func, HirFunction):
            receiver = expr.cref_protocol_receiver or expr.args[0]
            obj_var, _ = self._lower_expr(receiver)
            len_method = expr.resolved_func
            self._emit_sequence_protocol_method_call(obj_var, len_method, [], v)
            return v, expr.resolved_type
        raise NotImplementedError(f"len lowering not implemented for {arg_type}")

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
        receiver = expr.cref_protocol_receiver or expr.args[0]
        obj_var, _ = self._lower_expr(receiver)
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
