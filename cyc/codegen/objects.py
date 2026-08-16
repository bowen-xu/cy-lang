"""LLVM lowering helpers for heap-backed object and array lifetimes."""

from __future__ import annotations

from cyc.codegen.callable_storage_meta import array_element_callable_storage_abi
from cyc.codegen.container_cleanup_contracts import OwnedArrayDestructorMetadata
from cyc.codegen.value_codegen_contracts import (
    ir_value_type,
    optional_pointer_pointee,
)
from cyc.codegen.variant_codegen_contracts import VariantInstructionMetadata
from cyc.hir.nodes import HirArrayType, HirLiteral
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = ["ObjectLifecycleCodegenMixin"]


class ObjectLifecycleCodegenMixin:
    """Codegen helpers for ``new``/``del`` over class objects and fixed arrays."""

    def _emit_new_object(self, instr: MirInstr) -> None:
        meta = (
            instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        )
        class_name = meta.get("class_name")
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            raise TypeError(f"Unknown class for new: {class_name}")

        alloc = self._get_global("cy_alloc")
        raw = self._call(
            alloc,
            [
                self._const_i64(self._abi_sizeof(struct_type)),
                self._const_i64(1),
            ],
            name="new_raw",
        )
        obj_ptr = self._bitcast(
            raw, self._ptr_to(struct_type), name=instr.dest.name.strip("%")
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
            self._store(source, obj_ptr)
            self._bind_mir_var(instr.dest, obj_ptr)
            return
        ctor = (
            None
            if meta.get("skip_ctor")
            else self._func_cache.get(f"{class_name}____init__")
        )
        if ctor is not None:
            args = [obj_ptr]
            for idx, arg_var in enumerate(meta.get("args", [])):
                arg = self._object_lifecycle_arg_value(arg_var)
                if idx + 1 < len(self._function_arg_types(ctor)):
                    arg = self._coerce_value_to_type(
                        arg, self._function_arg_types(ctor)[idx + 1]
                    )
                args.append(arg)
            self._call(ctor, args)
        self._bind_mir_var(instr.dest, obj_ptr)

    def _emit_new_array(self, instr: MirInstr) -> None:
        meta = (
            instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        )
        array_type = meta.get("array_type")
        llvm_array_type = self._llvm_array_storage_type(array_type, meta)
        alloc = self._get_global("cy_alloc")
        raw = self._call(
            alloc,
            [
                self._const_i64(self._abi_sizeof(llvm_array_type)),
                self._const_i64(1),
            ],
            name="new_array_raw",
        )
        array_ptr = self._bitcast(
            raw, self._ptr_to(llvm_array_type), name=instr.dest.name.strip("%")
        )
        self._initialize_array_storage(array_ptr, array_type, meta)
        self._bind_mir_var(instr.dest, array_ptr)

    def _emit_placement_array(self, instr: MirInstr) -> None:
        meta = (
            instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        )
        array_type = meta.get("array_type")
        llvm_array_type = self._llvm_array_storage_type(array_type, meta)
        array_ptr = self._get_operand(instr.lhs)
        array_ptr = self._coerce_value_to_type(array_ptr, self._ptr_to(llvm_array_type))
        self._initialize_array_storage(array_ptr, array_type, meta)

    def _initialize_array_storage(
        self,
        array_ptr: object,
        array_type: HirArrayType,
        meta: dict[str, object],
    ) -> None:
        llvm_array_type = self._llvm_array_storage_type(array_type, meta)
        self._store(self._null(llvm_array_type), array_ptr)
        self._emit_default_array_element_ctors(array_ptr, array_type, meta)
        elem_storage_abi = array_element_callable_storage_abi(
            array_type, meta.get("callable_storage_abi")
        )
        for idx, value_var in enumerate(meta.get("values", [])):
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
                value_var.type,
                value_var,
                callable_storage_abi=elem_storage_abi,
            )
            elem_type = optional_pointer_pointee(elem_ptr_type)
            if elem_type is None:
                raise TypeError("array element pointer lacks pointee metadata")
            value = self._coerce_value_to_type(value, elem_type)
            self._store(value, elem_ptr)

    def _emit_delete_object(self, instr: MirInstr) -> None:
        obj = self._get_operand(instr.lhs)
        meta = (
            instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        )
        class_name = meta.get("class_name")
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            raise TypeError(f"Unknown class for del: {class_name}")

        obj = self._coerce_value_to_type(obj, self._ptr_to(struct_type))
        self._trap_if_null(obj, "null_del")
        dtor = self._class_destructor_function(class_name)
        if dtor is not None:
            self._call(dtor, [obj])
        self._emit_dealloc(obj, "del_ptr")

    def _emit_delete_array(self, instr: MirInstr) -> None:
        array_ptr = self._get_operand(instr.lhs)
        meta = (
            instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        )
        llvm_array_type = self._llvm_array_storage_type(meta.get("array_type"), meta)
        array_ptr = self._coerce_value_to_type(array_ptr, self._ptr_to(llvm_array_type))
        self._trap_if_null(array_ptr, "null_del_array")
        self._emit_array_element_dtors(array_ptr, meta.get("array_type"), meta)
        self._emit_dealloc(array_ptr, "del_array_ptr")

    def _emit_array_ctor_cleanup(self, instr: MirInstr) -> None:
        array_ptr = self._get_operand(instr.lhs)
        meta = (
            instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        )
        array_type = meta.get("array_type")
        llvm_array_type = self._llvm_array_storage_type(meta.get("array_type"), meta)
        array_ptr = self._coerce_value_to_type(array_ptr, self._ptr_to(llvm_array_type))
        self._emit_array_element_dtors_prefix(
            array_ptr,
            array_type,
            int(meta.get("constructed_count", 0)),
            meta,
        )
        if meta.get("owns_storage", True):
            self._emit_dealloc(array_ptr, "new_array_ctor_failed_ptr")

    def _emit_default_array_element_ctors(
        self,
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
            for arg_var in meta.get("elem_ctor_args", []):
                arg = self._object_lifecycle_arg_value(arg_var)
                if len(args) < len(self._function_arg_types(ctor)):
                    arg = self._coerce_value_to_type(
                        arg, self._function_arg_types(ctor)[len(args)]
                    )
                args.append(arg)
            self._call(ctor, args)

    def _object_lifecycle_arg_value(self, arg_var: MirVar) -> object:
        value = self._get_operand(MirOperand(kind="var", value=arg_var))
        return self._retain_value_for_container_boundary(value, arg_var.type, arg_var)

    def _emit_array_element_dtors(
        self,
        array_ptr: object,
        array_type: HirArrayType,
        meta: dict[str, object],
    ) -> None:
        if not self._array_element_needs_cleanup(array_type):
            return
        count = self._array_static_size(array_type)
        self._emit_array_element_dtors_prefix(array_ptr, array_type, count, meta)

    def _emit_array_element_dtors_prefix(
        self,
        array_ptr: object,
        hir_type: HirArrayType,
        constructed_count: int,
        metadata: OwnedArrayDestructorMetadata | VariantInstructionMetadata | None = None,
    ) -> None:
        if not self._array_element_needs_cleanup(hir_type):
            return
        metadata = metadata or {}
        elem_storage_abi = array_element_callable_storage_abi(
            hir_type, metadata.get("callable_storage_abi")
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

    def _array_element_needs_cleanup(self, array_type: HirArrayType) -> bool:
        return self._variant_member_type_needs_cleanup(array_type.inner)

    def _array_static_size(self, hir_type: HirArrayType) -> int:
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
        self,
        hir_type: HirArrayType,
        metadata: OwnedArrayDestructorMetadata,
    ) -> object:
        storage_abi = metadata.get(
            "callable_storage_abi"
        ) or clean_callable_storage_abi_for_type(hir_type)
        if storage_abi is not None:
            return self._llvm_type_for_callable_storage_abi(hir_type, storage_abi)
        return self._llvm_type(hir_type)

    def _emit_dealloc(self, ptr: object, name: str) -> None:
        dealloc = self._get_global("cy_dealloc")
        erased = self._bitcast(ptr, self._ptr_to(self._int8), name=name)
        self._call(dealloc, [erased])
