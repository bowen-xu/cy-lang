"""LLVM lowering helpers for heap-backed object and array lifetimes."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.mir.exception_abi import exception_state_slot
from cyc.mir.ir import MirOperand


class ObjectLifecycleCodegenMixin:
    """Codegen helpers for ``new``/``del`` over class objects and fixed arrays."""

    def _emit_new_object(self, instr) -> None:
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        class_name = meta.get("class_name")
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            raise TypeError(f"Unknown class for new: {class_name}")

        alloc = self._llvm_module.get_global("cy_alloc")
        raw = self._builder.call(alloc, [
            ll.Constant(self._int64, self._abi_sizeof(struct_type)),
            ll.Constant(self._int64, 1),
        ], name="new_raw")
        obj_ptr = self._builder.bitcast(raw, ll.PointerType(struct_type), name=instr.dest.name.strip("%"))
        copy_from = meta.get("copy_from")
        if copy_from is not None:
            source = self._get_operand(MirOperand(kind="var", value=copy_from))
            if hasattr(source.type, "pointee") and str(source.type.pointee) == str(struct_type):
                source = self._builder.load(source, name="new_obj_copy")
            source = self._coerce_value_to_type(source, struct_type)
            self._builder.store(source, obj_ptr)
            self._bind_mir_var(instr.dest, obj_ptr)
            return
        ctor = None if meta.get("skip_ctor") else self._func_cache.get(f"{class_name}____init__")
        if ctor is not None:
            args = [obj_ptr]
            for idx, arg_var in enumerate(meta.get("args", [])):
                arg = self._get_operand(MirOperand(kind="var", value=arg_var))
                if idx + 1 < len(ctor.function_type.args):
                    arg = self._coerce_value_to_type(arg, ctor.function_type.args[idx + 1])
                args.append(arg)
            self._append_constructor_exception_args(args, ctor, meta.get("ctor_exception"))
            self._builder.call(ctor, args)
        self._bind_mir_var(instr.dest, obj_ptr)

    def _emit_new_array(self, instr) -> None:
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        array_type = meta.get("array_type")
        llvm_array_type = self._llvm_type(array_type)
        alloc = self._llvm_module.get_global("cy_alloc")
        raw = self._builder.call(alloc, [
            ll.Constant(self._int64, self._abi_sizeof(llvm_array_type)),
            ll.Constant(self._int64, 1),
        ], name="new_array_raw")
        array_ptr = self._builder.bitcast(raw, ll.PointerType(llvm_array_type), name=instr.dest.name.strip("%"))
        self._initialize_array_storage(array_ptr, array_type, meta)
        self._bind_mir_var(instr.dest, array_ptr)

    def _emit_placement_array(self, instr) -> None:
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        array_type = meta.get("array_type")
        llvm_array_type = self._llvm_type(array_type)
        array_ptr = self._get_operand(instr.lhs)
        array_ptr = self._coerce_value_to_type(array_ptr, ll.PointerType(llvm_array_type))
        self._initialize_array_storage(array_ptr, array_type, meta)

    def _initialize_array_storage(self, array_ptr, array_type, meta: dict) -> None:
        llvm_array_type = self._llvm_type(array_type)
        self._builder.store(ll.Constant(llvm_array_type, None), array_ptr)
        self._emit_default_array_element_ctors(array_ptr, array_type, meta)
        for idx, value_var in enumerate(meta.get("values", [])):
            elem_ptr = self._builder.gep(
                array_ptr,
                [ll.Constant(self._int32, 0), ll.Constant(self._int32, idx)],
                name="new_array_elem",
            )
            value = self._get_operand(MirOperand(kind="var", value=value_var))
            if hasattr(value.type, "pointee") and str(value.type.pointee) == str(elem_ptr.type.pointee):
                value = self._builder.load(value, name="new_array_elem_value")
            value = self._coerce_value_to_type(value, elem_ptr.type.pointee)
            self._builder.store(value, elem_ptr)

    def _emit_delete_object(self, instr) -> None:
        obj = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        class_name = meta.get("class_name")
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            raise TypeError(f"Unknown class for del: {class_name}")

        obj = self._coerce_value_to_type(obj, ll.PointerType(struct_type))
        self._trap_if_null(obj, "null_del")
        dtor = self._func_cache.get(f"{class_name}____del__")
        if dtor is not None:
            self._builder.call(dtor, [obj])
        self._emit_dealloc(obj, "del_ptr")

    def _emit_delete_array(self, instr) -> None:
        array_ptr = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        llvm_array_type = self._llvm_type(meta.get("array_type"))
        array_ptr = self._coerce_value_to_type(array_ptr, ll.PointerType(llvm_array_type))
        self._trap_if_null(array_ptr, "null_del_array")
        self._emit_array_element_dtors(array_ptr, meta.get("array_type"), meta)
        self._emit_dealloc(array_ptr, "del_array_ptr")

    def _emit_array_ctor_cleanup(self, instr) -> None:
        array_ptr = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        llvm_array_type = self._llvm_type(meta.get("array_type"))
        array_ptr = self._coerce_value_to_type(array_ptr, ll.PointerType(llvm_array_type))
        self._emit_array_element_dtors_prefix(
            array_ptr,
            meta.get("elem_class_name"),
            int(meta.get("constructed_count", 0)),
        )
        if meta.get("owns_storage", True):
            self._emit_dealloc(array_ptr, "new_array_ctor_failed_ptr")

    def _emit_default_array_element_ctors(self, array_ptr, array_type, meta: dict) -> None:
        if meta.get("values") or meta.get("skip_elem_ctor"):
            return
        class_name = meta.get("elem_class_name")
        ctor = self._func_cache.get(f"{class_name}____init__") if class_name else None
        if ctor is None:
            return
        count = self._array_static_size(array_type)
        if count <= 0:
            return
        exception_meta = meta.get("elem_ctor_exception")
        after_ctors = None
        if exception_meta:
            after_ctors = self._builder.block.function.append_basic_block("new_array_ctor_done")
        for idx in range(count):
            elem_ptr = self._builder.gep(
                array_ptr,
                [ll.Constant(self._int32, 0), ll.Constant(self._int32, idx)],
                name="new_array_ctor_elem",
            )
            args = [elem_ptr]
            for arg_var in meta.get("elem_ctor_args", []):
                arg = self._get_operand(MirOperand(kind="var", value=arg_var))
                if len(args) < len(ctor.function_type.args):
                    arg = self._coerce_value_to_type(arg, ctor.function_type.args[len(args)])
                args.append(arg)
            self._append_constructor_exception_args(args, ctor, meta.get("elem_ctor_exception"))
            self._builder.call(ctor, args)
            if exception_meta:
                next_block = after_ctors if idx == count - 1 else self._builder.block.function.append_basic_block("new_array_ctor_next")
                self._emit_array_ctor_exception_edge(
                    array_ptr,
                    class_name,
                    constructed_count=idx,
                    exception_meta=exception_meta,
                    exception_block=after_ctors,
                    normal_block=next_block,
                )
        if after_ctors is not None:
            self._builder.position_at_end(after_ctors)

    def _emit_array_ctor_exception_edge(
        self,
        array_ptr,
        class_name: str,
        *,
        constructed_count: int,
        exception_meta: dict,
        exception_block,
        normal_block,
    ) -> None:
        flag_slot = exception_state_slot(exception_meta, "flag")
        if flag_slot is None:
            raise KeyError("explicit exception flag slot is missing")
        flag_ptr = self._get_operand(MirOperand(kind="var", value=flag_slot))
        flag = self._builder.load(flag_ptr, name="new_array_ctor_exc_flag")
        has_exception = self._builder.icmp_unsigned("!=", flag, ll.Constant(self._int64, 0), name="new_array_ctor_has_exc")
        cleanup_block = self._builder.block.function.append_basic_block("new_array_ctor_cleanup")
        self._builder.cbranch(has_exception, cleanup_block, normal_block)

        self._builder.position_at_end(cleanup_block)
        self._emit_array_element_dtors_prefix(array_ptr, class_name, constructed_count)
        if exception_meta.get("owns_storage", True):
            self._emit_dealloc(array_ptr, "new_array_ctor_failed_ptr")
        self._builder.branch(exception_block)
        self._builder.position_at_end(normal_block)

    def _emit_array_element_dtors(self, array_ptr, array_type, meta: dict) -> None:
        class_name = meta.get("elem_class_name")
        dtor = self._func_cache.get(f"{class_name}____del__") if class_name else None
        if dtor is None:
            return
        count = self._array_static_size(array_type)
        self._emit_array_element_dtors_prefix(array_ptr, class_name, count)

    def _emit_array_element_dtors_prefix(self, array_ptr, class_name: str | None, count: int) -> None:
        dtor = self._func_cache.get(f"{class_name}____del__") if class_name else None
        if dtor is None:
            return
        for idx in range(count - 1, -1, -1):
            elem_ptr = self._builder.gep(
                array_ptr,
                [ll.Constant(self._int32, 0), ll.Constant(self._int32, idx)],
                name="del_array_elem",
            )
            self._builder.call(dtor, [elem_ptr])

    def _array_static_size(self, array_type) -> int:
        size = getattr(array_type, "size", None)
        if hasattr(size, "value"):
            size = size.value
        if size == "..." or size is None:
            raise TypeError(f"Cannot lower array lifetime without concrete size: {array_type}")
        return int(size)

    def _emit_dealloc(self, ptr, name: str) -> None:
        dealloc = self._llvm_module.get_global("cy_dealloc")
        erased = self._builder.bitcast(ptr, ll.PointerType(self._int8), name=name)
        self._builder.call(dealloc, [erased])

    def _append_constructor_exception_args(self, args: list, ctor, meta: dict | None) -> None:
        if not meta:
            return
        if "state" not in meta or len(args) >= len(ctor.function_type.args):
            return
        value = self._get_operand(MirOperand(kind="var", value=meta["state"]))
        value = self._coerce_value_to_type(value, ctor.function_type.args[len(args)])
        args.append(value)
