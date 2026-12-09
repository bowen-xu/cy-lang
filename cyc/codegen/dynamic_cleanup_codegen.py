"""为 MIR 动态 cleanup stack 与堆临时对象指令生成 LLVM IR。"""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.target_layout import target_storage_size
from cyc.eh_abi import (
    EH_CLEANUP_STACK_DEACTIVATE_SYMBOL,
    EH_CLEANUP_STACK_INIT_SYMBOL,
    EH_CLEANUP_STACK_MARK_SYMBOL,
    EH_CLEANUP_STACK_PUSH_SYMBOL,
    EH_CLEANUP_STACK_WORDS,
)
from cyc.hir.nodes import HirArrayType, HirType, HirUnresolvedType
from cyc.mir.dynamic_cleanup import DynamicCleanupPushPayload
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["DynamicCleanupCodegenMixin"]


class DynamicCleanupCodegenMixin:
    """生成动态 cleanup stack 的初始化、mark、push、deactivate 与堆临时对象管理 IR。"""

    def _emit_cleanup_stack_init(
        self: ContainerCleanupHost,
        instr: MirInstr,
    ) -> None:
        """在函数入口栈上分配并初始化 ``cy_cleanup_stack`` 缓冲。"""

        if instr.dest is None:
            raise TypeError("CLEANUP_STACK_INIT requires destination variable")
        i8_ptr = self._ptr_to(self._int8)
        stack_storage_type = self._array_type(self._int64, EH_CLEANUP_STACK_WORDS)
        raw_slot = self._alloca(stack_storage_type, name="dynamic_cleanup_stack_buf")
        stack_ptr = self._coerce_value_to_type(raw_slot, i8_ptr)
        _ = self._call(self._get_global(EH_CLEANUP_STACK_INIT_SYMBOL), [stack_ptr])
        _ = self._bind_mir_var(instr.dest, stack_ptr)

    def _emit_cleanup_stack_mark(
        self: ContainerCleanupHost,
        instr: MirInstr,
    ) -> None:
        """读取当前 ``cy_cleanup_stack`` 水位并绑定到目标变量。"""

        if instr.dest is None or instr.lhs is None:
            raise TypeError("CLEANUP_STACK_MARK requires stack operand and destination")
        stack_ptr = self._coerce_value_to_type(
            self._get_operand(instr.lhs), self._ptr_to(self._int8)
        )
        mark = self._call(
            self._get_global(EH_CLEANUP_STACK_MARK_SYMBOL),
            [stack_ptr],
            name="cleanup_mark",
        )
        _ = self._bind_mir_var(instr.dest, mark)

    def _iterator_or_view_slot_dtor(
        self: ContainerCleanupHost,
        payload: DynamicCleanupPushPayload,
    ) -> ContainerIRFunctionLike | None:
        """为动态栈上的 iterator 或 dict_view 槽生成缓存的 ``void(i8*)`` 释放包装器。"""

        if payload.hir_type is None:
            return None
        suffix = self._cleanup_variant_suffix()
        key = f"{payload.kind}:{payload.hir_type!r}:{payload.callable_storage_abi!r}:{suffix}"
        fn_name = f"__cy_dyn_{payload.kind}_dtor_{abi_identity_hash(key):016x}{suffix}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(fn_name, self._void, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper
        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            raw_arg = self._function_args(wrapper)[0]
            raw_arg.name = "slot_raw"
            synthetic_var = MirVar(name="%dyn_iter_slot", type=payload.hir_type)
            _ = self._bind_mir_var(synthetic_var, raw_arg)
            metadata: dict[str, object] = {"type": payload.hir_type}
            if payload.callable_storage_abi is not None:
                metadata["callable_storage_abi"] = payload.callable_storage_abi
            opcode = (
                Opcode.ITERATOR_FREE
                if payload.kind == "iterator"
                else Opcode.DICT_VIEW_FREE
            )
            synthetic_instr = MirInstr(
                opcode=opcode,
                lhs=MirOperand(kind="var", value=synthetic_var),
                rhs=MirOperand(kind="const", value=metadata),
            )
            if payload.kind == "iterator":
                self._emit_iterator_free(synthetic_instr)
            else:
                self._emit_dict_view_free(synthetic_instr)
            if not self._block_is_terminated():
                _ = self._ret_void()
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _resolve_dynamic_cleanup_dtor_pair(
        self: ContainerCleanupHost,
        payload: DynamicCleanupPushPayload,
    ) -> tuple[ContainerIRFunctionLike | None, ContainerIRFunctionLike | None]:
        """解析动态注册项的普通模式与活动异常模式析构函数对。"""

        if payload.kind == "type_object_owned_result":
            dtor = self._get_global("cy_type_object_owned_result_destroy")
            return dtor, dtor
        if payload.kind == "iterator" and self._is_heap_iterator_type(payload.hir_type):
            assert payload.hir_type is not None
            iter_type = payload.hir_type
            normal = self._iterator_dtor_for_type(
                iter_type,
                callable_storage_abi=payload.callable_storage_abi,
            )
            active = self._active_cleanup_variant(
                lambda: self._iterator_dtor_for_type(
                    iter_type,
                    callable_storage_abi=payload.callable_storage_abi,
                )
            )
            return normal, active
        if payload.kind in {"iterator", "dict_view"}:
            normal = self._iterator_or_view_slot_dtor(payload)
            active = self._active_cleanup_variant(
                lambda: self._iterator_or_view_slot_dtor(payload)
            )
            return normal, active
        hir_type = payload.hir_type
        if hir_type is None and payload.class_name is not None:
            hir_type = HirUnresolvedType(name=payload.class_name)
        if hir_type is None:
            return None, None
        if (
            payload.kind == "array"
            and payload.guarded_elements
            and isinstance(hir_type, HirArrayType)
        ):
            normal = self._array_owned_dtor_for_type(
                hir_type,
                callable_storage_abi=payload.callable_storage_abi,
                guarded_elements=True,
            )
            active = self._active_cleanup_variant(
                lambda: self._array_owned_dtor_for_type(
                    hir_type,
                    callable_storage_abi=payload.callable_storage_abi,
                    guarded_elements=True,
                )
            )
            return normal, active
        if payload.kind == "class" and payload.guarded_fields:
            normal = self._class_guarded_fields_dtor_for_type(hir_type)
            active = self._active_cleanup_variant(
                lambda: self._class_guarded_fields_dtor_for_type(hir_type)
            )
            return normal, active
        normal_dtor = self._cleanup_fn_for_type(
            hir_type,
            callable_abi=payload.callable_abi,
            callable_storage_abi=payload.callable_storage_abi,
            tuple_elem_callable_abis=payload.tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=payload.tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=payload.tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=payload.tuple_elem_dict_value_callable_abis,
        )
        active_dtor = self._active_cleanup_variant(
            lambda: self._cleanup_fn_for_type(
                hir_type,
                callable_abi=payload.callable_abi,
                callable_storage_abi=payload.callable_storage_abi,
                tuple_elem_callable_abis=payload.tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=payload.tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=payload.tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=payload.tuple_elem_dict_value_callable_abis,
            )
        )
        return normal_dtor, active_dtor

    def _emit_cleanup_stack_push(
        self: ContainerCleanupHost,
        instr: MirInstr,
    ) -> None:
        """将一个运行期 owner 注册到 ``cy_cleanup_stack`` 并返回其 slot ID。"""

        if instr.lhs is None or instr.rhs is None:
            raise TypeError("CLEANUP_STACK_PUSH requires stack and push payload")
        payload = instr.rhs.value
        if not isinstance(payload, DynamicCleanupPushPayload):
            raise TypeError("CLEANUP_STACK_PUSH payload must be DynamicCleanupPushPayload")
        i8_ptr = self._ptr_to(self._int8)
        dtor_ptr_type = self._ptr_to(self._fn_type(self._void, [i8_ptr]))
        stack_ptr = self._coerce_value_to_type(self._get_operand(instr.lhs), i8_ptr)
        obj_ptr = self._coerce_value_to_type(
            self._get_operand(MirOperand(kind="var", value=payload.ptr_var)), i8_ptr
        )
        normal_dtor, active_dtor = self._resolve_dynamic_cleanup_dtor_pair(payload)
        normal_ptr: ContainerIRValueLike = (
            self._coerce_value_to_type(normal_dtor, dtor_ptr_type)
            if normal_dtor is not None
            else self._null(dtor_ptr_type)
        )
        active_ptr: ContainerIRValueLike = (
            self._coerce_value_to_type(active_dtor, dtor_ptr_type)
            if active_dtor is not None
            else self._null(dtor_ptr_type)
        )
        slot_id = self._call(
            self._get_global(EH_CLEANUP_STACK_PUSH_SYMBOL),
            [
                stack_ptr,
                obj_ptr,
                normal_ptr,
                active_ptr,
                self._const_i64(1 if payload.owns_heap else 0),
            ],
            name="cleanup_slot_id",
        )
        if instr.dest is not None:
            _ = self._bind_mir_var(instr.dest, slot_id)

    def _emit_cleanup_stack_deactivate(
        self: ContainerCleanupHost,
        instr: MirInstr,
    ) -> None:
        """撤销动态 cleanup 槽的所有权并将保存该槽 ID 的栈变量置为 -1。"""

        if instr.lhs is None or instr.rhs is None:
            raise TypeError("CLEANUP_STACK_DEACTIVATE requires stack and slot_id ptr")
        i8_ptr = self._ptr_to(self._int8)
        i64_ptr = self._ptr_to(self._int64)
        stack_ptr = self._coerce_value_to_type(self._get_operand(instr.lhs), i8_ptr)
        slot_id_ptr = self._coerce_value_to_type(self._get_operand(instr.rhs), i64_ptr)
        slot_id = self._load(slot_id_ptr, name="deactivate_slot_id")
        _ = self._store(self._const_i64(-1), slot_id_ptr)
        _ = self._call(
            self._get_global(EH_CLEANUP_STACK_DEACTIVATE_SYMBOL),
            [stack_ptr, slot_id],
        )

    def _emit_heap_alloc_temp(
        self: ContainerCleanupHost,
        instr: MirInstr,
    ) -> None:
        """为循环/短路临时对象在堆上分配稳定地址的原始存储。"""

        if instr.dest is None or instr.rhs is None:
            raise TypeError("HEAP_ALLOC_TEMP requires destination and HIR type")
        hir_type = instr.rhs.value
        if not isinstance(hir_type, HirType):
            raise TypeError("HEAP_ALLOC_TEMP metadata must be a resolved HirType")
        struct_type = self._llvm_type(hir_type)
        size = target_storage_size(self, struct_type)
        raw = self._call(
            self._get_global("cy_alloc"),
            [size, self._const_i64(1)],
            name="heap_temp_raw",
        )
        typed_ptr = self._bitcast(raw, self._ptr_to(struct_type), name="heap_temp")
        _ = self._bind_mir_var(instr.dest, typed_ptr)

    def _emit_heap_dealloc_temp(
        self: ContainerCleanupHost,
        instr: MirInstr,
    ) -> None:
        """在堆临时对象构造失败回滚路径上释放尚未构造完成的原始内存。"""

        if instr.lhs is None:
            raise TypeError("HEAP_DEALLOC_TEMP requires pointer operand")
        raw = self._coerce_value_to_type(
            self._get_operand(instr.lhs), self._ptr_to(self._int8)
        )
        _ = self._call(self._get_global("cy_dealloc"), [raw])
