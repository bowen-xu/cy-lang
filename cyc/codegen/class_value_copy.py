"""为拥有托管资源的 class value 生成递归深复制与所有权转移代码。"""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    ir_value_type,
    optional_ir_pointer_pointee,
)
from cyc.codegen.list_container_host import ListContainerHost
from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirIListType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantType,
    HirVrefType,
)
from cyc.hir.symbol_identity import function_abi_symbol_name
from cyc.mir.eh import DEFAULT_EH_PERSONALITY
from cyc.mir.ir import MirInstr, MirVar
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = [
    "ClassValueCopyCodegenMixin",
    "class_has_unhandled_custom_assign",
]


def _unwrap_const(typ: HirType | None) -> HirType | None:
    while isinstance(typ, HirConstType):
        typ = typ.inner
    return typ


def _direct_custom_assign(declaration: HirClass) -> HirFunction | None:
    """返回 class 直接定义的 ``__assign__`` 方法（若存在）。"""

    for member in (*declaration.members, *declaration.method_definitions.values()):
        if (
            isinstance(member, HirFunction)
            and member.symbol_identity.source_name == "__assign__"
        ):
            return member
    return None


def _callable_custom_assign_function(
    host: ContainerCleanupHost,
    declaration: HirClass,
) -> ContainerIRFunctionLike | None:
    """若 class 定义了可直接以 ``(dst, src)`` 调用的 ``__assign__``，返回其 LLVM 函数。"""

    assign_method = _direct_custom_assign(declaration)
    if assign_method is None or len(assign_method.params) != 2:
        return None
    source_param = assign_method.params[1]
    source_type = _unwrap_const(source_param.type_annotation or source_param.resolved_type)
    if not isinstance(source_type, (HirCrefType, HirRefType)):
        return None
    candidates = (
        function_abi_symbol_name(assign_method),
        f"{declaration.name}____assign__",
    )
    for symbol in candidates:
        existing = host._func_cache.get(symbol)
        if existing is None:
            continue
        function = cast(ContainerIRFunctionLike, existing)
        if len(host._function_arg_types(function)) == 2:
            return function
    return None


def class_has_unhandled_custom_assign(
    host: ContainerCleanupHost,
    typ: HirType | None,
    visiting: set[str],
) -> bool:
    """判断类型树中是否包含无法由自动 copy wrapper 调用的自定义 ``__assign__``。"""

    typ = _unwrap_const(typ)
    if typ is None or isinstance(
        typ, (HirPrimitiveType, HirRefType, HirCrefType, HirUrefType, HirVrefType)
    ):
        return False
    if isinstance(typ, (HirListType, HirIListType, HirSetType, HirArrayType)):
        return class_has_unhandled_custom_assign(host, typ.inner, visiting)
    if isinstance(typ, HirDictType):
        return class_has_unhandled_custom_assign(
            host, typ.key, visiting
        ) or class_has_unhandled_custom_assign(host, typ.value, visiting)
    if isinstance(typ, HirTupleType):
        return any(
            class_has_unhandled_custom_assign(host, item, visiting)
            for item in typ.elements
        )
    if isinstance(typ, (HirVariantType, HirUnionType)):
        return any(
            class_has_unhandled_custom_assign(host, item, visiting)
            for item in typ.members
        )
    if not isinstance(typ, HirUnresolvedType):
        return False
    declaration = host._hir_class_map.get(typ.name)
    if declaration is None:
        return False
    if typ.name in visiting:
        return False
    visiting.add(typ.name)
    try:
        if (
            _direct_custom_assign(declaration) is not None
            and _callable_custom_assign_function(host, declaration) is None
        ):
            return True
        if any(
            class_has_unhandled_custom_assign(
                host, HirUnresolvedType(name=base), visiting
            )
            for base in direct_nominal_base_names(declaration)
        ):
            return True
        return any(
            class_has_unhandled_custom_assign(host, field, visiting)
            for field in host._ordered_class_field_types(declaration)
        )
    finally:
        visiting.remove(typ.name)


