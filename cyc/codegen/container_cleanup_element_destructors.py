"""Generate destructor loops for list elements and dict values."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from cyc.codegen.class_value_copy import class_has_unhandled_custom_assign
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    ir_value_type,
)
from cyc.hir.nodes import (
    HirCrefType,
    HirFunction,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirUrefType,
    HirVrefType,
)
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerCleanupElementDestructorsMixin"]


class ContainerCleanupElementDestructorsMixin:
    """Generate reverse-order destructor loops and class value destructor wrappers."""

    def _emit_indexed_cleanup_loop(
        self: ContainerCleanupHost,
        length: object,
        get_raw_ptr: Callable[[ContainerIRValueLike], ContainerIRValueLike],
        dtor: ContainerIRFunctionLike,
        elem_type: object,
        name: str,
        release_storage: Callable[[bool], None],
        *,
        active_dtor: ContainerIRFunctionLike,
        may_unwind: bool,
        check_initialized: Callable[[ContainerIRValueLike], ContainerIRValueLike]
        | None = None,
    ) -> None:
        """Generate control flow to invoke the destructor per element in reverse index order.

        All element destructors handle exceptions at their own exits, so the loop invokes each element's destructor directly in order.
        """

        _ = (release_storage, active_dtor, may_unwind)
        current_func = self._current_function()
        cond_block = self._append_basic_block(current_func, f"{name}_cond")
        body_block = self._append_basic_block(current_func, f"{name}_body")
        done_block = self._append_basic_block(current_func, f"{name}_done")
        idx_slot = self._alloca(self._int64, name=f"{name}_idx")
        _ = self._store(length, idx_slot)
        _ = self._branch(cond_block)

        self._position_at_end(cond_block)
        idx = self._load(idx_slot, name=f"{name}_idx_value")
        has_next = self._icmp_unsigned(
            ">", idx, self._const_i64(0), name=f"{name}_has_next"
        )
        _ = self._cbranch(has_next, body_block, done_block)

        self._position_at_end(body_block)
        next_idx = self._sub(idx, self._const_i64(1), name=f"{name}_next_idx")
        _ = self._store(next_idx, idx_slot)
        if check_initialized is not None:
            run_block = self._append_basic_block(current_func, f"{name}_run")
            is_init = check_initialized(next_idx)
            _ = self._cbranch(is_init, run_block, cond_block)
            self._position_at_end(run_block)
        raw = get_raw_ptr(next_idx)
        elem_ptr = self._bitcast(raw, self._ptr_to(elem_type), name=f"{name}_elem")
        dtor_arg_type = self._function_arg_types(dtor)[0]
        dtor_arg = raw if dtor_arg_type == self._ptr_to(self._int8) else elem_ptr
        if ir_value_type(dtor_arg) != dtor_arg_type:
            dtor_arg = self._coerce_value_to_type(dtor_arg, dtor_arg_type)
        self._call_cleanup(dtor, [dtor_arg])
        _ = self._branch(cond_block)
        self._position_at_end(done_block)

    def _class_dtor_for_type(
        self: ContainerCleanupHost,
        hir_type: HirType,
    ) -> ContainerIRFunctionLike | None:
        """Return the destructor for a current or external module class value."""

        # References and vref only borrow targets; unwrapping type names must not grant destruction ownership.
        if isinstance(hir_type, (HirRefType, HirCrefType, HirUrefType, HirVrefType)):
            return None
        class_name = self._type_name(hir_type)
        if class_name is None:
            return None
        if class_name in self._external_dependency_value_type_origins:
            own_destructor = self._external_dependency_class_destructor_function(
                class_name, hir_type
            )
        else:
            own_destructor = self._class_destructor_function(class_name)
        declaration = self._hir_class_map.get(class_name)
        if declaration is None:
            return own_destructor
        field_names = self._ordered_class_field_names(declaration)
        field_types = self._ordered_class_field_types(declaration)
        if class_has_unhandled_custom_assign(
            self, HirUnresolvedType(name=class_name), set()
        ):
            # Keep the skip-field-cleanup safety boundary only for custom __assign__ methods that cannot be auto-invoked (e.g., multi-parameter).
            return own_destructor
        if all(
            typ is None
            or isinstance(
                typ,
                (HirPrimitiveType, HirRefType, HirCrefType, HirUrefType, HirVrefType),
            )
            for typ in field_types
        ):
            return own_destructor

        # Cache the function stub first so recursive fields such as list[same class] reference the same wrapper.
        name = (
            f"__cy_class_dtor_{abi_identity_hash(class_name):016x}"
            + self._cleanup_variant_suffix()
        )
        existing = self._func_cache.get(name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        class_pointer_type = self._ptr_to(self._llvm_type(hir_type))
        wrapper = self._create_function(name, self._void, [class_pointer_type])
        self._set_linkage(wrapper, "internal")
        self._func_cache[name] = wrapper
        saved_builder = self._builder
        try:
            self._set_codegen_builder(
                self._ir_builder_at(self._append_basic_block(wrapper, "entry"))
            )
            pointer = self._function_args(wrapper)[0]
            actions: list[
                tuple[
                    ContainerIRFunctionLike,
                    ContainerIRFunctionLike,
                    ContainerIRValueLike,
                ]
            ] = []
            if own_destructor is not None:
                arg = self._coerce_value_to_type(
                    pointer, self._function_arg_types(own_destructor)[0]
                )
                # User __del__ has no continuation cleanup logic, so normal and active modes share the same function.
                actions.append((own_destructor, own_destructor, arg))
            fields = list(zip(field_names, field_types, strict=True))
            for index in range(len(fields) - 1, -1, -1):
                field_name, field_type = fields[index]
                if field_type is None:
                    continue
                metadata = self._class_field_callable_storage_metadata(
                    declaration, field_name
                )

                def field_dtor(
                    field_name: str = field_name,
                    field_type: HirType = field_type,
                    metadata: ClassCallableFieldStorageMetadata | None = metadata,
                ) -> ContainerIRFunctionLike | None:
                    return self._cleanup_fn_for_type(
                        field_type,
                        callable_storage_abi=(
                            metadata.field_storage_abis.get(field_name)
                            if metadata is not None
                            else None
                        ),
                        callable_abi=(
                            "clean"
                            if metadata is not None
                            and field_name in metadata.clean_field_names
                            else None
                        ),
                        tuple_elem_callable_abis=(
                            metadata.tuple_field_abis.get(field_name)
                            if metadata is not None
                            else None
                        ),
                    )

                child = field_dtor()
                if child is None:
                    continue
                active_child = self._active_cleanup_variant(field_dtor) or child
                field_pointer = self._gep(
                    pointer,
                    [self._const_i32(0), self._const_i32(index)],
                    name=f"class_cleanup_field_{index}",
                )
                arg = self._coerce_value_to_type(
                    field_pointer, self._function_arg_types(child)[0]
                )
                actions.append((child, active_child, arg))
            self._emit_ordered_aggregate_dtors(wrapper, actions)
            if not self._block_is_terminated():
                _ = self._ret_void()
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _class_guarded_fields_dtor_for_type(
        self: ContainerCleanupHost,
        hir_type: HirType,
    ) -> ContainerIRFunctionLike | None:
        """Return a destructor wrapper that cleans up a local class instance using a per-field initialization bitmap."""

        if isinstance(hir_type, (HirRefType, HirCrefType, HirUrefType, HirVrefType)):
            return None
        class_name = self._type_name(hir_type)
        if class_name is None:
            return None
        declaration = self._hir_class_map.get(class_name)
        if declaration is None:
            return self._class_dtor_for_type(hir_type)
        field_names = self._ordered_class_field_names(declaration)
        field_types = self._ordered_class_field_types(declaration)
        field_count = len(field_names)
        if field_count <= 0:
            return self._class_dtor_for_type(hir_type)
        if class_name in self._external_dependency_value_type_origins:
            own_destructor = self._external_dependency_class_destructor_function(
                class_name, hir_type
            )
        else:
            own_destructor = self._class_destructor_function(class_name)
        name = (
            f"__cy_class_dtor_{abi_identity_hash(class_name):016x}_guarded_fields"
            + self._cleanup_variant_suffix()
        )
        existing = self._func_cache.get(name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(name, self._void, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[name] = wrapper
        saved_builder = self._builder
        try:
            self._set_codegen_builder(
                self._ir_builder_at(self._append_basic_block(wrapper, "entry"))
            )
            raw = self._function_args(wrapper)[0]
            pair_type = self._struct_type([i8_ptr, i8_ptr])
            desc_ptr = self._bitcast(
                raw, self._ptr_to(pair_type), name="cls_guard_desc"
            )
            raw_obj = self._load(
                self._gep(
                    desc_ptr,
                    [self._const_i32(0), self._const_i32(0)],
                    name="cls_guard_obj_slot",
                ),
                name="cls_guard_obj_raw",
            )
            raw_flags = self._load(
                self._gep(
                    desc_ptr,
                    [self._const_i32(0), self._const_i32(1)],
                    name="cls_guard_flags_slot",
                ),
                name="cls_guard_flags_raw",
            )
            pointer = self._bitcast(
                raw_obj, self._ptr_to(self._llvm_type(hir_type)), name="cls_ptr"
            )
            flags_ptr = self._bitcast(
                raw_flags,
                self._ptr_to(self._array_type(self._int1, field_count)),
                name="cls_flags_ptr",
            )
            actions: list[
                tuple[
                    ContainerIRFunctionLike,
                    ContainerIRFunctionLike,
                    ContainerIRValueLike,
                ]
            ] = []
            guard_flags: list[ContainerIRValueLike | None] = []
            if own_destructor is not None:
                arg = self._coerce_value_to_type(
                    pointer, self._function_arg_types(own_destructor)[0]
                )
                actions.append((own_destructor, own_destructor, arg))
                guard_flags.append(None)
            fields = list(zip(field_names, field_types, strict=True))
            for index in range(len(fields) - 1, -1, -1):
                field_name, field_type = fields[index]
                if field_type is None:
                    continue
                metadata = self._class_field_callable_storage_metadata(
                    declaration, field_name
                )

                def field_dtor(
                    field_name: str = field_name,
                    field_type: HirType = field_type,
                    metadata: ClassCallableFieldStorageMetadata | None = metadata,
                ) -> ContainerIRFunctionLike | None:
                    return self._cleanup_fn_for_type(
                        field_type,
                        callable_storage_abi=(
                            metadata.field_storage_abis.get(field_name)
                            if metadata is not None
                            else None
                        ),
                        callable_abi=(
                            "clean"
                            if metadata is not None
                            and field_name in metadata.clean_field_names
                            else None
                        ),
                        tuple_elem_callable_abis=(
                            metadata.tuple_field_abis.get(field_name)
                            if metadata is not None
                            else None
                        ),
                    )

                child = field_dtor()
                if child is None:
                    continue
                active_child = self._active_cleanup_variant(field_dtor) or child
                field_pointer = self._gep(
                    pointer,
                    [self._const_i32(0), self._const_i32(index)],
                    name=f"cls_guarded_field_{index}",
                )
                arg = self._coerce_value_to_type(
                    field_pointer, self._function_arg_types(child)[0]
                )
                flag_ptr = self._gep(
                    flags_ptr,
                    [self._const_i64(0), self._const_i64(index)],
                    name=f"cls_guarded_flag_{index}",
                )
                actions.append((child, active_child, arg))
                guard_flags.append(flag_ptr)
            self._emit_ordered_aggregate_dtors(
                wrapper, actions, guard_flags=guard_flags
            )
            if not self._block_is_terminated():
                _ = self._ret_void()
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _external_dependency_class_destructor_function(
        self: ContainerCleanupHost,
        class_name: str,
        hir_type: HirType,
    ) -> ContainerIRFunctionLike | None:
        """Declare and return the destructor function for an external module class value."""

        origin = self._external_dependency_value_type_origins.get(class_name)
        if not origin:
            return None
        declaration = self._hir_class_map.get(class_name)
        if declaration is None:
            raise TypeError(
                f"external class cleanup requires a resolved declaration: {class_name}"
            )
        if not any(
            isinstance(member, HirFunction)
            and member.symbol_identity.source_name == "__del__"
            for member in declaration.members
        ):
            return None
        symbol = f"{origin}__{class_name}____del__"
        existing = self._func_cache.get(symbol)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        ptr_type = self._ptr_to(self._llvm_type(hir_type))
        fn = self._create_function(symbol, self._void, [ptr_type])
        self._func_cache[symbol] = fn
        return fn
