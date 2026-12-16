"""Generate recursive deep-copy and ownership-transfer code for class values owning managed resources."""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    ir_value_type,
    optional_ir_pointer_pointee,
)
from cyc.codegen.value_boundary_retain import ValueBoundaryRetainHost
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
    """Return the ``__assign__`` method directly defined by the class, if any."""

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
    """Return the LLVM function if the class defines an ``__assign__`` directly callable as ``(dst, src)``."""

    for member in (*declaration.members, *declaration.method_definitions.values()):
        if (
            not isinstance(member, HirFunction)
            or member.symbol_identity.source_name != "__assign__"
            or len(member.params) != 2
        ):
            continue
        source_param = member.params[1]
        source_type = _unwrap_const(
            source_param.type_annotation or source_param.resolved_type
        )
        if not isinstance(source_type, (HirCrefType, HirRefType)):
            continue
        inner = _unwrap_const(source_type.inner)
        if isinstance(inner, HirUnresolvedType) and inner.name != declaration.name:
            continue
        origin = (
            host._external_dependency_value_type_origins.get(declaration.name)
            or member.provenance.origin_module_name
            or declaration.provenance.origin_module_name
        )
        candidates: list[str] = []
        if origin:
            candidates.append(f"{origin}__{declaration.name}__{member.name}")
            candidates.append(f"{origin}__{function_abi_symbol_name(member)}")
        candidates.extend(
            (
                function_abi_symbol_name(member),
                f"{declaration.name}____assign__",
            )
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
    """Check whether the type tree contains a custom ``__assign__`` that cannot be called by the automatic copy wrapper."""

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
    """Check whether the class or its direct nominal base classes define ``__del__``."""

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
    """Recursively check whether a field or element type requires deep copy or retain on value copy."""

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
    """Generate and dispatch recursive owned-field copy helpers for class values."""

    def _class_needs_owned_copy(
        self: ContainerCleanupHost,
        hir_type: HirType | None,
        visiting: set[str] | None = None,
    ) -> bool:
        """Check whether the given type is a class value requiring deep copy of managed fields or invocation of ``__assign__``."""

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
        """Return or generate a recursive class deep-copy helper of signature ``void(i8* dst, i8* src)``."""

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
        # Cache function shell first so recursive types like list[Node]/dict[str, Node] reference the same copy helper.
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
                # Zero uninitialized stack/container target slot first to prevent user __assign__ from freeing wild pointers when overwriting managed fields.
                _ = self._store(self._null(struct_type), dst_ptr)
                arg_types = self._function_arg_types(assign_fn)
                dst_arg = self._coerce_value_to_type(dst_ptr, arg_types[0])
                src_arg = self._coerce_value_to_type(src_ptr, arg_types[1])
                _ = self._call(assign_fn, [dst_arg, src_arg])
                _ = self._ret_void()
                return wrapper

            retain_host = cast(ValueBoundaryRetainHost, cast(object, self))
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
                    retained = retain_host._retain_value_for_container_boundary(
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
                    lambda ft=field_type,
                    fsa=field_storage_abi,
                    fcc=field_clean_callable,
                    fta=field_tuple_abis: self._cleanup_fn_for_type(
                        ft,
                        callable_storage_abi=fsa,
                        callable_abi="clean" if fcc else None,
                        tuple_elem_callable_abis=fta,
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
        """Roll back already-copied fields in reverse order on the exception path when nested field copying may throw."""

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
        """Transfer an owned class value at a value boundary, or invoke recursive deep copy to produce an independent copy."""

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
        """Translate ``Opcode.CLASS_COPY`` instruction and mark the returned copy as owning the class."""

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