def _class_has_destructor(
    host: ContainerCleanupHost,
    declaration: HirClass,
    visiting: set[str],
) -> bool:
    """判断 class 或其直接名义基类是否定义了 ``__del__``。"""

    if declaration.name in visiting:
        return False
    visiting.add(declaration.name)
    try:
        for member in (*declaration.members, *declaration.method_definitions.values()):
            if (
                isinstance(member, HirFunction)
                and member.symbol_identity.source_name == "__del__"
            ):
                return True
        for base_name in direct_nominal_base_names(declaration):
            base_decl = host._hir_class_map.get(base_name)
            if base_decl is not None and _class_has_destructor(
                host, base_decl, visiting
            ):
                return True
        return False
    finally:
        visiting.remove(declaration.name)


def _type_needs_owned_copy(
    host: ContainerCleanupHost,
    typ: HirType | None,
    visiting: set[str],
) -> bool:
    """递归判断字段或元素类型在值拷贝时是否需要深复制/retain。"""

    typ = _unwrap_const(typ)
    if typ is None or isinstance(
        typ, (HirPrimitiveType, HirRefType, HirCrefType, HirUrefType, HirVrefType)
    ):
        return False
    if isinstance(typ, (HirListType, HirIListType, HirDictType, HirSetType, HirFuncType)):
        return True
    if isinstance(typ, HirArrayType):
        return _type_needs_owned_copy(host, typ.inner, visiting)
    if isinstance(typ, HirTupleType):
        return any(_type_needs_owned_copy(host, item, visiting) for item in typ.elements)
    if isinstance(typ, (HirVariantType, HirUnionType)):
        return any(_type_needs_owned_copy(host, item, visiting) for item in typ.members)
    if not isinstance(typ, HirUnresolvedType):
        return False
    declaration = host._hir_class_map.get(typ.name)
    if declaration is None:
        return False
    if typ.name in visiting:
        return False
    visiting.add(typ.name)
    try:
        if _callable_custom_assign_function(
            host, declaration
        ) is not None and _class_has_destructor(host, declaration, set()):
            return True
        return any(
            _type_needs_owned_copy(host, field, visiting)
            for field in host._ordered_class_field_types(declaration)
        )
    finally:
        visiting.remove(typ.name)


