"""LLVM lowering helpers for heap-backed object and array lifetimes."""

from __future__ import annotations

from typing import cast

from cyc.codegen.callable_storage_meta import array_element_callable_storage_abi
from cyc.codegen.container_cleanup_contracts import OwnedArrayDestructorMetadata
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.object_codegen_host import ObjectLifecycleCodegenHost
from cyc.codegen.target_layout import target_storage_size
from cyc.codegen.value_codegen_contracts import (
    ir_value_type,
    optional_pointer_pointee,
)
from cyc.codegen.variant_codegen_contracts import VariantInstructionMetadata
from cyc.hir.nodes import HirArrayType, HirLiteral, HirType, HirUnresolvedType
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
)
from cyc.mir.eh import MirHeapDeleteInvokeTerminator
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["ObjectLifecycleCodegenMixin"]


def _instruction_metadata(instr: MirInstr) -> dict[str, object]:
    """Read structured metadata for an object lifecycle instruction."""

    if instr.rhs is None or not isinstance(instr.rhs.value, dict):
        return {}
    # MIR metadata is produced by lowering code and crosses an intentionally
    # untyped operand boundary; keep the narrowing local to this reader.
    return cast(dict[str, object], instr.rhs.value)


def _required_destination(instr: MirInstr) -> MirVar:
    """Return the required target of an object lifecycle instruction."""

    if instr.dest is None:
        raise TypeError("object lifecycle instruction requires a destination")
    return instr.dest


def _required_array_type(meta: dict[str, object]) -> HirArrayType:
    """Read the array type from fixed-array lifecycle metadata."""

    value = meta.get("array_type")
    if not isinstance(value, HirArrayType):
        raise TypeError("array lifecycle metadata requires an array type")
    return value


def _metadata_mir_vars(meta: dict[str, object], key: str) -> tuple[MirVar, ...]:
    """Read the MIR variable sequence from lifecycle metadata."""

    raw_values = meta.get(key, ())
    if not isinstance(raw_values, (list, tuple)):
        raise TypeError(f"object lifecycle metadata {key!r} requires MIR variables")
    values: tuple[object, ...] = tuple(
        cast(list[object] | tuple[object, ...], raw_values)
    )
    if not all(isinstance(value, MirVar) for value in values):
        raise TypeError(f"object lifecycle metadata {key!r} requires MIR variables")
    return cast(tuple[MirVar, ...], values)


def _required_hir_type(variable: MirVar) -> HirType:
    """Read the HIR type of a MIR variable required at lifecycle boundaries."""

    if not isinstance(variable.type, HirType):
        raise TypeError("object lifecycle MIR variable requires a HIR type")
    return variable.type


def _owned_array_metadata(
    meta: dict[str, object],
) -> OwnedArrayDestructorMetadata:
    """Narrow array metadata produced by a validated entry point into a cleanup contract."""

    return cast(OwnedArrayDestructorMetadata, cast(object, meta))


