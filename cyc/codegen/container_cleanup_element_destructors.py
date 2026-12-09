"""生成 list element 与 dict value 的 destructor loop。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal, cast

from cyc.codegen.class_value_copy import class_has_unhandled_custom_assign
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    ir_value_type,
)
from cyc.hir.nodes import (
    HirCrefType,
    HirDictType,
    HirFunction,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirUrefType,
    HirVrefType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.eh import DEFAULT_EH_PERSONALITY
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerCleanupElementDestructorsMixin"]


class ContainerCleanupElementDestructorsMixin:
    """生成 list element 与 dict value 的逆序 destructor loop。"""

    def _emit_list_element_dtors(
        self: ContainerCleanupHost,
        list_ptr: object,
        list_type: HirType,
        *,
        may_unwind: bool = True,
        elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        """析构 list runtime storage 当前拥有的全部元素。"""

        if not isinstance(list_type, HirListType):
            return

        def element_dtor() -> ContainerIRFunctionLike | None:
            return self._cleanup_fn_for_type(
                list_type.inner,
                callable_storage_abi=callable_storage_abi,
                callable_abi=(
                    elem_list_elem_callable_abi
                    if isinstance(list_type.inner, HirListType)
                    else elem_callable_abi
                ),
                tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
                dict_value_callable_abi=elem_dict_value_callable_abi,
                dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
                dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
                dict_value_tuple_elem_list_elem_callable_abis=(
                    elem_dict_value_tuple_elem_list_elem_callable_abis
                ),
                dict_value_tuple_elem_tuple_elem_callable_abis=(
                    elem_dict_value_tuple_elem_tuple_elem_callable_abis
                ),
                dict_value_tuple_elem_dict_value_callable_abis=(
                    elem_dict_value_tuple_elem_dict_value_callable_abis
                ),
            )

        dtor = element_dtor()
        if dtor is None:
            return
        active_dtor = self._active_cleanup_variant(element_dtor) or dtor
        len_fn = self._get_global("cy_list_len")
        get_fn = self._get_global("cy_list_get_ref")
        is_init_fn = self._get_global("cy_list_elem_is_initialized")
        length = self._call(len_fn, [list_ptr], name="list_cleanup_len")
        self._emit_indexed_cleanup_loop(
            length,
            lambda index: self._call(
                get_fn, [list_ptr, index], name="list_cleanup_elem"
            ),
            dtor,
            self._llvm_list_elem_type(
                list_type.inner,
                callable_storage_abi=callable_storage_abi,
                clean_callable=elem_callable_abi == "clean",
                tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            ),
            "list_cleanup",
            lambda _active: self._release_list_storage(list_ptr),
            active_dtor=active_dtor,
            may_unwind=may_unwind,
            check_initialized=lambda index: self._icmp_unsigned(
                "!=",
                self._call(is_init_fn, [list_ptr, index], name="list_cleanup_state"),
                self._const_i64(0),
                name="list_cleanup_is_init",
            ),
        )

    def _emit_dict_value_dtors(
        self: ContainerCleanupHost,
        dict_ptr: object,
        dict_type: HirType,
        *,
        may_unwind: bool = True,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        """析构 dict runtime storage 当前拥有的全部 value。"""

        if not isinstance(dict_type, HirDictType):
            return

        def value_dtor() -> ContainerIRFunctionLike | None:
            return self._cleanup_fn_for_type(
                dict_type.value,
                callable_storage_abi=callable_storage_abi,
                callable_abi=(
                    value_list_elem_callable_abi
                    if isinstance(dict_type.value, (HirListType, HirDictType))
                    else value_callable_abi
                ),
                tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
            )

        dtor = value_dtor()
        if dtor is None:
            return
        active_dtor = self._active_cleanup_variant(value_dtor) or dtor
        len_fn = self._get_global("cy_dict_len")
        value_fn = self._get_global("cy_dict_value_ref")
        length = self._call(len_fn, [dict_ptr], name="dict_cleanup_len")
        self._emit_indexed_cleanup_loop(
            length,
            lambda index: self._call(
                value_fn, [dict_ptr, index], name="dict_cleanup_value"
            ),
            dtor,
            self._llvm_dict_value_type(
                dict_type.value,
                callable_storage_abi=callable_storage_abi,
                clean_callable=value_callable_abi == "clean",
                tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
            ),
            "dict_cleanup",
            lambda active: self._release_hash_storage(dict_ptr, "dict", active=active),
            active_dtor=active_dtor,
            may_unwind=may_unwind,
        )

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
        """生成按逆序索引逐项调用 destructor 的控制流。

        普通模式下某元素析构抛出后，以活动变体销毁剩余元素并释放 storage，
        再传播首个异常；活动模式下任何元素析构抛出都立即终止。
        """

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
        # 析构可能抛异常；先推进索引，使 unwind 不会重复析构当前元素。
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
        if not may_unwind or self._cleanup_active_unwind:
            self._call_cleanup(
                active_dtor if self._cleanup_active_unwind else dtor, [dtor_arg]
            )
            _ = self._branch(cond_block)
            self._position_at_end(done_block)
            return
        landing = self._append_basic_block(current_func, f"{name}_unwind")
        unwind_cond = self._append_basic_block(current_func, f"{name}_unwind_cond")
        unwind_body = self._append_basic_block(current_func, f"{name}_unwind_body")
        unwind_done = self._append_basic_block(current_func, f"{name}_unwind_done")
        self._register_extra_personality_function(
            current_func.name, DEFAULT_EH_PERSONALITY
        )
        _ = self._invoke(dtor, [dtor_arg], cond_block, landing)

        # 异常路径继续销毁剩余元素并释放容器，再传播最初的异常。
        self._position_at_end(landing)
        exception = self._landingpad(
            self._eh_landingpad_type(), name=f"{name}_exception", cleanup=True
        )
        _ = self._branch(unwind_cond)
        self._position_at_end(unwind_cond)
        unwind_idx = self._load(idx_slot, name=f"{name}_unwind_index")
        remaining = self._icmp_unsigned(
            ">", unwind_idx, self._const_i64(0), name=f"{name}_remaining"
        )
        _ = self._cbranch(remaining, unwind_body, unwind_done)
        self._position_at_end(unwind_body)
        unwind_next = self._sub(
            unwind_idx, self._const_i64(1), name=f"{name}_unwind_next"
        )
        _ = self._store(unwind_next, idx_slot)
        if check_initialized is not None:
            unwind_run = self._append_basic_block(current_func, f"{name}_unwind_run")
            unwind_is_init = check_initialized(unwind_next)
            _ = self._cbranch(unwind_is_init, unwind_run, unwind_cond)
            self._position_at_end(unwind_run)
        unwind_raw = get_raw_ptr(unwind_next)
        active_arg_type = self._function_arg_types(active_dtor)[0]
        unwind_arg = self._coerce_value_to_type(unwind_raw, active_arg_type)
        with self._cleanup_unwind_mode(True):
            self._call_cleanup(active_dtor, [unwind_arg])
            _ = self._branch(unwind_cond)
            self._position_at_end(unwind_done)
            release_storage(True)
        _ = self._resume(exception)
        self._position_at_end(done_block)

    def _release_list_storage(self: ContainerCleanupHost, list_ptr: object) -> None:
        """释放 list runtime storage；元素所有权已由调用方处理。"""

        free = self._get_global("cy_list_free")
        _ = self._call(
            free, [self._coerce_value_to_type(list_ptr, self._ptr_to(self._int8))]
        )

    def _release_hash_storage(
        self: ContainerCleanupHost,
        container_ptr: object,
        kind: Literal["dict", "set"],
        *,
        active: bool,
    ) -> None:
        """释放 dict/set storage，并按清理模式析构 runtime 持有的 key/元素。"""

        raw_ptr = self._coerce_value_to_type(container_ptr, self._ptr_to(self._int8))
        if not active:
            free = self._get_global(f"cy_{kind}_free")
            _ = self._call(free, [raw_ptr])
            return
        free_ex = self._get_global(f"cy_{kind}_free_ex")
        # 活动模式下 runtime 捕获 key/元素析构异常并直接终止，不会再向外传播。
        _ = self._call(free_ex, [raw_ptr, self._const_i64(1)])

    def _class_dtor_for_type(
        self: ContainerCleanupHost,
        hir_type: HirType,
    ) -> ContainerIRFunctionLike | None:
        """返回当前或外部 module class value 的 destructor。"""

        # 引用和 vref 只借用目标；类型名称解包不能转化为析构所有权。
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
            # 仅对含多参数等无法自动调用的自定义 __assign__ 保留跳过字段清理的安全边界。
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

        # 先缓存函数壳，使 list[同一 class] 等递归字段引用同一个 wrapper。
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
                # 用户 __del__ 自身没有续清理逻辑，普通与活动模式共用同一函数。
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
        """返回按逐字段初始化位图清理局部 class 实例的 destructor wrapper。"""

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
        """声明并返回外部 module class value 的 destructor function。"""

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