class ClassValueCopyCodegenMixin:
    """生成并分派 class value 的递归 owned-field 复制 helper。"""

    def _class_needs_owned_copy(
        self: ContainerCleanupHost,
        hir_type: HirType | None,
        visiting: set[str] | None = None,
    ) -> bool:
        """判断给定类型是否为需要深复制托管字段或调用 ``__assign__`` 的 class 值。"""

        unwrapped = _unwrap_const(hir_type)
        if not isinstance(unwrapped, HirUnresolvedType):
            return False
        if unwrapped.name not in self._hir_class_map:
            return False
        return _type_needs_owned_copy(
            self, unwrapped, set() if visiting is None else visiting
        )

    def _class_copy_fn_for_type(
        self: ContainerCleanupHost,
        hir_type: HirType,
    ) -> ContainerIRFunctionLike | None:
        """返回或生成 ``void(i8* dst, i8* src)`` 形式的 class 递归深复制 helper。"""

        unwrapped = _unwrap_const(hir_type)
        if not isinstance(unwrapped, HirUnresolvedType):
            return None
        class_name = unwrapped.name
        declaration = self._hir_class_map.get(class_name)
        if declaration is None or not self._class_needs_owned_copy(unwrapped):
            return None

        name = f"__cy_class_copy_{abi_identity_hash(class_name):016x}"
        existing = self._func_cache.get(name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)

        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(name, self._void, [i8_ptr, i8_ptr])
        self._set_linkage(wrapper, "internal")
        # 先缓存函数壳，确保 list[Node]/dict[str, Node] 等递归类型引用同一 copy helper。
        self._func_cache[name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            dst_raw, src_raw = self._function_args(wrapper)
            dst_raw.name = "dst_raw"
            src_raw.name = "src_raw"
            struct_type = self._llvm_type(unwrapped)
            dst_ptr = self._bitcast(dst_raw, self._ptr_to(struct_type), name="dst")
            src_ptr = self._bitcast(src_raw, self._ptr_to(struct_type), name="src")

            assign_fn = _callable_custom_assign_function(self, declaration)
            if assign_fn is not None:
                # 目标槽是未初始化栈/容器内存，先清零避免用户 __assign__ 改写托管字段时释放野指针。
                _ = self._store(self._null(struct_type), dst_ptr)
                arg_types = self._function_arg_types(assign_fn)
                dst_arg = self._coerce_value_to_type(dst_ptr, arg_types[0])
                src_arg = self._coerce_value_to_type(src_ptr, arg_types[1])
                _ = self._call(assign_fn, [dst_arg, src_arg])
                _ = self._ret_void()
                return wrapper

            list_host = cast(ListContainerHost, cast(object, self))
            field_names = self._ordered_class_field_names(declaration)
            field_types = self._ordered_class_field_types(declaration)
            copied_cleanups: list[
                tuple[ContainerIRFunctionLike, ContainerIRValueLike]
            ] = []

            for index, (field_name, field_type) in enumerate(
                zip(field_names, field_types, strict=True)
            ):
                src_field = self._gep(
                    src_ptr,
                    [self._const_i32(0), self._const_i32(index)],
                    name=f"copy_src_{index}",
                )
                dst_field = self._gep(
                    dst_ptr,
                    [self._const_i32(0), self._const_i32(index)],
                    name=f"copy_dst_{index}",
                )
                if field_type is None or not _type_needs_owned_copy(
                    self, field_type, set()
                ):
                    raw_value = self._load(src_field, name=f"copy_plain_{index}")
                    _ = self._store(raw_value, dst_field)
                    continue

                metadata = self._class_field_callable_storage_metadata(
                    declaration, field_name
                )
                field_storage_abi = (
                    metadata.field_storage_abis.get(field_name)
                    if metadata is not None
                    else None
                )
                field_clean_callable = (
                    metadata is not None and field_name in metadata.clean_field_names
                )
                field_tuple_abis = (
                    metadata.tuple_field_abis.get(field_name)
                    if metadata is not None
                    else None
                )
                nested_copy = self._class_copy_fn_for_type(field_type)
                if nested_copy is not None:
                    dst_field_raw = self._coerce_value_to_type(dst_field, i8_ptr)
                    src_field_raw = self._coerce_value_to_type(src_field, i8_ptr)
                    if copied_cleanups:
                        self._invoke_field_copy_with_rollback(
                            wrapper,
                            nested_copy,
                            [dst_field_raw, src_field_raw],
                            copied_cleanups,
                            index,
                        )
                    else:
                        _ = self._call(nested_copy, [dst_field_raw, src_field_raw])
                else:
                    src_value = self._load(src_field, name=f"copy_owned_{index}")
                    retained = list_host._retain_value_for_container_boundary(
                        src_value,
                        field_type,
                        callable_storage_abi=field_storage_abi,
                        clean_callable=field_clean_callable,
                        tuple_elem_callable_abis=field_tuple_abis,
                    )
                    dst_pointee = optional_ir_pointer_pointee(ir_value_type(dst_field))
                    if dst_pointee is not None and ir_value_type(retained) != dst_pointee:
                        retained = self._coerce_value_to_type(retained, dst_pointee)
                    _ = self._store(retained, dst_field)

                active_dtor = self._active_cleanup_variant(
                    lambda field_type=field_type, field_storage_abi=field_storage_abi, field_clean_callable=field_clean_callable, field_tuple_abis=field_tuple_abis: (
                        self._cleanup_fn_for_type(
                            field_type,
                            callable_storage_abi=field_storage_abi,
                            callable_abi="clean" if field_clean_callable else None,
                            tuple_elem_callable_abis=field_tuple_abis,
                        )
                    )
                )
                if active_dtor is not None:
                    dtor_arg = self._coerce_value_to_type(
                        dst_field, self._function_arg_types(active_dtor)[0]
                    )
                    copied_cleanups.append((active_dtor, dtor_arg))

            if not self._block_is_terminated():
                _ = self._ret_void()
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _invoke_field_copy_with_rollback(
        self: ContainerCleanupHost,
        wrapper: ContainerIRFunctionLike,
        copy_fn: ContainerIRFunctionLike,
        args: list[ContainerIRValueLike],
        copied_cleanups: list[tuple[ContainerIRFunctionLike, ContainerIRValueLike]],
        index: int,
    ) -> None:
        """在嵌套字段复制可能抛异常时，异常路径按逆序回滚已复制字段。"""

        self._register_extra_personality_function(wrapper.name, DEFAULT_EH_PERSONALITY)
        normal = self._append_basic_block(wrapper, f"copy_field_ok_{index}")
        landing = self._append_basic_block(wrapper, f"copy_field_rollback_{index}")
        _ = self._invoke(copy_fn, args, normal, landing)
        self._position_at_end(landing)
        exception = self._landingpad(
            self._eh_landingpad_type(),
            name=f"copy_field_exception_{index}",
            cleanup=True,
        )
        with self._cleanup_unwind_mode(True):
            for active_dtor, dtor_arg in reversed(copied_cleanups):
                self._call_cleanup(active_dtor, [dtor_arg])
        _ = self._resume(exception)
        self._position_at_end(normal)

    def _retain_class_for_value_boundary(
        self: ContainerCleanupHost,
        value: ContainerIRValueLike,
        hir_type: HirType,
        source_var: MirVar | None = None,
    ) -> ContainerIRValueLike:
        """在值边界转移已拥有 class value，或调用递归深复制生成独立副本。"""

        copy_fn = self._class_copy_fn_for_type(hir_type)
        if copy_fn is None:
            return value
        if (
            source_var is not None
            and source_var.owns_cleanup_resource("class")
            and not source_var.cleanup_ownership_was_moved("class")
        ):
            source_var.mark_cleanup_ownership_moved("class")
            return value
        struct_type = self._llvm_type(hir_type)
        i8_ptr = self._ptr_to(self._int8)
        if self._is_pointer_type(ir_value_type(value)):
            src_slot = self._coerce_value_to_type(value, self._ptr_to(struct_type))
        else:
            src_slot = self._alloca(struct_type, name="class_copy_src")
            coerced = (
                self._coerce_value_to_type(value, struct_type)
                if ir_value_type(value) != struct_type
                else value
            )
            _ = self._store(coerced, src_slot)
        dst_slot = self._alloca(struct_type, name="class_copy_dst")
        _ = self._call(
            copy_fn,
            [
                self._coerce_value_to_type(dst_slot, i8_ptr),
                self._coerce_value_to_type(src_slot, i8_ptr),
            ],
        )
        return self._load(dst_slot, name="class_copy_value")

    def _emit_class_copy(self: ContainerCleanupHost, instr: MirInstr) -> None:
        """翻译 ``Opcode.CLASS_COPY`` 指令并标记返回副本拥有 class 所有权。"""

        if instr.lhs is None or instr.dest is None or instr.rhs is None:
            raise TypeError("CLASS_COPY requires source, destination, and HIR type")
        hir_type = instr.rhs.value
        if not isinstance(hir_type, HirType):
            raise TypeError("CLASS_COPY metadata must be a resolved HirType")
        source_value = self._get_operand(instr.lhs)
        copied = self._retain_class_for_value_boundary(
            source_value,
            hir_type,
            source_var=None,
        )
        _ = self._bind_mir_var(instr.dest, copied)
        instr.dest.mark_cleanup_resource_owned("class")