class ObjectLifecycleCodegenMixin:
    """Codegen helpers for ``new``/``del`` over class objects and fixed arrays."""

    def _emit_new_object(self: ObjectLifecycleCodegenHost, instr: MirInstr) -> None:
        meta = _instruction_metadata(instr)
        destination = _required_destination(instr)
        class_name = meta.get("class_name")
        if not isinstance(class_name, str):
            raise TypeError("new object metadata requires a class name")
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            raise TypeError(f"Unknown class for new: {class_name}")

        alloc = self._get_global("cy_alloc")
        raw = self._call(
            alloc,
            [
                target_storage_size(self, struct_type),
                self._const_i64(1),
            ],
            name="new_raw",
        )
        obj_ptr = self._bitcast(
            raw, self._ptr_to(struct_type), name=destination.name.strip("%")
        )
        copy_from = meta.get("copy_from")
        if copy_from is not None:
            source = self._get_operand(MirOperand(kind="var", value=copy_from))
            source_type = ir_value_type(source)
            if self._llvm_types_equivalent(
                optional_pointer_pointee(source_type), struct_type
            ):
                source = self._load(source, name="new_obj_copy")
            source = self._coerce_value_to_type(source, struct_type)
            cleanup = cast(ContainerCleanupHost, cast(object, self))
            class_hir_type = HirUnresolvedType(name=class_name)
            if cleanup._class_needs_owned_copy(class_hir_type):
                source_var = copy_from if isinstance(copy_from, MirVar) else None
                source = cleanup._retain_class_for_value_boundary(
                    source, class_hir_type, source_var
                )
            _ = self._store(source, obj_ptr)
            _ = self._bind_mir_var(destination, obj_ptr)
            return
        ctor = (
            None
            if meta.get("skip_ctor")
            else self._func_cache.get(f"{class_name}____init__")
        )
        if ctor is not None:
            args = [obj_ptr]
            for idx, arg_var in enumerate(_metadata_mir_vars(meta, "args")):
                arg = self._object_lifecycle_arg_value(arg_var)
                if idx + 1 < len(self._function_arg_types(ctor)):
                    arg = self._coerce_value_to_type(
                        arg, self._function_arg_types(ctor)[idx + 1]
                    )
                args.append(arg)
            _ = self._call(ctor, args)
        _ = self._bind_mir_var(destination, obj_ptr)

    def _emit_new_array(self: ObjectLifecycleCodegenHost, instr: MirInstr) -> None:
        meta = _instruction_metadata(instr)
        destination = _required_destination(instr)
        array_type = _required_array_type(meta)
        llvm_array_type = self._llvm_array_storage_type(
            array_type, _owned_array_metadata(meta)
        )
        alloc = self._get_global("cy_alloc")
        raw = self._call(
            alloc,
            [
                target_storage_size(self, llvm_array_type),
                self._const_i64(1),
            ],
            name="new_array_raw",
        )
        array_ptr = self._bitcast(
            raw, self._ptr_to(llvm_array_type), name=destination.name.strip("%")
        )
        self._initialize_array_storage(array_ptr, array_type, meta)
        _ = self._bind_mir_var(destination, array_ptr)

    def _emit_placement_array(
        self: ObjectLifecycleCodegenHost, instr: MirInstr
    ) -> None:
        meta = _instruction_metadata(instr)
        array_type = _required_array_type(meta)
        llvm_array_type = self._llvm_array_storage_type(
            array_type, _owned_array_metadata(meta)
        )
        array_ptr = self._get_operand(instr.lhs)
        array_ptr = self._coerce_value_to_type(array_ptr, self._ptr_to(llvm_array_type))
        self._initialize_array_storage(array_ptr, array_type, meta)

    def _initialize_array_storage(
        self: ObjectLifecycleCodegenHost,
        array_ptr: object,
        array_type: HirArrayType,
        meta: dict[str, object],
    ) -> None:
        llvm_array_type = self._llvm_array_storage_type(
            array_type, _owned_array_metadata(meta)
        )
        _ = self._store(self._null(llvm_array_type), array_ptr)
        self._emit_default_array_element_ctors(array_ptr, array_type, meta)
        elem_storage_abi = array_element_callable_storage_abi(
            array_type,
            cast(CallableStorageAbi | None, meta.get("callable_storage_abi")),
            classes=self._hir_class_map,
        )
        for idx, value_var in enumerate(_metadata_mir_vars(meta, "values")):
            elem_ptr = self._gep(
                array_ptr,
                [self._const_i32(0), self._const_i32(idx)],
                name="new_array_elem",
            )
            value = self._get_operand(MirOperand(kind="var", value=value_var))
            value_type = ir_value_type(value)
            elem_ptr_type = ir_value_type(elem_ptr)
            if self._llvm_types_equivalent(
                optional_pointer_pointee(value_type),
                optional_pointer_pointee(elem_ptr_type),
            ):
                value = self._load(value, name="new_array_elem_value")
            value = self._retain_value_for_container_boundary(
                value,
                _required_hir_type(value_var),
                value_var,
                callable_storage_abi=elem_storage_abi,
            )
            elem_type = optional_pointer_pointee(elem_ptr_type)
            if elem_type is None:
                raise TypeError("array element pointer lacks pointee metadata")
            value = self._coerce_value_to_type(value, elem_type)
            _ = self._store(value, elem_ptr)

    def _emit_delete_object(self: ObjectLifecycleCodegenHost, instr: MirInstr) -> None:
        obj = self._get_operand(instr.lhs)
        meta = _instruction_metadata(instr)
        if meta.get("may_unwind"):
            wrapper = self._heap_delete_wrapper(instr)
            args = self._heap_delete_arguments(instr, obj)
            _ = self._call(wrapper, args)
            return
        class_name = meta.get("class_name")
        if not isinstance(class_name, str):
            raise TypeError("delete object metadata requires a class name")
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            raise TypeError(f"Unknown class for del: {class_name}")

        obj = self._coerce_value_to_type(obj, self._ptr_to(struct_type))
        self._trap_if_null(obj, "null_del")
        cleanup = cast(ContainerCleanupHost, cast(object, self))
        dtor = cleanup._class_dtor_for_type(HirUnresolvedType(name=class_name))
        if dtor is not None:
            arg = self._coerce_value_to_type(obj, self._function_arg_types(dtor)[0])
            _ = self._call(dtor, [arg])
        self._emit_dealloc(obj, "del_ptr")

    def _emit_delete_array(self: ObjectLifecycleCodegenHost, instr: MirInstr) -> None:
        array_ptr = self._get_operand(instr.lhs)
        meta = _instruction_metadata(instr)
        if meta.get("may_unwind"):
            wrapper = self._heap_delete_wrapper(instr)
            args = self._heap_delete_arguments(instr, array_ptr)
            _ = self._call(wrapper, args)
            return
        array_type = _required_array_type(meta)
        llvm_array_type = self._llvm_array_storage_type(
            array_type, _owned_array_metadata(meta)
        )
        array_ptr = self._coerce_value_to_type(array_ptr, self._ptr_to(llvm_array_type))
        self._trap_if_null(array_ptr, "null_del_array")
        self._emit_array_element_dtors(array_ptr, array_type, meta)
        self._emit_dealloc(array_ptr, "del_array_ptr")

    def _heap_delete_wrapper(
        self: ObjectLifecycleCodegenHost, instr: MirInstr
    ) -> ContainerIRValueLike:
        """Destroy the object before freeing heap storage, freeing storage and rethrowing if destruction raises."""
        metadata = _instruction_metadata(instr)
        cleanup = cast(ContainerCleanupHost, cast(object, self))
        if instr.opcode == Opcode.DELETE_OBJECT:
            class_name = metadata.get("class_name")
            if not isinstance(class_name, str):
                raise TypeError("delete object metadata requires a class name")
            value_type: HirType = HirUnresolvedType(name=class_name)
            dtor = cleanup._class_dtor_for_type(value_type)
        elif instr.opcode == Opcode.DELETE_ARRAY:
            value_type = _required_array_type(metadata)
            dtor = cleanup._cleanup_fn_for_type(
                value_type,
                callable_storage_abi=_owned_array_metadata(metadata).get(
                    "callable_storage_abi"
                ),
            )
        else:
            raise TypeError("heap deletion requires a class or array opcode")
        index = 0
        name = "__cy_heap_delete_0"
        while name in self._func_cache or f"{name}_clear" in self._func_cache:
            index += 1
            name = f"__cy_heap_delete_{index}"
        pointer_type = self._ptr_to(self._int8)
        clear_slot = metadata.get("clear_slot")
        if clear_slot is not None and not isinstance(clear_slot, MirVar):
            raise TypeError("heap deletion slot must be an MIR variable")
        argument_types = [pointer_type] * (2 if clear_slot is not None else 1)
        wrapper = cleanup._create_function(name, self._void, argument_types)
        self._set_linkage(wrapper, "internal")
        self._func_cache[name] = wrapper
        saved = self._builder
        try:
            self._set_codegen_builder(
                self._ir_builder_at(self._append_basic_block(wrapper, "entry"))
            )
            pointer = self._function_args(wrapper)[0]
            self._trap_if_null(pointer, "null_del")
            # Each action is (normal dtor, active dtor, arg); dealloc and slot cleanup
            # lack resume-cleanup semantics and share one function. Object dtor is always first
            # and never appears in the resume-cleanup path.
            actions: list[
                tuple[
                    ContainerIRFunctionLike,
                    ContainerIRFunctionLike,
                    ContainerIRValueLike,
                ]
            ] = []
            if dtor is not None:
                arg = self._coerce_value_to_type(
                    pointer, self._function_arg_types(dtor)[0]
                )
                actions.append((dtor, dtor, arg))
            dealloc = cleanup._get_global("cy_dealloc")
            actions.append((dealloc, dealloc, pointer))
            if clear_slot is not None:
                clear = cleanup._create_function(
                    f"{name}_clear", self._void, [pointer_type]
                )
                self._set_linkage(clear, "internal")
                self._func_cache[clear.name] = clear
                wrapper_builder = self._builder
                try:
                    self._set_codegen_builder(
                        self._ir_builder_at(self._append_basic_block(clear, "entry"))
                    )
                    slot = self._bitcast(
                        self._function_args(clear)[0],
                        self._ptr_to(pointer_type),
                        name="deleted_ref_slot",
                    )
                    _ = self._store(self._null(pointer_type), slot)
                    _ = self._ret_void()
                finally:
                    self._set_codegen_builder(wrapper_builder)
                actions.append((clear, clear, self._function_args(wrapper)[1]))
            # Heap delete wrapper names omit cleanup mode; the body uses normal semantics.
            with cleanup._cleanup_unwind_mode(False):
                cleanup._emit_ordered_aggregate_dtors(wrapper, actions)
            _ = self._ret_void()
        finally:
            self._set_codegen_builder(saved)
        return wrapper

    def _heap_delete_arguments(
        self: ObjectLifecycleCodegenHost, instr: MirInstr, pointer: object
    ) -> list[ContainerIRValueLike]:
        """Pass the address to delete and optional source reference slot to the cleanup wrapper."""
        pointer_type = self._ptr_to(self._int8)
        arguments = [self._coerce_value_to_type(pointer, pointer_type)]
        slot = _instruction_metadata(instr).get("clear_slot")
        if slot is not None:
            if not isinstance(slot, MirVar):
                raise TypeError("heap deletion slot must be an MIR variable")
            address = self._get_operand(MirOperand(kind="var", value=slot))
            arguments.append(self._coerce_value_to_type(address, pointer_type))
        return arguments

    def _emit_heap_delete_invoke(
        self: ObjectLifecycleCodegenHost, terminator: MirHeapDeleteInvokeTerminator
    ) -> None:
        """Connect the heap delete wrapper to normal and exception MIR successors."""
        wrapper = self._heap_delete_wrapper(terminator.instruction)
        pointer = self._get_operand(terminator.instruction.lhs)
        args = self._heap_delete_arguments(terminator.instruction, pointer)
        _ = self._invoke(
            wrapper,
            args,
            self._block_cache[terminator.normal_label],
            self._block_cache[terminator.unwind_label],
        )

    def _emit_array_ctor_cleanup(
        self: ObjectLifecycleCodegenHost, instr: MirInstr
    ) -> None:
        array_ptr = self._get_operand(instr.lhs)
        meta = _instruction_metadata(instr)
        array_type = _required_array_type(meta)
        llvm_array_type = self._llvm_array_storage_type(
            array_type, _owned_array_metadata(meta)
        )
        array_ptr = self._coerce_value_to_type(array_ptr, self._ptr_to(llvm_array_type))
        constructed_count = meta.get("constructed_count", 0)
        if not isinstance(constructed_count, int):
            raise TypeError("array cleanup metadata requires an integer count")
        self._emit_array_element_dtors_prefix(
            array_ptr,
            array_type,
            constructed_count,
            _owned_array_metadata(meta),
        )
        if meta.get("owns_storage", True):
            self._emit_dealloc(array_ptr, "new_array_ctor_failed_ptr")

    def _emit_default_array_element_ctors(
        self: ObjectLifecycleCodegenHost,
        array_ptr: object,
        array_type: HirArrayType,
        meta: dict[str, object],
    ) -> None:
        if meta.get("values") or meta.get("skip_elem_ctor"):
            return
        class_name = meta.get("elem_class_name")
        ctor = self._func_cache.get(f"{class_name}____init__") if class_name else None
        if ctor is None:
            return
        count = self._array_static_size(array_type)
        if count <= 0:
            return
        for idx in range(count):
            elem_ptr = self._gep(
                array_ptr,
                [self._const_i32(0), self._const_i32(idx)],
                name="new_array_ctor_elem",
            )
            args = [elem_ptr]
            for arg_var in _metadata_mir_vars(meta, "elem_ctor_args"):
                arg = self._object_lifecycle_arg_value(arg_var)
                if len(args) < len(self._function_arg_types(ctor)):
                    arg = self._coerce_value_to_type(
                        arg, self._function_arg_types(ctor)[len(args)]
                    )
                args.append(arg)
            _ = self._call(ctor, args)

    def _object_lifecycle_arg_value(
        self: ObjectLifecycleCodegenHost, arg_var: MirVar
    ) -> ContainerIRValueLike:
        value = self._get_operand(MirOperand(kind="var", value=arg_var))
        return self._retain_value_for_container_boundary(
            value, _required_hir_type(arg_var), arg_var
        )

    def _emit_array_element_dtors(
        self: ObjectLifecycleCodegenHost,
        array_ptr: object,
        array_type: HirArrayType,
        meta: dict[str, object],
    ) -> None:
        if not self._array_element_needs_cleanup(array_type):
            return
        count = self._array_static_size(array_type)
        self._emit_array_element_dtors_prefix(
            array_ptr,
            array_type,
            count,
            _owned_array_metadata(meta),
        )

    def _emit_array_element_dtors_prefix(
        self: ObjectLifecycleCodegenHost,
        array_ptr: object,
        hir_type: HirArrayType,
        constructed_count: int,
        metadata: OwnedArrayDestructorMetadata
        | VariantInstructionMetadata
        | None = None,
    ) -> None:
        if not self._array_element_needs_cleanup(hir_type):
            return
        metadata = metadata or {}
        elem_storage_abi = array_element_callable_storage_abi(
            hir_type,
            metadata.get("callable_storage_abi"),
            classes=self._hir_class_map,
        )
        for idx in range(constructed_count - 1, -1, -1):
            elem_ptr = self._gep(
                array_ptr,
                [self._const_i32(0), self._const_i32(idx)],
                name="del_array_elem",
            )
            self._emit_owned_value_cleanup_from_ptr(
                elem_ptr,
                hir_type.inner,
                callable_storage_abi=elem_storage_abi,
            )

    def _array_element_needs_cleanup(
        self: ObjectLifecycleCodegenHost, array_type: HirArrayType
    ) -> bool:
        return self._variant_member_type_needs_cleanup(array_type.inner)

    def _array_static_size(
        self: ObjectLifecycleCodegenHost, hir_type: HirArrayType
    ) -> int:
        size = hir_type.size
        if isinstance(size, HirLiteral):
            size = size.value
        if size == "..." or size is None:
            raise TypeError(
                f"Cannot lower array lifetime without concrete size: {hir_type}"
            )
        if isinstance(size, int):
            return size
        if isinstance(size, str):
            return int(size)
        raise TypeError(f"array size must be an integer literal: {size!r}")

    def _llvm_array_storage_type(
        self: ObjectLifecycleCodegenHost,
        hir_type: HirArrayType,
        metadata: OwnedArrayDestructorMetadata,
    ) -> object:
        storage_abi = metadata.get(
            "callable_storage_abi"
        ) or clean_callable_storage_abi_for_type(
            hir_type,
            classes=self._hir_class_map,
        )
        if storage_abi is not None:
            return self._llvm_type_for_callable_storage_abi(hir_type, storage_abi)
        return self._llvm_type(hir_type)

    def _emit_dealloc(self: ObjectLifecycleCodegenHost, ptr: object, name: str) -> None:
        dealloc = self._get_global("cy_dealloc")
        erased = self._bitcast(ptr, self._ptr_to(self._int8), name=name)
        _ = self._call(dealloc, [erased])
