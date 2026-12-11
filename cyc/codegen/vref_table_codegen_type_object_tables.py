"""Emit type-object witness/constructor tables and result layout globals."""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.vref_table_codegen_contracts import (
    VrefTableIRFunctionLike,
    VrefTableIRValueLike,
)
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.hir.nodes import HirUnresolvedType
from cyc.mir.ir import (
    MirModule,
    MirTypeObjectConstructorEntry,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessTable,
)
from cyc.vref_abi import (
    TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_COUNT_SYMBOL,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_INDEX_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION,
    TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_COUNT_SYMBOL,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_INDEX_SYMBOL,
    abi_identity_hash,
    module_abi_symbol_component,
    module_type_object_constructor_table_count_symbol,
    module_type_object_constructor_table_index_symbol,
    module_type_object_result_layout_count_symbol,
    module_type_object_result_layout_index_symbol,
    module_type_object_static_witness_table_count_symbol,
    module_type_object_static_witness_table_index_symbol,
    type_object_result_drop_symbol,
    type_object_result_layout_symbol,
)

__all__: list[str] = ["VrefTableCodegenTypeObjectTablesMixin"]


class VrefTableCodegenTypeObjectTablesMixin:
    """Emit type-object table globals and constructor helpers."""

    def _emit_type_object_dispatch_tables(
        self: VrefTableCodegenHost, mir: MirModule
    ) -> None:
        """Emit all type-object dispatch tables declared by the MIR module."""

        module_name = self._module_name or "module"
        for table in mir.type_object_static_witness_tables:
            self._emit_type_object_static_witness_table(table)
        for table in mir.type_object_constructor_tables:
            self._emit_type_object_constructor_table(table)
        self._emit_fresh_constructor_index(mir)
        self._emit_type_object_result_layout_index(
            descriptors=self._type_object_result_layout_descriptors,
            index_symbol=TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
            count_symbol=TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
            linkage="internal",
        )
        self._emit_type_object_result_layout_index(
            descriptors=self._type_object_result_layout_descriptors,
            index_symbol=module_type_object_result_layout_index_symbol(module_name),
            count_symbol=module_type_object_result_layout_count_symbol(module_name),
            linkage="external",
        )
        self._emit_type_object_dispatch_table_index(
            descriptors=self._type_object_static_witness_table_descriptors,
            index_symbol=TYPE_OBJECT_STATIC_WITNESS_TABLE_INDEX_SYMBOL,
            count_symbol=TYPE_OBJECT_STATIC_WITNESS_TABLE_COUNT_SYMBOL,
            linkage="internal",
        )
        self._emit_type_object_dispatch_table_index(
            descriptors=self._type_object_static_witness_table_descriptors,
            index_symbol=module_type_object_static_witness_table_index_symbol(
                module_name
            ),
            count_symbol=module_type_object_static_witness_table_count_symbol(
                module_name
            ),
            linkage="external",
        )
        self._emit_type_object_dispatch_table_index(
            descriptors=self._type_object_constructor_table_descriptors,
            index_symbol=TYPE_OBJECT_CONSTRUCTOR_TABLE_INDEX_SYMBOL,
            count_symbol=TYPE_OBJECT_CONSTRUCTOR_TABLE_COUNT_SYMBOL,
            linkage="internal",
        )
        self._emit_type_object_dispatch_table_index(
            descriptors=self._type_object_constructor_table_descriptors,
            index_symbol=module_type_object_constructor_table_index_symbol(module_name),
            count_symbol=module_type_object_constructor_table_count_symbol(module_name),
            linkage="external",
        )

    def _emit_type_object_static_witness_table(
        self: VrefTableCodegenHost,
        table: MirTypeObjectStaticWitnessTable,
    ) -> None:
        """Emit a single static witness dispatch table."""

        existing = self._find_global(table.symbol)
        if self._is_global_variable_value(existing):
            _ = self._type_object_static_witness_table_descriptors.setdefault(
                table.symbol,
                existing,
            )
            return
        entry_type = self._type_object_static_witness_entry_type
        entries = [
            self._const(
                entry_type,
                [
                    self._const_i64(entry.actual_type_id),
                    self._erased_function_global(entry.function_name),
                ],
            )
            for entry in table.entries
        ]
        descriptor = self._emit_type_object_dispatch_table_globals(
            symbol=table.symbol,
            abi_version=TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION,
            target_key=table.target_name,
            member_key=table.method_name,
            entry_type=entry_type,
            entries=entries,
        )
        self._type_object_static_witness_table_descriptors[table.symbol] = descriptor

    def _emit_type_object_constructor_table(
        self: VrefTableCodegenHost,
        table: MirTypeObjectConstructorTable,
    ) -> None:
        """Emit a single constructor dispatch table and its result layout."""

        existing = self._find_global(table.symbol)
        if self._is_global_variable_value(existing):
            _ = self._type_object_constructor_table_descriptors.setdefault(
                table.symbol,
                existing,
            )
            return
        entry_type = self._type_object_constructor_entry_type
        entries = [
            self._const(
                entry_type,
                [
                    self._const_i64(entry.actual_type_id),
                    self._const_i64(entry.result_index),
                    (
                        self._erased_function_global(entry.helper_name)
                        if entry.helper_name is not None
                        and self._emit_type_object_constructor_helper(entry) is not None
                        else self._erased_function_global(entry.constructor_name)
                        if entry.constructor_name is not None
                        else self._null(self._ptr_to(self._int8))
                    ),
                ],
            )
            for entry in table.entries
        ]
        descriptor = self._emit_type_object_dispatch_table_globals(
            symbol=table.symbol,
            abi_version=TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
            target_key=table.target_name,
            member_key=None,
            entry_type=entry_type,
            entries=entries,
        )
        self._type_object_constructor_table_descriptors[table.symbol] = descriptor
        for entry in table.entries:
            if entry.class_name is not None:
                _ = self._emit_type_object_result_layout(entry.class_name)

    def _emit_type_object_constructor_helper(
        self: VrefTableCodegenHost,
        entry: MirTypeObjectConstructorEntry,
        *,
        fresh: bool = False,
    ) -> VrefTableIRFunctionLike | None:
        """Emit a legacy boxed or fresh-storage constructor helper."""

        helper_name = entry.helper_name
        if helper_name is not None and fresh:
            helper_name += "_fresh_v1"
        class_name = entry.class_name
        if helper_name is None:
            return None
        if class_name is None:
            raise TypeError(
                f"type-object constructor helper {helper_name} missing class name"
            )
        existing = self._func_cache.get(helper_name)
        if self._is_function_value(existing):
            return existing
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            raise TypeError(
                f"type-object constructor helper {helper_name} missing class layout "
                + f"for {class_name}"
            )
        arg_types = entry.arg_types
        arg_callable_abis = entry.arg_callable_abis
        arg_callable_storage_abis = entry.arg_callable_storage_abis
        llvm_arg_types = [
            self._llvm_type_object_static_param_type(
                arg_type,
                arg_callable_abis[index] if index < len(arg_callable_abis) else None,
                (
                    arg_callable_storage_abis[index]
                    if index < len(arg_callable_storage_abis)
                    else None
                ),
            )
            for index, arg_type in enumerate(arg_types)
        ]
        helper_type = self._fn_type(
            self._void,
            [
                self._ptr_to(self._int64),
                self._ptr_to(self._int8),
                self._int64,
                *llvm_arg_types,
            ],
        )
        helper = self._create_function_from_type(helper_name, helper_type)
        if fresh:
            self._set_linkage(helper, "internal")
        self._func_cache[helper_name] = helper

        saved_builder = self._builder
        entry_block = self._append_basic_block(helper, "entry")
        builder = self._ir_builder_at(entry_block)
        # This mixin has its builder initialized by the composing host.
        self._builder: object = builder  # pyright: ignore[reportUninitializedInstanceVariable]
        tag_ptr, data_ptr, result_index, *constructor_args = self._function_args(helper)
        _ = self._store(result_index, tag_ptr)
        if fresh:
            obj_slot = self._bitcast(
                data_ptr, self._ptr_to(struct_type), name="fresh_ctor_data"
            )
        else:
            obj_slot = self._alloca(struct_type, name="type_object_ctor_box_obj")
        _ = self._store(self._null(struct_type), obj_slot)
        constructor_name = entry.constructor_name
        if constructor_name is not None:
            ctor = self._func_cache.get(constructor_name)
            if ctor is None:
                ctor_arg_types = [self._ptr_to(struct_type), *llvm_arg_types]
                ctor_type = self._fn_type(self._void, ctor_arg_types)
                ctor = self._create_function_from_type(constructor_name, ctor_type)
                self._func_cache[constructor_name] = ctor
            call_args = [obj_slot]
            for value, target_type in zip(
                constructor_args,
                self._function_arg_types(ctor)[1:],
            ):
                call_args.append(self._coerce_value_to_type(value, target_type))
            _ = self._call(ctor, call_args)
        if not fresh:
            typed_data_ptr = self._bitcast(
                data_ptr,
                self._ptr_to(struct_type),
                name="type_object_ctor_box_data",
            )
            value = self._load(obj_slot, name="type_object_ctor_box_value")
            _ = self._store(value, typed_data_ptr)
        _ = self._ret_void()
        self._builder = saved_builder
        return helper

    def _emit_fresh_constructor_index(
        self: VrefTableCodegenHost, mir: MirModule
    ) -> None:
        """Emit the module index mapping optional boxed helpers to fresh helpers."""
        ptr = self._ptr_to(self._int8)
        pair_type = self._struct_type([ptr, ptr, ptr, ptr])
        pairs: list[VrefTableIRValueLike] = []
        seen: set[str] = set()
        for table in mir.type_object_constructor_tables:
            for entry in table.entries:
                if entry.helper_name is None or entry.helper_name in seen:
                    continue
                seen.add(entry.helper_name)
                old = self._emit_type_object_constructor_helper(entry)
                new = self._emit_type_object_constructor_helper(entry, fresh=True)
                if old is not None and new is not None and entry.class_name is not None:
                    layout = self._emit_type_object_result_layout(entry.class_name, fresh=True)
                    if layout is None:
                        continue
                    # The second legacy pointer is a placeholder; bound to an internal provider alias after optimization.
                    pairs.append(
                        self._const(
                            pair_type,
                            [
                                self._bitcast_value(old, ptr),
                                self._bitcast_value(old, ptr),
                                self._bitcast_value(new, ptr),
                                self._bitcast_value(layout, ptr),
                            ],
                        )
                    )
        pair_array = self._array_type(pair_type, len(pairs))
        module = module_abi_symbol_component(self._module_name or "module")
        prefix = f"__cy_module_{module}_owned_fresh"
        module_data = self._global_variable(
            f"__cy_module_{module}_owned_fresh_ctor_v1", pair_array
        )
        self._set_global_constant(module_data, True)
        self._set_initializer(module_data, self._const(pair_array, pairs))
        module_count = self._global_variable(
            f"__cy_module_{module}_owned_fresh_ctor_v1_count", self._int64
        )
        self._set_global_constant(module_count, True)
        self._set_initializer(module_count, self._const_i64(len(pairs)))

        # Runtime reads raw provider entries; this mutable index set cannot be folded before linking.
        pointer_array = self._array_type(ptr, len(pairs))
        pointers = [
            self._bitcast_value(
                self._gep_value(module_data, [self._const_i32(0), self._const_i32(i)]),
                ptr,
            )
            for i in range(len(pairs))
        ]
        data = self._global_variable(f"{prefix}_lookup_data", pointer_array)
        self._set_global_constant(data, False)
        self._set_initializer(data, self._const(pointer_array, pointers))
        pointer = self._global_variable(f"{prefix}_lookup", self._ptr_to(ptr))
        self._set_global_constant(pointer, False)
        if pairs:
            self._set_initializer(
                pointer, self._gep_value(data, [self._const_i32(0), self._const_i32(0)])
            )
        else:
            self._set_initializer(pointer, self._null(self._ptr_to(ptr)))
        count = self._global_variable(f"{prefix}_count", self._int64)
        self._set_global_constant(count, False)
        self._set_initializer(count, self._const_i64(len(pairs)))

    def _emit_type_object_result_layout(
        self: VrefTableCodegenHost,
        class_name: str,
        *,
        fresh: bool = False,
    ) -> VrefTableIRValueLike | None:
        """Emit the owned-result layout descriptor for a concrete class."""

        actual_cls = self._hir_class_map.get(class_name)
        module_name = (
            (
                actual_cls.provenance.origin_module_name
                if actual_cls is not None
                else None
            )
            or self._module_name
            or "module"
        )
        symbol = type_object_result_layout_symbol(
            module_name=module_name,
            actual_name=class_name,
        )
        if fresh:
            symbol += "_fresh_v1"
        existing = self._find_global(symbol)
        if self._is_global_variable_value(existing) and fresh:
            return existing
        if self._is_global_variable_value(existing):
            _ = self._type_object_result_layout_descriptors.setdefault(
                symbol,
                existing,
            )
            return existing
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            return None
        drop_fn = self._emit_type_object_result_drop_helper(
            module_name=module_name,
            class_name=class_name,
            fresh=fresh,
        )
        descriptor = self._global_variable(
            symbol,
            self._type_object_result_layout_descriptor_type,
        )
        self._set_linkage(descriptor, "internal")
        self._set_global_constant(descriptor, True)
        if fresh:
            # Target layout determines full stride and alignment; null GEP folds into a constant expression.
            size_fn = self._create_function_from_type(
                symbol + "_sizeexpr", self._fn_type(self._void, [])
            )
            self._set_linkage(size_fn, "internal")
            previous_builder = self._builder
            self._builder = self._ir_builder_at(self._append_basic_block(size_fn, "entry"))
            end = self._gep_value(self._null(self._ptr_to(struct_type)), [self._const_i64(1)])
            actual_size = self._ptrtoint(end, self._int64)
            alignment_probe = self._struct_type([self._int8, struct_type])
            aligned_field = self._gep_value(
                self._null(self._ptr_to(alignment_probe)),
                [self._const_i32(0), self._const_i32(1)],
            )
            actual_align = self._ptrtoint(aligned_field, self._int64)
            _ = self._ret_void()
            self._builder = previous_builder
        else:
            actual_size = self._const_i64(self._abi_sizeof(struct_type))
            actual_align = self._const_i64(8)
        self._set_initializer(
            descriptor,
            self._const(
                self._type_object_result_layout_descriptor_type,
                [
                    self._const_i64(TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION),
                    self._const_i64(self._static_class_type_id(class_name)),
                    actual_size,
                    actual_align,
                    self._bitcast_value(drop_fn, self._ptr_to(self._int8)),
                ],
            ),
        )
        if not fresh:
            self._type_object_result_layout_descriptors[symbol] = descriptor
        return descriptor

    def _emit_type_object_result_drop_helper(
        self: VrefTableCodegenHost,
        *,
        module_name: str,
        class_name: str,
        fresh: bool = False,
    ) -> VrefTableIRFunctionLike:
        """Emit the concrete class destructor helper for owned-result storage."""

        helper_name = type_object_result_drop_symbol(
            module_name=module_name,
            actual_name=class_name,
        )
        if fresh:
            helper_name += "_fresh_v1"
        existing = self._func_cache.get(helper_name)
        if self._is_function_value(existing):
            return existing
        struct_type = self._class_types.get(class_name)
        if struct_type is None:
            raise TypeError(
                f"type-object result drop helper {helper_name} missing class layout "
                + f"for {class_name}"
            )
        helper_type = self._fn_type(self._void, [self._ptr_to(self._int8)])
        helper = self._create_function_from_type(helper_name, helper_type)
        self._func_cache[helper_name] = helper

        saved_builder = self._builder
        entry_block = self._append_basic_block(helper, "entry")
        self._builder = self._ir_builder_at(entry_block)
        raw_ptr = self._function_args(helper)[0]
        if fresh:
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            dtor = cleanup_host._class_dtor_for_type(HirUnresolvedType(name=class_name))
        else:
            dtor = self._class_destructor_function(class_name)
        if dtor is not None:
            typed_ptr = self._bitcast(
                raw_ptr,
                self._ptr_to(struct_type),
                name="type_object_result_drop_ptr",
            )
            _ = self._call(dtor, [typed_ptr])
        _ = self._ret_void()
        self._builder = saved_builder
        return helper

    def _emit_type_object_dispatch_table_globals(
        self: VrefTableCodegenHost,
        *,
        symbol: str,
        abi_version: int,
        target_key: str,
        member_key: str | None,
        entry_type: object,
        entries: Sequence[VrefTableIRValueLike],
    ) -> VrefTableIRValueLike:
        """Emit the dispatch entries array and fixed ABI descriptor."""

        entry_count = len(entries)
        array_type = self._array_type(entry_type, entry_count or 1)
        entries_symbol = f"{symbol}_entries"
        entries_global = self._global_variable(entries_symbol, array_type)
        self._set_linkage(entries_global, "internal")
        self._set_global_constant(entries_global, True)
        self._set_initializer(
            entries_global,
            self._const(
                array_type,
                entries or [self._null(entry_type)],
            ),
        )

        descriptor = self._global_variable(
            symbol,
            self._type_object_dispatch_table_descriptor_type,
        )
        self._set_linkage(descriptor, "internal")
        self._set_global_constant(descriptor, True)
        self._set_initializer(
            descriptor,
            self._const(
                self._type_object_dispatch_table_descriptor_type,
                [
                    self._const_i64(abi_version),
                    self._const_i64(abi_identity_hash(target_key)),
                    self._const_i64(
                        abi_identity_hash(member_key) if member_key is not None else 0
                    ),
                    self._const_i64(entry_count),
                    self._bitcast_value(entries_global, self._ptr_to(self._int8)),
                ],
            ),
        )
        return descriptor

    def _emit_type_object_dispatch_table_index(
        self: VrefTableCodegenHost,
        *,
        descriptors: dict[str, VrefTableIRValueLike],
        index_symbol: str,
        count_symbol: str,
        linkage: str,
    ) -> None:
        """Emit the module index of type-object dispatch descriptors."""

        descriptor_values = [descriptors[name] for name in sorted(descriptors)]
        if not descriptor_values:
            return
        descriptor_ptr_type = self._ptr_to(
            self._type_object_dispatch_table_descriptor_type
        )
        self._emit_descriptor_index_globals(
            descriptors=descriptor_values,
            descriptor_ptr_type=descriptor_ptr_type,
            index_symbol=index_symbol,
            count_symbol=count_symbol,
            linkage=linkage,
        )
