"""LLVM codegen for container-neutral runtime type descriptors (``type_desc[T]()``).

Each concrete type ``T`` emits at most one module-internal constant 48-byte
descriptor::

    { i64 size, i64 align, ptr copy_init_fn, ptr drop_fn, ptr hash_fn, ptr eq_fn }

All generated symbols use the ``__std_typedesc_`` / ``__std_td_`` prefixes so
they stay outside the reserved ``cy_`` / ``__cy_typeinfo_`` runtime namespaces
enforced by ``cyc.support_runtime_policy``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Final, Protocol, cast

from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.class_value_copy import class_has_unhandled_custom_assign
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    ir_integer_width,
    ir_value_type,
    optional_ir_pointer_pointee,
    resolve_class_callback_overload,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
)
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.codegen.list_container_contracts import resolved_array_size
from cyc.codegen.list_container_host import ListContainerHost
from cyc.codegen.llvm_type_contracts import (
    LLVMArrayTypeLike,
    LLVMLiteralStructTypeLike,
)
from cyc.codegen.variant_codegen_contracts import (
    normalize_variant_member_callable_storage_abis,
)
from cyc.hir.call_resolution import lookup_method_overloads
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
    HirPtrType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_identity import semantic_type_spelling
from cyc.hir.type_normalization import normalize_variant_family_type
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
)
from cyc.mir.eh import DEFAULT_EH_PERSONALITY
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = [
    "STD_TYPE_DESC_FIELD_COUNT",
    "TYPE_DESC_INVOKE_SYMBOLS",
    "TypeDescriptorCodegenHost",
    "emit_type_descriptor_pointer",
    "ensure_libc_mem_function",
    "ensure_type_desc_invoke_helper",
    "llvm_type_size_and_align",
]

STD_TYPE_DESC_FIELD_COUNT: Final[int] = 6

# Exact signed int64 representation of standard 64-bit FNV-1a offset basis 0xcbf29ce484222325.
_FNV1A_OFFSET_BASIS_I64: Final[int] = -3750763034362895579
_FNV1A_PRIME_I64: Final[int] = 1099511628211
_CANONICAL_F32_NAN_BITS: Final[int] = 0x7FC00000
_CANONICAL_F64_NAN_BITS: Final[int] = 0x7FF8000000000000

TYPE_DESC_INVOKE_SYMBOLS: Final[Mapping[str, str]] = {
    "copy_init": "__std_td_invoke_copy_init",
    "drop": "__std_td_invoke_drop",
    "hash": "__std_td_invoke_hash",
    "eq": "__std_td_invoke_eq",
}

_INTEGER_PRIMITIVES: Final[frozenset[PrimitiveKind]] = frozenset(
    {
        PrimitiveKind.INT8,
        PrimitiveKind.INT16,
        PrimitiveKind.INT32,
        PrimitiveKind.INT64,
        PrimitiveKind.UINT8,
        PrimitiveKind.UINT16,
        PrimitiveKind.UINT32,
        PrimitiveKind.UINT64,
    }
)


class TypeDescriptorCodegenHost(Protocol):
    """Narrow codegen host contract required to emit runtime type descriptors."""

    _void: object
    _int1: object
    _int8: object
    _int16: object
    _int32: object
    _int64: object
    _float: object
    _double: object
    _str_type: object
    _builder: object
    _func_cache: dict[str, object]
    _hir_class_map: dict[str, HirClass]
    _class_types: dict[str, object]
    _external_dependency_value_type_origins: dict[str, str]

    def _ptr_to(self, typ: object) -> object: ...
    def _struct_type(self, elements: list[object]) -> object: ...
    def _fn_type(self, ret: object, args: Sequence[object]) -> object: ...
    def _const(self, typ: object, value: object) -> ContainerIRValueLike: ...
    def _const_i1(self, value: int) -> ContainerIRValueLike: ...
    def _const_i32(self, value: int) -> ContainerIRValueLike: ...
    def _const_i64(self, value: int) -> ContainerIRValueLike: ...
    def _null(self, typ: object) -> ContainerIRValueLike: ...
    def _bitcast_value(self, value: object, target_type: object) -> ContainerIRValueLike: ...
    def _global_variable(self, name: str, typ: object) -> ContainerIRValueLike: ...
    def _find_global(self, name: str) -> object | None: ...
    def _get_global(self, name: str) -> object: ...
    def _set_linkage(self, value: object, linkage: str) -> None: ...
    def _set_global_constant(self, global_value: object, is_constant: bool) -> None: ...
    def _set_initializer(self, global_value: object, initializer: object) -> None: ...
    def _create_function(
        self, name: str, ret_type: object, arg_types: Sequence[object] = ()
    ) -> ContainerIRFunctionLike: ...
    def _create_function_from_type(self, name: str, fn_type: object) -> ContainerIRFunctionLike: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _ir_builder_at(self, block: object) -> object: ...
    def _set_codegen_builder(self, builder: object) -> None: ...
    def _position_at_end(self, block: object) -> None: ...
    def _current_block(self) -> object: ...
    def _current_function(self) -> ContainerIRFunctionLike: ...
    def _block_is_terminated(self) -> bool: ...
    def _function_args(self, function: object) -> tuple[ContainerIRValueLike, ...]: ...
    def _function_arg_types(self, function: object) -> list[object]: ...
    def _is_void_type(self, typ: object) -> bool: ...
    def _is_int_type(self, typ: object) -> bool: ...
    def _is_float32_type(self, typ: object) -> bool: ...
    def _is_float64_type(self, typ: object) -> bool: ...
    def _is_pointer_type(self, typ: object) -> bool: ...
    def _is_array_type(self, typ: object) -> bool: ...
    def _is_literal_struct_type(self, typ: object) -> bool: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _ordered_class_field_names(self, declaration: HirClass) -> list[str]: ...
    def _ordered_class_field_types(self, declaration: HirClass) -> list[HirType | None]: ...
    def _alloca(self, typ: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _load(self, pointer: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _store(self, value: object, pointer: object) -> object: ...
    def _gep(
        self, pointer: object, indices: Iterable[object], *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _bitcast(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _ptrtoint(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _zext(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _extract_value(
        self, aggregate: object, index: int, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _add(self, left: object, right: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _mul(self, left: object, right: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _xor(self, left: object, right: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _icmp_signed(
        self, operator: str, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _icmp_unsigned(
        self, operator: str, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _fcmp_ordered(
        self, operator: str, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _select(
        self,
        condition: object,
        true_value: object,
        false_value: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _phi(self, typ: object, *, name: str = "") -> object: ...
    def _branch(self, block: object) -> object: ...
    def _cbranch(self, condition: object, true_block: object, false_block: object) -> object: ...
    def _call(
        self, function: object, args: Iterable[object], *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _invoke(
        self,
        function: object,
        arguments: Iterable[object],
        normal_block: object,
        unwind_block: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _landingpad(
        self, typ: object, *, name: str = "", cleanup: bool = False
    ) -> ContainerIRValueLike: ...
    def _resume(self, value: object) -> object: ...
    def _ret(self, value: object) -> object: ...
    def _ret_void(self) -> object: ...
    def _unreachable(self) -> object: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> ContainerIRValueLike: ...
    def _eh_landingpad_type(self) -> object: ...
    def _register_extra_personality_function(
        self, func_name: str, personality_name: str
    ) -> None: ...


class _PhiLike(Protocol):
    """Minimal PHI instruction protocol for incoming branch registration."""

    def add_incoming(self, value: object, block: object) -> None:
        """Attach an incoming value from a predecessor basic block."""
        ...


def _unwrap_const(typ: HirType | None) -> HirType | None:
    while isinstance(typ, HirConstType):
        typ = typ.inner
    return typ


def _align_up(offset: int, align: int) -> int:
    if align <= 1:
        return offset
    remainder = offset % align
    return offset if remainder == 0 else offset + (align - remainder)


class _TypeDescriptorEmitter(TypeDescriptorCodegenHost, Protocol):
    """Emit ``StdTypeDesc`` constants, callbacks, and dispatch helpers on the host."""

    def descriptor_struct_type(self) -> object:
        """Return the 48-byte ``StdTypeDesc`` LLVM struct type."""
        i8_ptr = self._ptr_to(self._int8)
        return self._struct_type([self._int64, self._int64, i8_ptr, i8_ptr, i8_ptr, i8_ptr])

    def llvm_size_and_align(self, llvm_type: object) -> tuple[int, int]:
        """Compute padded target ABI ``(size, align)`` in bytes for ``llvm_type``."""
        if self._is_void_type(llvm_type):
            return 0, 1
        if self._is_int_type(llvm_type):
            byte_size = max(1, (ir_integer_width(llvm_type) + 7) // 8)
            align = 1 if byte_size <= 1 else (2 if byte_size <= 2 else (4 if byte_size <= 4 else 8))
            return byte_size, align
        if self._is_float32_type(llvm_type):
            return 4, 4
        if self._is_float64_type(llvm_type):
            return 8, 8
        if self._is_pointer_type(llvm_type):
            return 8, 8
        if self._is_array_type(llvm_type):
            array_type = cast(LLVMArrayTypeLike, llvm_type)
            elem_size, elem_align = _TypeDescriptorEmitter.llvm_size_and_align(
                self, array_type.element
            )
            return elem_size * array_type.count, elem_align
        if self._is_literal_struct_type(llvm_type):
            struct_type = cast(LLVMLiteralStructTypeLike, llvm_type)
            if not struct_type.elements:
                return 0, 1
            offset = 0
            max_align = 1
            for element in struct_type.elements:
                elem_size, elem_align = _TypeDescriptorEmitter.llvm_size_and_align(self, element)
                offset = _align_up(offset, elem_align) + elem_size
                max_align = max(max_align, elem_align)
            return _align_up(offset, max_align), max_align
        return 8, 8

    def ensure_libc_mem_fn(self, name: str) -> ContainerIRFunctionLike:
        """Lazily declare a standard libc memory helper (memcpy/memmove/memcmp)."""
        existing = self._func_cache.get(name) or self._find_global(name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        i8_ptr = self._ptr_to(self._int8)
        if name in {"memcpy", "memmove"}:
            fn = self._create_function(name, i8_ptr, [i8_ptr, i8_ptr, self._int64])
        elif name == "memcmp":
            fn = self._create_function(name, self._int32, [i8_ptr, i8_ptr, self._int64])
        else:
            raise ValueError(f"Unsupported libc memory helper: {name}")
        self._func_cache[name] = fn
        return fn

    def type_key(
        self,
        hir_type: HirType,
        storage_abi: CallableStorageAbi | None,
    ) -> str:
        """Build a stable, collision-resistant key for ``hir_type`` and ``storage_abi``."""
        spelling = semantic_type_spelling(hir_type)
        abi_tag = repr(storage_abi.describe()) if storage_abi is not None else ""
        sanitized = re.sub(r"[^0-9A-Za-z_]+", "_", spelling).strip("_")[:40] or "type"
        digest = abi_identity_hash(f"{spelling}|{abi_tag}")
        return f"{sanitized}_{digest:016x}"

    def emit_descriptor_pointer(
        self,
        hir_type: HirType | None,
        storage_abi: CallableStorageAbi | None,
    ) -> ContainerIRValueLike:
        """Emit or reuse the module-internal 48-byte ``StdTypeDesc`` global pointer."""
        i8_ptr = self._ptr_to(self._int8)
        target = _unwrap_const(hir_type)
        if target is None:
            target = HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        resolved_abi = storage_abi or clean_callable_storage_abi_for_type(
            target, classes=self._hir_class_map
        )
        key = _TypeDescriptorEmitter.type_key(self, target, resolved_abi)
        global_name = f"__std_typedesc_{key}"
        existing = self._find_global(global_name)
        if existing is not None:
            return self._bitcast(existing, i8_ptr, name=f"td_{key}")

        llvm_type = self._llvm_type_for_callable_storage_abi(target, resolved_abi)
        size_bytes, align_bytes = _TypeDescriptorEmitter.llvm_size_and_align(self, llvm_type)

        # Pre-register the constant global so recursive types can refer to it cleanly.
        desc_struct = _TypeDescriptorEmitter.descriptor_struct_type(self)
        desc_global = self._global_variable(global_name, desc_struct)
        self._set_linkage(desc_global, "internal")
        self._set_global_constant(desc_global, True)

        copy_fn = _TypeDescriptorEmitter.copy_init_callback(self, target, resolved_abi, key)
        drop_fn = _TypeDescriptorEmitter.drop_callback(self, target, resolved_abi, key)
        hash_fn = _TypeDescriptorEmitter.hash_callback(self, target, resolved_abi, key)
        eq_fn = _TypeDescriptorEmitter.eq_callback(self, target, resolved_abi, key)

        null_ptr = self._null(i8_ptr)
        copy_entry = self._bitcast_value(copy_fn, i8_ptr) if copy_fn is not None else null_ptr
        drop_entry = self._bitcast_value(drop_fn, i8_ptr) if drop_fn is not None else null_ptr
        hash_entry = self._bitcast_value(hash_fn, i8_ptr) if hash_fn is not None else null_ptr
        eq_entry = self._bitcast_value(eq_fn, i8_ptr) if eq_fn is not None else null_ptr

        initializer = self._const(
            desc_struct,
            [
                self._const_i64(size_bytes),
                self._const_i64(align_bytes),
                copy_entry,
                drop_entry,
                hash_entry,
                eq_entry,
            ],
        )
        self._set_initializer(desc_global, initializer)
        return self._bitcast(desc_global, i8_ptr, name=f"td_{key}")

    def resolve_class_method_fn(
        self,
        cls_name: str,
        method: HirFunction,
    ) -> ContainerIRFunctionLike | None:
        """Resolve an existing LLVM function for a local or external class method."""
        runtime_host = cast(ContainerRuntimeHost, cast(object, self))
        symbol = runtime_host._class_method_symbol(cls_name, method)
        existing = self._func_cache.get(symbol) or self._find_global(symbol)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        fallback_symbol = f"{cls_name}__{method.name}"
        existing = self._func_cache.get(fallback_symbol) or self._find_global(fallback_symbol)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        origin = (
            self._external_dependency_value_type_origins.get(cls_name)
            or method.provenance.origin_module_name
        )
        if not origin:
            return None
        external_symbol = f"{origin}__{cls_name}__{method.name}"
        existing = self._func_cache.get(external_symbol) or self._find_global(external_symbol)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        return None

    def resolve_class_assign_fn(
        self,
        declaration: HirClass,
    ) -> ContainerIRFunctionLike | None:
        """Resolve a two-argument ``__assign__(self, other)`` LLVM function if defined."""
        cls_name = declaration.name
        for member in (*declaration.members, *declaration.method_definitions.values()):
            if (
                not isinstance(member, HirFunction)
                or member.symbol_identity.source_name != "__assign__"
                or len(member.params) != 2
            ):
                continue
            source_param = member.params[1]
            source_type = _unwrap_const(source_param.type_annotation or source_param.resolved_type)
            if not isinstance(source_type, (HirCrefType, HirRefType)):
                continue
            inner = _unwrap_const(source_type.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name != cls_name:
                continue
            resolved = _TypeDescriptorEmitter.resolve_class_method_fn(self, cls_name, member)
            if resolved is not None and len(self._function_arg_types(resolved)) == 2:
                return resolved
            origin = (
                self._external_dependency_value_type_origins.get(cls_name)
                or member.provenance.origin_module_name
            )
            if origin:
                symbol = f"{origin}__{cls_name}__{member.name}"
                cls_ptr = self._ptr_to(self._llvm_type(HirUnresolvedType(name=cls_name)))
                fn = self._create_function(symbol, self._void, [cls_ptr, cls_ptr])
                self._func_cache[symbol] = fn
                return fn
        return None

    def type_needs_copy_init(self, typ: HirType | None, visiting: set[str]) -> bool:
        """Return whether ``typ`` requires non-trivial copy initialization instead of memcpy."""
        target = _unwrap_const(typ)
        if target is None or isinstance(
            target,
            (
                HirPrimitiveType,
                HirPtrType,
                HirRefType,
                HirCrefType,
                HirUrefType,
                HirVrefType,
            ),
        ):
            return False
        if isinstance(target, (HirFuncType, HirListType, HirIListType, HirDictType, HirSetType)):
            return True
        if isinstance(target, HirArrayType):
            return _TypeDescriptorEmitter.type_needs_copy_init(self, target.inner, visiting)
        if isinstance(target, HirTupleType):
            return any(
                _TypeDescriptorEmitter.type_needs_copy_init(self, elem, visiting)
                for elem in target.elements
            )
        if isinstance(target, (HirVariantType, HirUnionType)):
            return any(
                _TypeDescriptorEmitter.type_needs_copy_init(self, member, visiting)
                for member in target.members
            )
        if isinstance(target, HirUnresolvedType):
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            if cleanup_host._is_heap_iterator_type(target):
                return True
            declaration = self._hir_class_map.get(target.name)
            if declaration is None or target.name in visiting:
                return False
            visiting.add(target.name)
            try:
                if _TypeDescriptorEmitter.resolve_class_assign_fn(self, declaration) is not None:
                    return True
                return any(
                    _TypeDescriptorEmitter.type_needs_copy_init(self, field, visiting)
                    for field in self._ordered_class_field_types(declaration)
                )
            finally:
                visiting.remove(target.name)
        return False

    def type_needs_drop(self, typ: HirType | None, visiting: set[str]) -> bool:
        """Return whether ``typ`` requires a non-trivial destructor callback."""
        target = _unwrap_const(typ)
        if target is None or isinstance(
            target,
            (
                HirPrimitiveType,
                HirPtrType,
                HirRefType,
                HirCrefType,
                HirUrefType,
                HirVrefType,
            ),
        ):
            return False
        if isinstance(target, (HirFuncType, HirListType, HirDictType, HirSetType)):
            return True
        if isinstance(target, HirArrayType):
            return _TypeDescriptorEmitter.type_needs_drop(self, target.inner, visiting)
        if isinstance(target, HirTupleType):
            return any(
                _TypeDescriptorEmitter.type_needs_drop(self, elem, visiting)
                for elem in target.elements
            )
        if isinstance(target, (HirVariantType, HirUnionType)):
            return any(
                _TypeDescriptorEmitter.type_needs_drop(self, member, visiting)
                for member in target.members
            )
        if isinstance(target, HirUnresolvedType):
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            if cleanup_host._is_heap_iterator_type(target):
                return True
            declaration = self._hir_class_map.get(target.name)
            if declaration is None or target.name in visiting:
                return False
            visiting.add(target.name)
            try:
                if _TypeDescriptorEmitter._class_has_own_destructor(self, declaration, set()):
                    return True
                if class_has_unhandled_custom_assign(cleanup_host, target, set()):
                    return False
                return any(
                    _TypeDescriptorEmitter.type_needs_drop(self, field, visiting)
                    for field in self._ordered_class_field_types(declaration)
                )
            finally:
                visiting.remove(target.name)
        return False

    def _class_has_own_destructor(self, declaration: HirClass, visiting: set[str]) -> bool:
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
                base_decl = self._hir_class_map.get(base_name)
                if base_decl is not None and _TypeDescriptorEmitter._class_has_own_destructor(
                    self, base_decl, visiting
                ):
                    return True
            return False
        finally:
            visiting.remove(declaration.name)

    def copy_init_callback(
        self,
        hir_type: HirType,
        storage_abi: CallableStorageAbi | None,
        key: str,
    ) -> ContainerIRFunctionLike | None:
        """Emit or reuse the ``(dst, src) -> void`` copy-init callback, or ``None`` if trivial."""
        if not _TypeDescriptorEmitter.type_needs_copy_init(self, hir_type, set()):
            return None
        fn_name = f"__std_td_copy_{key}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)

        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(fn_name, self._void, [i8_ptr, i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            dst_raw, src_raw = self._function_args(wrapper)
            dst_raw.name = "dst"
            src_raw.name = "src"
            _TypeDescriptorEmitter._emit_copy_init_slot(
                self,
                wrapper,
                dst_raw,
                src_raw,
                hir_type,
                storage_abi,
            )
            if not self._block_is_terminated():
                _ = self._ret_void()
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_copy_init_slot(
        self,
        wrapper: ContainerIRFunctionLike,
        dst_raw: ContainerIRValueLike,
        src_raw: ContainerIRValueLike,
        hir_type: HirType,
        storage_abi: CallableStorageAbi | None,
    ) -> None:
        target = _unwrap_const(hir_type)
        if target is None:
            return
        i8_ptr = self._ptr_to(self._int8)
        llvm_type = self._llvm_type_for_callable_storage_abi(target, storage_abi)

        if not _TypeDescriptorEmitter.type_needs_copy_init(self, target, set()):
            if not self._is_void_type(llvm_type):
                typed_dst = self._bitcast(dst_raw, self._ptr_to(llvm_type), name="copy_triv_dst")
                typed_src = self._bitcast(src_raw, self._ptr_to(llvm_type), name="copy_triv_src")
                _ = self._store(self._load(typed_src, name="copy_triv_val"), typed_dst)
            return

        if isinstance(target, HirUnresolvedType) and target.name in self._hir_class_map:
            declaration = self._hir_class_map[target.name]
            assign_fn = _TypeDescriptorEmitter.resolve_class_assign_fn(self, declaration)
            struct_ptr_type = self._ptr_to(llvm_type)
            dst_ptr = self._bitcast(dst_raw, struct_ptr_type, name="copy_cls_dst")
            src_ptr = self._bitcast(src_raw, struct_ptr_type, name="copy_cls_src")
            if assign_fn is not None:
                # Zero destination before __assign__ so it never drops uninitialized fields.
                _ = self._store(self._null(llvm_type), dst_ptr)
                arg_types = self._function_arg_types(assign_fn)
                dst_arg = self._coerce_value_to_type(dst_ptr, arg_types[0])
                src_arg = self._coerce_value_to_type(src_ptr, arg_types[1])
                _ = self._call(assign_fn, [dst_arg, src_arg])
                return
            _TypeDescriptorEmitter._emit_class_fields_copy_init(
                self, wrapper, declaration, dst_ptr, src_ptr
            )
            return

        if isinstance(target, HirTupleType):
            _TypeDescriptorEmitter._emit_tuple_copy_init(
                self, wrapper, dst_raw, src_raw, target, storage_abi, llvm_type
            )
            return

        if isinstance(target, HirArrayType):
            _TypeDescriptorEmitter._emit_array_copy_init(
                self, wrapper, dst_raw, src_raw, target, storage_abi, llvm_type
            )
            return

        if isinstance(target, (HirVariantType, HirUnionType)):
            _TypeDescriptorEmitter._emit_variant_copy_init(
                self, wrapper, dst_raw, src_raw, target, storage_abi
            )
            return

        if isinstance(target, HirFuncType):
            call_host = cast(CallCodegenHost, cast(object, self))
            typed_dst = self._bitcast(dst_raw, self._ptr_to(llvm_type), name="copy_fn_dst")
            typed_src = self._bitcast(src_raw, self._ptr_to(llvm_type), name="copy_fn_src")
            src_val = self._load(typed_src, name="copy_fn_val")
            copied = call_host._emit_callable_copy_value(src_val, target, clean=True)
            _ = self._store(self._coerce_value_to_type(copied, llvm_type), typed_dst)
            return

        # Builtin containers (list/dict/set) and heap iterators reuse existing retain helpers.
        list_host = cast(ListContainerHost, cast(object, self))
        typed_dst = self._bitcast(dst_raw, self._ptr_to(llvm_type), name="copy_val_dst")
        typed_src = self._bitcast(src_raw, self._ptr_to(llvm_type), name="copy_val_src")
        src_val = self._load(typed_src, name="copy_val_load")
        retained = list_host._retain_value_for_container_boundary(
            src_val,
            target,
            callable_storage_abi=storage_abi,
            clean_callable=True,
        )
        pointee = optional_ir_pointer_pointee(ir_value_type(typed_dst))
        if pointee is not None and ir_value_type(retained) != pointee:
            retained = self._coerce_value_to_type(retained, pointee)
        _ = self._store(retained, typed_dst)
        _ = i8_ptr

    def _emit_rollback_invoke(
        self,
        wrapper: ContainerIRFunctionLike,
        copy_fn: ContainerIRFunctionLike,
        dst_raw: ContainerIRValueLike,
        src_raw: ContainerIRValueLike,
        cleanups: list[tuple[ContainerIRFunctionLike, ContainerIRValueLike]],
        label_tag: str,
    ) -> None:
        if not cleanups:
            _ = self._call(copy_fn, [dst_raw, src_raw])
            return
        self._register_extra_personality_function(wrapper.name, DEFAULT_EH_PERSONALITY)
        normal_block = self._append_basic_block(wrapper, f"td_copy_ok_{label_tag}")
        landing_block = self._append_basic_block(wrapper, f"td_copy_unwind_{label_tag}")
        _ = self._invoke(copy_fn, [dst_raw, src_raw], normal_block, landing_block)
        self._position_at_end(landing_block)
        exc = self._landingpad(
            self._eh_landingpad_type(),
            name=f"td_copy_exc_{label_tag}",
            cleanup=True,
        )
        for drop_fn, slot_raw in reversed(cleanups):
            _ = self._call(drop_fn, [slot_raw, self._const_i1(1)])
        _ = self._resume(exc)
        self._position_at_end(normal_block)

    def _emit_class_fields_copy_init(
        self,
        wrapper: ContainerIRFunctionLike,
        declaration: HirClass,
        dst_ptr: ContainerIRValueLike,
        src_ptr: ContainerIRValueLike,
    ) -> None:
        i8_ptr = self._ptr_to(self._int8)
        field_names = self._ordered_class_field_names(declaration)
        field_types = self._ordered_class_field_types(declaration)
        cleanups: list[tuple[ContainerIRFunctionLike, ContainerIRValueLike]] = []

        for index, (_field_name, field_type) in enumerate(
            zip(field_names, field_types, strict=True)
        ):
            src_field = self._gep(
                src_ptr, [self._const_i32(0), self._const_i32(index)], name=f"td_fsrc_{index}"
            )
            dst_field = self._gep(
                dst_ptr, [self._const_i32(0), self._const_i32(index)], name=f"td_fdst_{index}"
            )
            if field_type is None or not _TypeDescriptorEmitter.type_needs_copy_init(
                self, field_type, set()
            ):
                _ = self._store(self._load(src_field, name=f"td_fplain_{index}"), dst_field)
                continue
            field_abi = clean_callable_storage_abi_for_type(field_type)
            field_key = _TypeDescriptorEmitter.type_key(self, field_type, field_abi)
            child_copy = _TypeDescriptorEmitter.copy_init_callback(
                self, field_type, field_abi, field_key
            )
            dst_raw = self._bitcast(dst_field, i8_ptr, name=f"td_fdst_raw_{index}")
            src_raw = self._bitcast(src_field, i8_ptr, name=f"td_fsrc_raw_{index}")
            if child_copy is not None:
                _TypeDescriptorEmitter._emit_rollback_invoke(
                    self, wrapper, child_copy, dst_raw, src_raw, cleanups, f"f{index}"
                )
            child_drop = _TypeDescriptorEmitter.drop_callback(
                self, field_type, field_abi, field_key
            )
            if child_drop is not None:
                cleanups.append((child_drop, dst_raw))

    def _emit_tuple_copy_init(
        self,
        wrapper: ContainerIRFunctionLike,
        dst_raw: ContainerIRValueLike,
        src_raw: ContainerIRValueLike,
        tuple_type: HirTupleType,
        storage_abi: CallableStorageAbi | None,
        llvm_type: object,
    ) -> None:
        i8_ptr = self._ptr_to(self._int8)
        dst_ptr = self._bitcast(dst_raw, self._ptr_to(llvm_type), name="td_tup_dst")
        src_ptr = self._bitcast(src_raw, self._ptr_to(llvm_type), name="td_tup_src")
        cleanups: list[tuple[ContainerIRFunctionLike, ContainerIRValueLike]] = []

        for index, elem_type in enumerate(tuple_type.elements):
            src_elem = self._gep(
                src_ptr, [self._const_i32(0), self._const_i32(index)], name=f"td_tsrc_{index}"
            )
            dst_elem = self._gep(
                dst_ptr, [self._const_i32(0), self._const_i32(index)], name=f"td_tdst_{index}"
            )
            elem_abi = (
                storage_abi.child(f"tuple:{index}")
                if storage_abi is not None and storage_abi.kind == "tuple"
                else clean_callable_storage_abi_for_type(elem_type)
            )
            if not _TypeDescriptorEmitter.type_needs_copy_init(self, elem_type, set()):
                _ = self._store(self._load(src_elem, name=f"td_tplain_{index}"), dst_elem)
                continue
            elem_key = _TypeDescriptorEmitter.type_key(self, elem_type, elem_abi)
            child_copy = _TypeDescriptorEmitter.copy_init_callback(
                self, elem_type, elem_abi, elem_key
            )
            dst_elem_raw = self._bitcast(dst_elem, i8_ptr, name=f"td_tdst_raw_{index}")
            src_elem_raw = self._bitcast(src_elem, i8_ptr, name=f"td_tsrc_raw_{index}")
            if child_copy is not None:
                _TypeDescriptorEmitter._emit_rollback_invoke(
                    self, wrapper, child_copy, dst_elem_raw, src_elem_raw, cleanups, f"t{index}"
                )
            child_drop = _TypeDescriptorEmitter.drop_callback(self, elem_type, elem_abi, elem_key)
            if child_drop is not None:
                cleanups.append((child_drop, dst_elem_raw))

    def _emit_array_copy_init(
        self,
        wrapper: ContainerIRFunctionLike,
        dst_raw: ContainerIRValueLike,
        src_raw: ContainerIRValueLike,
        array_type: HirArrayType,
        storage_abi: CallableStorageAbi | None,
        llvm_type: object,
    ) -> None:
        i8_ptr = self._ptr_to(self._int8)
        count = resolved_array_size(array_type)
        elem_type = array_type.inner
        elem_abi = (
            storage_abi.child("array")
            if storage_abi is not None and storage_abi.kind == "array"
            else clean_callable_storage_abi_for_type(elem_type)
        )
        elem_key = _TypeDescriptorEmitter.type_key(self, elem_type, elem_abi)
        child_copy = _TypeDescriptorEmitter.copy_init_callback(self, elem_type, elem_abi, elem_key)
        child_drop = _TypeDescriptorEmitter.drop_callback(self, elem_type, elem_abi, elem_key)
        dst_ptr = self._bitcast(dst_raw, self._ptr_to(llvm_type), name="td_arr_dst")
        src_ptr = self._bitcast(src_raw, self._ptr_to(llvm_type), name="td_arr_src")

        idx_slot = self._alloca(self._int64, name="td_arr_idx")
        _ = self._store(self._const_i64(0), idx_slot)
        cond_block = self._append_basic_block(wrapper, "td_arr_cond")
        body_block = self._append_basic_block(wrapper, "td_arr_body")
        done_block = self._append_basic_block(wrapper, "td_arr_done")
        _ = self._branch(cond_block)

        self._position_at_end(cond_block)
        idx = self._load(idx_slot, name="td_arr_i")
        more = self._icmp_signed("<", idx, self._const_i64(count), name="td_arr_more")
        _ = self._cbranch(more, body_block, done_block)

        self._position_at_end(body_block)
        src_elem = self._gep(src_ptr, [self._const_i64(0), idx], name="td_arr_src_e")
        dst_elem = self._gep(dst_ptr, [self._const_i64(0), idx], name="td_arr_dst_e")
        dst_elem_raw = self._bitcast(dst_elem, i8_ptr, name="td_arr_dst_raw")
        src_elem_raw = self._bitcast(src_elem, i8_ptr, name="td_arr_src_raw")
        if child_copy is not None and child_drop is not None:
            self._register_extra_personality_function(wrapper.name, DEFAULT_EH_PERSONALITY)
            next_block = self._append_basic_block(wrapper, "td_arr_next")
            unwind_block = self._append_basic_block(wrapper, "td_arr_unwind")
            _ = self._invoke(child_copy, [dst_elem_raw, src_elem_raw], next_block, unwind_block)

            self._position_at_end(unwind_block)
            exc = self._landingpad(self._eh_landingpad_type(), name="td_arr_exc", cleanup=True)
            rb_cond = self._append_basic_block(wrapper, "td_arr_rb_cond")
            rb_body = self._append_basic_block(wrapper, "td_arr_rb_body")
            rb_done = self._append_basic_block(wrapper, "td_arr_rb_done")
            _ = self._branch(rb_cond)
            self._position_at_end(rb_cond)
            rb_i = self._load(idx_slot, name="td_arr_rb_i")
            rb_more = self._icmp_signed(">", rb_i, self._const_i64(0), name="td_arr_rb_more")
            _ = self._cbranch(rb_more, rb_body, rb_done)
            self._position_at_end(rb_body)
            rb_prev = self._add(rb_i, self._const_i64(-1), name="td_arr_rb_prev")
            _ = self._store(rb_prev, idx_slot)
            rb_elem = self._gep(dst_ptr, [self._const_i64(0), rb_prev], name="td_arr_rb_e")
            rb_raw = self._bitcast(rb_elem, i8_ptr, name="td_arr_rb_raw")
            _ = self._call(child_drop, [rb_raw, self._const_i1(1)])
            _ = self._branch(rb_cond)
            self._position_at_end(rb_done)
            _ = self._resume(exc)

            self._position_at_end(next_block)
        elif child_copy is not None:
            _ = self._call(child_copy, [dst_elem_raw, src_elem_raw])
        else:
            _ = self._store(self._load(src_elem, name="td_arr_plain"), dst_elem)

        _ = self._store(self._add(idx, self._const_i64(1), name="td_arr_inc"), idx_slot)
        _ = self._branch(cond_block)
        self._position_at_end(done_block)

    def _emit_variant_copy_init(
        self,
        wrapper: ContainerIRFunctionLike,
        dst_raw: ContainerIRValueLike,
        src_raw: ContainerIRValueLike,
        variant_type: HirVariantType | HirUnionType,
        storage_abi: CallableStorageAbi | None,
    ) -> None:
        runtime_host = cast(ContainerRuntimeHost, cast(object, self))
        original_members = tuple(variant_type.members)
        normalized = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_abis = normalize_variant_member_callable_storage_abis(
            original_members,
            variant_member_callable_storage_abis(storage_abi),
        )
        llvm_variant = runtime_host._llvm_variant_type(
            normalized, member_callable_storage_abis=member_abis
        )
        dst_var = self._bitcast(dst_raw, self._ptr_to(llvm_variant), name="td_var_dst")
        src_var = self._bitcast(src_raw, self._ptr_to(llvm_variant), name="td_var_src")
        _ = self._store(self._null(llvm_variant), dst_var)

        tag = runtime_host._load_variant_tag(src_var, "td_var_tag")
        dst_tag_ptr = self._gep(
            dst_var, [self._const_i32(0), self._const_i32(0)], name="td_var_dst_tag"
        )
        _ = self._store(tag, dst_tag_ptr)

        done_block = self._append_basic_block(wrapper, "td_var_copy_done")
        current_block = self._current_block()
        for index, member_type in enumerate(normalized.members):
            case_block = self._append_basic_block(wrapper, f"td_var_copy_case_{index}")
            next_block = (
                self._append_basic_block(wrapper, f"td_var_copy_next_{index}")
                if index + 1 < len(normalized.members)
                else done_block
            )
            self._position_at_end(current_block)
            is_member = self._icmp_signed(
                "==", tag, self._const_i64(index), name=f"td_var_is_{index}"
            )
            _ = self._cbranch(is_member, case_block, next_block)

            self._position_at_end(case_block)
            member_abi = variant_member_callable_storage_abi(member_abis, index)
            src_member_raw = runtime_host._variant_member_i8_ptr(
                src_var, member_type, f"td_var_src_{index}", callable_storage_abi=member_abi
            )
            dst_member_raw = runtime_host._variant_member_i8_ptr(
                dst_var, member_type, f"td_var_dst_{index}", callable_storage_abi=member_abi
            )
            _TypeDescriptorEmitter._emit_copy_init_slot(
                self, wrapper, dst_member_raw, src_member_raw, member_type, member_abi
            )
            _ = self._branch(done_block)
            current_block = next_block

        self._position_at_end(done_block)

    def drop_callback(
        self,
        hir_type: HirType,
        storage_abi: CallableStorageAbi | None,
        key: str,
    ) -> ContainerIRFunctionLike | None:
        """Emit or reuse the ``(slot, active_unwind) -> void`` drop callback, or ``None``."""
        if not _TypeDescriptorEmitter.type_needs_drop(self, hir_type, set()):
            return None
        fn_name = f"__std_td_drop_{key}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)

        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        resolved_abi = storage_abi or clean_callable_storage_abi_for_type(
            hir_type, classes=self._hir_class_map
        )
        callable_abi = (
            "clean"
            if isinstance(hir_type, HirFuncType)
            or (resolved_abi is not None and resolved_abi.kind == "callable")
            else None
        )

        def select_dtor() -> ContainerIRFunctionLike | None:
            return cleanup_host._cleanup_fn_for_type(
                hir_type,
                callable_abi=callable_abi,
                callable_storage_abi=resolved_abi,
            )

        normal_dtor = select_dtor()
        if normal_dtor is None:
            return None
        active_dtor = cleanup_host._active_cleanup_variant(select_dtor) or normal_dtor

        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(fn_name, self._void, [i8_ptr, self._int1])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            slot_raw, active_flag = self._function_args(wrapper)
            slot_raw.name = "slot"
            active_flag.name = "active_unwind"
            if normal_dtor == active_dtor:
                arg = self._coerce_value_to_type(slot_raw, self._function_arg_types(normal_dtor)[0])
                _ = self._call(normal_dtor, [arg])
                _ = self._ret_void()
            else:
                active_block = self._append_basic_block(wrapper, "drop_active")
                normal_block = self._append_basic_block(wrapper, "drop_normal")
                _ = self._cbranch(active_flag, active_block, normal_block)

                self._position_at_end(active_block)
                active_arg = self._coerce_value_to_type(
                    slot_raw, self._function_arg_types(active_dtor)[0]
                )
                _ = self._call(active_dtor, [active_arg])
                _ = self._ret_void()

                self._position_at_end(normal_block)
                normal_arg = self._coerce_value_to_type(
                    slot_raw, self._function_arg_types(normal_dtor)[0]
                )
                _ = self._call(normal_dtor, [normal_arg])
                _ = self._ret_void()
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def hash_callback(
        self,
        hir_type: HirType,
        storage_abi: CallableStorageAbi | None,
        key: str,
    ) -> ContainerIRFunctionLike | None:
        """Emit or reuse the ``(slot) -> i64`` hash callback, or ``None`` if unhashable."""
        target = _unwrap_const(hir_type)
        if target is None:
            return None
        fn_name = f"__std_td_hash_{key}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)

        if isinstance(target, HirPrimitiveType):
            if target.kind in _INTEGER_PRIMITIVES or target.kind in {
                PrimitiveKind.BOOL,
                PrimitiveKind.FLOAT32,
                PrimitiveKind.FLOAT64,
                PrimitiveKind.STR,
                PrimitiveKind.NONETYPE,
            }:
                return _TypeDescriptorEmitter._emit_primitive_hash_callback(
                    self, target.kind, fn_name
                )
            return None

        if isinstance(target, (HirPtrType, HirUrefType)):
            return _TypeDescriptorEmitter._emit_pointer_hash_callback(self, fn_name)

        if isinstance(target, HirUnresolvedType) and target.name in self._hir_class_map:
            return _TypeDescriptorEmitter._emit_class_hash_callback(self, target.name, fn_name)

        if isinstance(target, HirTupleType):
            return _TypeDescriptorEmitter._emit_tuple_hash_callback(
                self, target, storage_abi, fn_name
            )

        if isinstance(target, (HirVariantType, HirUnionType)):
            return _TypeDescriptorEmitter._emit_variant_hash_callback(
                self, target, storage_abi, fn_name
            )

        return None

    def _emit_fnv1a_bytes_loop(
        self,
        bytes_ptr: ContainerIRValueLike,
        byte_len: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        func = self._current_function()
        start_block = self._current_block()
        loop_block = self._append_basic_block(func, f"{name}_loop")
        body_block = self._append_basic_block(func, f"{name}_body")
        done_block = self._append_basic_block(func, f"{name}_done")
        _ = self._branch(loop_block)

        self._position_at_end(loop_block)
        idx = cast(_PhiLike, self._phi(self._int64, name=f"{name}_idx"))
        acc = cast(_PhiLike, self._phi(self._int64, name=f"{name}_acc"))
        idx.add_incoming(self._const_i64(0), start_block)
        acc.add_incoming(self._const_i64(_FNV1A_OFFSET_BASIS_I64), start_block)
        done = self._icmp_signed(">=", idx, byte_len, name=f"{name}_done_cmp")
        _ = self._cbranch(done, done_block, body_block)

        self._position_at_end(body_block)
        bptr = self._gep(bytes_ptr, [idx], name=f"{name}_bptr")
        byte_val = self._load(bptr, name=f"{name}_byte")
        byte64 = self._zext(byte_val, self._int64, name=f"{name}_byte64")
        mixed = self._xor(acc, byte64, name=f"{name}_mix")
        next_acc = self._mul(mixed, self._const_i64(_FNV1A_PRIME_I64), name=f"{name}_next_acc")
        next_idx = self._add(idx, self._const_i64(1), name=f"{name}_next_idx")
        idx.add_incoming(next_idx, body_block)
        acc.add_incoming(next_acc, body_block)
        _ = self._branch(loop_block)

        self._position_at_end(done_block)
        is_zero = self._icmp_signed("==", acc, self._const_i64(0), name=f"{name}_is_zero")
        return self._select(is_zero, self._const_i64(1), acc, name=f"{name}_nz")

    def _emit_primitive_hash_callback(
        self,
        kind: PrimitiveKind,
        fn_name: str,
    ) -> ContainerIRFunctionLike:
        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(fn_name, self._int64, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            raw_ptr = self._function_args(wrapper)[0]
            raw_ptr.name = "slot"

            if kind == PrimitiveKind.NONETYPE:
                _ = self._ret(self._const_i64(_FNV1A_OFFSET_BASIS_I64))
            elif kind == PrimitiveKind.BOOL:
                typed_ptr = self._bitcast(raw_ptr, self._ptr_to(self._int1), name="bool_ptr")
                bval = self._load(typed_ptr, name="bool_val")
                byte_val = self._zext(bval, self._int8, name="bool_byte")
                tmp = self._alloca(self._int8, name="bool_tmp")
                _ = self._store(byte_val, tmp)
                hashed = _TypeDescriptorEmitter._emit_fnv1a_bytes_loop(
                    self, tmp, self._const_i64(1), "bool_hash"
                )
                _ = self._ret(hashed)
            elif kind in _INTEGER_PRIMITIVES:
                llvm_int = self._llvm_type(HirPrimitiveType(kind=kind))
                size_bytes, _ = _TypeDescriptorEmitter.llvm_size_and_align(self, llvm_int)
                hashed = _TypeDescriptorEmitter._emit_fnv1a_bytes_loop(
                    self, raw_ptr, self._const_i64(size_bytes), "int_hash"
                )
                _ = self._ret(hashed)
            elif kind in {PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64}:
                is_f32 = kind == PrimitiveKind.FLOAT32
                fp_type = self._float if is_f32 else self._double
                bits_type = self._int32 if is_f32 else self._int64
                byte_count = 4 if is_f32 else 8
                nan_const = (
                    self._const_i32(_CANONICAL_F32_NAN_BITS)
                    if is_f32
                    else self._const_i64(_CANONICAL_F64_NAN_BITS)
                )
                zero_bits = self._const_i32(0) if is_f32 else self._const_i64(0)
                typed_ptr = self._bitcast(raw_ptr, self._ptr_to(fp_type), name="fp_ptr")
                fp_val = self._load(typed_ptr, name="fp_val")
                is_ordered = self._fcmp_ordered("==", fp_val, fp_val, name="fp_ordered")
                is_zero = self._fcmp_ordered(
                    "==", fp_val, self._const(fp_type, 0.0), name="fp_zero"
                )
                bits_slot = self._alloca(fp_type, name="fp_bits_slot")
                _ = self._store(fp_val, bits_slot)
                raw_bits = self._load(
                    self._bitcast(bits_slot, self._ptr_to(bits_type), name="fp_bits_ptr"),
                    name="fp_raw_bits",
                )
                no_neg_zero = self._select(is_zero, zero_bits, raw_bits, name="fp_no_neg_zero")
                canonical = self._select(is_ordered, no_neg_zero, nan_const, name="fp_canonical")
                norm_slot = self._alloca(bits_type, name="fp_norm_slot")
                _ = self._store(canonical, norm_slot)
                norm_bytes = self._bitcast(norm_slot, i8_ptr, name="fp_norm_bytes")
                hashed = _TypeDescriptorEmitter._emit_fnv1a_bytes_loop(
                    self, norm_bytes, self._const_i64(byte_count), "fp_hash"
                )
                _ = self._ret(hashed)
            elif kind == PrimitiveKind.STR:
                str_ptr = self._bitcast(raw_ptr, self._ptr_to(self._str_type), name="str_ptr")
                str_val = self._load(str_ptr, name="str_val")
                data = self._extract_value(str_val, 0, name="str_data")
                length = self._extract_value(str_val, 1, name="str_len")
                hashed = _TypeDescriptorEmitter._emit_fnv1a_bytes_loop(
                    self, data, length, "str_hash"
                )
                _ = self._ret(hashed)
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_pointer_hash_callback(self, fn_name: str) -> ContainerIRFunctionLike:
        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(fn_name, self._int64, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            raw_ptr = self._function_args(wrapper)[0]
            hashed = _TypeDescriptorEmitter._emit_fnv1a_bytes_loop(
                self, raw_ptr, self._const_i64(8), "ptr_hash"
            )
            _ = self._ret(hashed)
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_class_hash_callback(
        self, cls_name: str, fn_name: str
    ) -> ContainerIRFunctionLike | None:
        cls = self._hir_class_map.get(cls_name)
        overloads = lookup_method_overloads(cls, "__hash__", self._hir_class_map)
        if overloads is None:
            return None
        runtime_host = cast(ContainerRuntimeHost, cast(object, self))
        method = resolve_class_callback_overload(overloads, [], runtime_host._codegen_types_equal)
        if method is None:
            return None
        real_fn = _TypeDescriptorEmitter.resolve_class_method_fn(self, cls_name, method)
        if real_fn is None:
            origin = (
                self._external_dependency_value_type_origins.get(cls_name)
                or method.provenance.origin_module_name
            )
            if not origin:
                return None
            symbol = f"{origin}__{cls_name}__{method.name}"
            cls_ptr = self._ptr_to(self._llvm_type(HirUnresolvedType(name=cls_name)))
            real_fn = self._create_function(symbol, self._int64, [cls_ptr])
            self._func_cache[symbol] = real_fn

        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(fn_name, self._int64, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            raw_ptr = self._function_args(wrapper)[0]
            typed_obj = self._bitcast(raw_ptr, self._function_arg_types(real_fn)[0], name="obj")
            raw_hash = self._coerce_value_to_type(self._call(real_fn, [typed_obj]), self._int64)
            is_zero = self._icmp_signed("==", raw_hash, self._const_i64(0), name="cls_hash_z")
            _ = self._ret(self._select(is_zero, self._const_i64(1), raw_hash, name="cls_hash_nz"))
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_tuple_hash_callback(
        self,
        tuple_type: HirTupleType,
        storage_abi: CallableStorageAbi | None,
        fn_name: str,
    ) -> ContainerIRFunctionLike | None:
        elem_callbacks: list[ContainerIRFunctionLike] = []
        for index, elem_type in enumerate(tuple_type.elements):
            elem_abi = (
                storage_abi.child(f"tuple:{index}")
                if storage_abi is not None and storage_abi.kind == "tuple"
                else clean_callable_storage_abi_for_type(elem_type)
            )
            elem_key = _TypeDescriptorEmitter.type_key(self, elem_type, elem_abi)
            elem_hash = _TypeDescriptorEmitter.hash_callback(self, elem_type, elem_abi, elem_key)
            if elem_hash is None:
                return None
            elem_callbacks.append(elem_hash)

        i8_ptr = self._ptr_to(self._int8)
        llvm_tuple = self._llvm_type_for_callable_storage_abi(tuple_type, storage_abi)
        wrapper = self._create_function(fn_name, self._int64, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            raw_ptr = self._function_args(wrapper)[0]
            tup_ptr = self._bitcast(raw_ptr, self._ptr_to(llvm_tuple), name="tup")
            acc: ContainerIRValueLike = self._const_i64(_FNV1A_OFFSET_BASIS_I64)
            for index, elem_fn in enumerate(elem_callbacks):
                elem_ptr = self._gep(
                    tup_ptr, [self._const_i32(0), self._const_i32(index)], name=f"tup_e_{index}"
                )
                elem_raw = self._bitcast(elem_ptr, i8_ptr, name=f"tup_e_raw_{index}")
                elem_h = self._call(elem_fn, [elem_raw], name=f"tup_eh_{index}")
                acc = self._mul(
                    self._xor(acc, elem_h, name=f"tup_mix_{index}"),
                    self._const_i64(_FNV1A_PRIME_I64),
                    name=f"tup_acc_{index}",
                )
            is_zero = self._icmp_signed("==", acc, self._const_i64(0), name="tup_hash_z")
            _ = self._ret(self._select(is_zero, self._const_i64(1), acc, name="tup_hash_nz"))
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_variant_hash_callback(
        self,
        variant_type: HirVariantType | HirUnionType,
        storage_abi: CallableStorageAbi | None,
        fn_name: str,
    ) -> ContainerIRFunctionLike | None:
        runtime_host = cast(ContainerRuntimeHost, cast(object, self))
        original_members = tuple(variant_type.members)
        normalized = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_abis = normalize_variant_member_callable_storage_abis(
            original_members,
            variant_member_callable_storage_abis(storage_abi),
        )
        member_hashes: list[ContainerIRFunctionLike] = []
        for index, member_type in enumerate(normalized.members):
            member_abi = variant_member_callable_storage_abi(member_abis, index)
            member_key = _TypeDescriptorEmitter.type_key(self, member_type, member_abi)
            member_fn = _TypeDescriptorEmitter.hash_callback(
                self, member_type, member_abi, member_key
            )
            if member_fn is None:
                return None
            member_hashes.append(member_fn)

        i8_ptr = self._ptr_to(self._int8)
        llvm_variant = runtime_host._llvm_variant_type(
            normalized, member_callable_storage_abis=member_abis
        )
        wrapper = self._create_function(fn_name, self._int64, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            raw_ptr = self._function_args(wrapper)[0]
            var_ptr = self._bitcast(raw_ptr, self._ptr_to(llvm_variant), name="var")
            tag = runtime_host._load_variant_tag(var_ptr, "var_htag")
            done_block = self._append_basic_block(wrapper, "var_hash_done")
            incoming: list[tuple[ContainerIRValueLike, object]] = []
            current_block = self._current_block()

            for index, (member_type, member_fn) in enumerate(
                zip(normalized.members, member_hashes, strict=True)
            ):
                case_block = self._append_basic_block(wrapper, f"var_h_case_{index}")
                next_block = (
                    self._append_basic_block(wrapper, f"var_h_next_{index}")
                    if index + 1 < len(normalized.members)
                    else None
                )
                self._position_at_end(current_block)
                is_member = self._icmp_signed(
                    "==", tag, self._const_i64(index), name=f"var_h_is_{index}"
                )
                _ = self._cbranch(is_member, case_block, next_block or case_block)

                self._position_at_end(case_block)
                member_abi = variant_member_callable_storage_abi(member_abis, index)
                member_raw = runtime_host._variant_member_i8_ptr(
                    var_ptr, member_type, f"var_hm_{index}", callable_storage_abi=member_abi
                )
                mh = self._call(member_fn, [member_raw], name=f"var_mh_{index}")
                tagged = self._xor(
                    mh,
                    self._const_i64((index + 1) * _FNV1A_PRIME_I64),
                    name=f"var_tagged_{index}",
                )
                _ = self._branch(done_block)
                incoming.append((tagged, self._current_block()))
                if next_block is not None:
                    current_block = next_block

            self._position_at_end(done_block)
            phi = cast(_PhiLike, self._phi(self._int64, name="var_h_phi"))
            for val, blk in incoming:
                phi.add_incoming(val, blk)
            is_zero = self._icmp_signed("==", phi, self._const_i64(0), name="var_h_z")
            _ = self._ret(self._select(is_zero, self._const_i64(1), phi, name="var_h_nz"))
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def eq_callback(
        self,
        hir_type: HirType,
        storage_abi: CallableStorageAbi | None,
        key: str,
    ) -> ContainerIRFunctionLike | None:
        """Emit or reuse the ``(lhs, rhs) -> i1`` equality callback, or ``None`` if unavailable."""
        target = _unwrap_const(hir_type)
        if target is None:
            return None
        fn_name = f"__std_td_eq_{key}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)

        if isinstance(target, HirPrimitiveType):
            if target.kind in _INTEGER_PRIMITIVES or target.kind in {
                PrimitiveKind.BOOL,
                PrimitiveKind.FLOAT32,
                PrimitiveKind.FLOAT64,
                PrimitiveKind.STR,
                PrimitiveKind.NONETYPE,
            }:
                return _TypeDescriptorEmitter._emit_primitive_eq_callback(
                    self, target.kind, fn_name
                )
            return None

        if isinstance(target, (HirPtrType, HirUrefType)):
            return _TypeDescriptorEmitter._emit_pointer_eq_callback(self, fn_name)

        if isinstance(target, HirUnresolvedType) and target.name in self._hir_class_map:
            return _TypeDescriptorEmitter._emit_class_eq_callback(self, target.name, fn_name)

        if isinstance(target, HirTupleType):
            return _TypeDescriptorEmitter._emit_tuple_eq_callback(
                self, target, storage_abi, fn_name
            )

        if isinstance(target, (HirVariantType, HirUnionType)):
            return _TypeDescriptorEmitter._emit_variant_eq_callback(
                self, target, storage_abi, fn_name
            )

        if isinstance(target, HirArrayType):
            return _TypeDescriptorEmitter._emit_array_eq_callback(
                self, target, storage_abi, fn_name
            )

        return None

    def _emit_primitive_eq_callback(
        self,
        kind: PrimitiveKind,
        fn_name: str,
    ) -> ContainerIRFunctionLike:
        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(fn_name, self._int1, [i8_ptr, i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            lhs_raw, rhs_raw = self._function_args(wrapper)
            lhs_raw.name = "lhs"
            rhs_raw.name = "rhs"

            if kind == PrimitiveKind.NONETYPE:
                _ = self._ret(self._const_i1(1))
            elif kind in _INTEGER_PRIMITIVES or kind == PrimitiveKind.BOOL:
                llvm_int = self._llvm_type(HirPrimitiveType(kind=kind))
                lhs = self._load(self._bitcast(lhs_raw, self._ptr_to(llvm_int)), name="lhs_v")
                rhs = self._load(self._bitcast(rhs_raw, self._ptr_to(llvm_int)), name="rhs_v")
                _ = self._ret(self._icmp_unsigned("==", lhs, rhs, name="int_eq"))
            elif kind in {PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64}:
                fp_type = self._float if kind == PrimitiveKind.FLOAT32 else self._double
                lhs = self._load(self._bitcast(lhs_raw, self._ptr_to(fp_type)), name="lhs_fp")
                rhs = self._load(self._bitcast(rhs_raw, self._ptr_to(fp_type)), name="rhs_fp")
                _ = self._ret(self._fcmp_ordered("==", lhs, rhs, name="fp_eq"))
            elif kind == PrimitiveKind.STR:
                lhs = self._load(self._bitcast(lhs_raw, self._ptr_to(self._str_type)), name="ls")
                rhs = self._load(self._bitcast(rhs_raw, self._ptr_to(self._str_type)), name="rs")
                l_data = self._extract_value(lhs, 0, name="l_data")
                l_len = self._extract_value(lhs, 1, name="l_len")
                r_data = self._extract_value(rhs, 0, name="r_data")
                r_len = self._extract_value(rhs, 1, name="r_len")
                same_len = self._icmp_signed("==", l_len, r_len, name="str_same_len")
                check_empty = self._append_basic_block(wrapper, "str_eq_empty")
                cmp_bytes = self._append_basic_block(wrapper, "str_eq_bytes")
                ret_false = self._append_basic_block(wrapper, "str_eq_false")
                ret_true = self._append_basic_block(wrapper, "str_eq_true")
                _ = self._cbranch(same_len, check_empty, ret_false)

                self._position_at_end(check_empty)
                is_empty = self._icmp_signed("==", l_len, self._const_i64(0), name="str_empty")
                _ = self._cbranch(is_empty, ret_true, cmp_bytes)

                self._position_at_end(cmp_bytes)
                memcmp_fn = _TypeDescriptorEmitter.ensure_libc_mem_fn(self, "memcmp")
                cmp_res = self._call(memcmp_fn, [l_data, r_data, l_len], name="str_memcmp")
                _ = self._ret(self._icmp_signed("==", cmp_res, self._const_i32(0), name="str_eq"))

                self._position_at_end(ret_false)
                _ = self._ret(self._const_i1(0))
                self._position_at_end(ret_true)
                _ = self._ret(self._const_i1(1))
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_pointer_eq_callback(self, fn_name: str) -> ContainerIRFunctionLike:
        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(fn_name, self._int1, [i8_ptr, i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            lhs_raw, rhs_raw = self._function_args(wrapper)
            lhs = self._load(self._bitcast(lhs_raw, self._ptr_to(i8_ptr)), name="lhs_p")
            rhs = self._load(self._bitcast(rhs_raw, self._ptr_to(i8_ptr)), name="rhs_p")
            _ = self._ret(self._icmp_unsigned("==", lhs, rhs, name="ptr_eq"))
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_class_eq_callback(
        self, cls_name: str, fn_name: str
    ) -> ContainerIRFunctionLike | None:
        cls = self._hir_class_map.get(cls_name)
        overloads = lookup_method_overloads(cls, "__eq__", self._hir_class_map)
        if overloads is None:
            return None
        runtime_host = cast(ContainerRuntimeHost, cast(object, self))
        cls_type = HirUnresolvedType(name=cls_name)
        method = resolve_class_callback_overload(
            overloads,
            [HirCrefType(inner=cls_type)],
            runtime_host._codegen_types_equal,
        )
        if method is None:
            method = resolve_class_callback_overload(
                overloads,
                [cls_type],
                runtime_host._codegen_types_equal,
            )
        if method is None:
            return None
        real_fn = _TypeDescriptorEmitter.resolve_class_method_fn(self, cls_name, method)
        if real_fn is None:
            origin = (
                self._external_dependency_value_type_origins.get(cls_name)
                or method.provenance.origin_module_name
            )
            if not origin:
                return None
            symbol = f"{origin}__{cls_name}__{method.name}"
            cls_ptr = self._ptr_to(self._llvm_type(cls_type))
            real_fn = self._create_function(symbol, self._int1, [cls_ptr, cls_ptr])
            self._func_cache[symbol] = real_fn

        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(fn_name, self._int1, [i8_ptr, i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            lhs_raw, rhs_raw = self._function_args(wrapper)
            arg_types = self._function_arg_types(real_fn)
            typed_lhs = self._bitcast(lhs_raw, arg_types[0], name="lhs_obj")
            typed_rhs = self._bitcast(rhs_raw, arg_types[1], name="rhs_obj")
            res = self._call(real_fn, [typed_lhs, typed_rhs], name="cls_eq_res")
            _ = self._ret(self._coerce_value_to_type(res, self._int1))
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_tuple_eq_callback(
        self,
        tuple_type: HirTupleType,
        storage_abi: CallableStorageAbi | None,
        fn_name: str,
    ) -> ContainerIRFunctionLike | None:
        elem_callbacks: list[ContainerIRFunctionLike] = []
        for index, elem_type in enumerate(tuple_type.elements):
            elem_abi = (
                storage_abi.child(f"tuple:{index}")
                if storage_abi is not None and storage_abi.kind == "tuple"
                else clean_callable_storage_abi_for_type(elem_type)
            )
            elem_key = _TypeDescriptorEmitter.type_key(self, elem_type, elem_abi)
            elem_eq = _TypeDescriptorEmitter.eq_callback(self, elem_type, elem_abi, elem_key)
            if elem_eq is None:
                return None
            elem_callbacks.append(elem_eq)

        i8_ptr = self._ptr_to(self._int8)
        llvm_tuple = self._llvm_type_for_callable_storage_abi(tuple_type, storage_abi)
        wrapper = self._create_function(fn_name, self._int1, [i8_ptr, i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            lhs_raw, rhs_raw = self._function_args(wrapper)
            lhs_ptr = self._bitcast(lhs_raw, self._ptr_to(llvm_tuple), name="lhs_tup")
            rhs_ptr = self._bitcast(rhs_raw, self._ptr_to(llvm_tuple), name="rhs_tup")
            false_block = self._append_basic_block(wrapper, "tup_eq_false")
            for index, elem_fn in enumerate(elem_callbacks):
                next_block = self._append_basic_block(wrapper, f"tup_eq_next_{index}")
                l_elem = self._bitcast(
                    self._gep(lhs_ptr, [self._const_i32(0), self._const_i32(index)]), i8_ptr
                )
                r_elem = self._bitcast(
                    self._gep(rhs_ptr, [self._const_i32(0), self._const_i32(index)]), i8_ptr
                )
                same = self._call(elem_fn, [l_elem, r_elem], name=f"tup_eeq_{index}")
                _ = self._cbranch(same, next_block, false_block)
                self._position_at_end(next_block)
            _ = self._ret(self._const_i1(1))
            self._position_at_end(false_block)
            _ = self._ret(self._const_i1(0))
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_array_eq_callback(
        self,
        array_type: HirArrayType,
        storage_abi: CallableStorageAbi | None,
        fn_name: str,
    ) -> ContainerIRFunctionLike | None:
        elem_abi = (
            storage_abi.child("array")
            if storage_abi is not None and storage_abi.kind == "array"
            else clean_callable_storage_abi_for_type(array_type.inner)
        )
        elem_key = _TypeDescriptorEmitter.type_key(self, array_type.inner, elem_abi)
        elem_eq = _TypeDescriptorEmitter.eq_callback(self, array_type.inner, elem_abi, elem_key)
        if elem_eq is None:
            return None

        count = resolved_array_size(array_type)
        i8_ptr = self._ptr_to(self._int8)
        llvm_arr = self._llvm_type_for_callable_storage_abi(array_type, storage_abi)
        wrapper = self._create_function(fn_name, self._int1, [i8_ptr, i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            lhs_raw, rhs_raw = self._function_args(wrapper)
            lhs_ptr = self._bitcast(lhs_raw, self._ptr_to(llvm_arr), name="lhs_arr")
            rhs_ptr = self._bitcast(rhs_raw, self._ptr_to(llvm_arr), name="rhs_arr")
            idx_slot = self._alloca(self._int64, name="arr_eq_idx")
            _ = self._store(self._const_i64(0), idx_slot)
            cond_block = self._append_basic_block(wrapper, "arr_eq_cond")
            body_block = self._append_basic_block(wrapper, "arr_eq_body")
            next_block = self._append_basic_block(wrapper, "arr_eq_next")
            false_block = self._append_basic_block(wrapper, "arr_eq_false")
            true_block = self._append_basic_block(wrapper, "arr_eq_true")
            _ = self._branch(cond_block)

            self._position_at_end(cond_block)
            idx = self._load(idx_slot, name="arr_eq_i")
            more = self._icmp_signed("<", idx, self._const_i64(count), name="arr_eq_more")
            _ = self._cbranch(more, body_block, true_block)

            self._position_at_end(body_block)
            l_elem = self._bitcast(self._gep(lhs_ptr, [self._const_i64(0), idx]), i8_ptr)
            r_elem = self._bitcast(self._gep(rhs_ptr, [self._const_i64(0), idx]), i8_ptr)
            same = self._call(elem_eq, [l_elem, r_elem], name="arr_elem_eq")
            _ = self._cbranch(same, next_block, false_block)

            self._position_at_end(next_block)
            _ = self._store(self._add(idx, self._const_i64(1)), idx_slot)
            _ = self._branch(cond_block)

            self._position_at_end(false_block)
            _ = self._ret(self._const_i1(0))
            self._position_at_end(true_block)
            _ = self._ret(self._const_i1(1))
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_variant_eq_callback(
        self,
        variant_type: HirVariantType | HirUnionType,
        storage_abi: CallableStorageAbi | None,
        fn_name: str,
    ) -> ContainerIRFunctionLike | None:
        runtime_host = cast(ContainerRuntimeHost, cast(object, self))
        original_members = tuple(variant_type.members)
        normalized = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_abis = normalize_variant_member_callable_storage_abis(
            original_members,
            variant_member_callable_storage_abis(storage_abi),
        )
        member_eqs: list[ContainerIRFunctionLike] = []
        for index, member_type in enumerate(normalized.members):
            member_abi = variant_member_callable_storage_abi(member_abis, index)
            member_key = _TypeDescriptorEmitter.type_key(self, member_type, member_abi)
            member_fn = _TypeDescriptorEmitter.eq_callback(
                self, member_type, member_abi, member_key
            )
            if member_fn is None:
                return None
            member_eqs.append(member_fn)

        i8_ptr = self._ptr_to(self._int8)
        llvm_variant = runtime_host._llvm_variant_type(
            normalized, member_callable_storage_abis=member_abis
        )
        wrapper = self._create_function(fn_name, self._int1, [i8_ptr, i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[fn_name] = wrapper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            lhs_raw, rhs_raw = self._function_args(wrapper)
            lhs_var = self._bitcast(lhs_raw, self._ptr_to(llvm_variant), name="lhs_var")
            rhs_var = self._bitcast(rhs_raw, self._ptr_to(llvm_variant), name="rhs_var")
            l_tag = runtime_host._load_variant_tag(lhs_var, "var_eq_ltag")
            r_tag = runtime_host._load_variant_tag(rhs_var, "var_eq_rtag")
            same_tag = self._icmp_signed("==", l_tag, r_tag, name="var_same_tag")
            dispatch_block = self._append_basic_block(wrapper, "var_eq_dispatch")
            false_block = self._append_basic_block(wrapper, "var_eq_false")
            done_block = self._append_basic_block(wrapper, "var_eq_done")
            _ = self._cbranch(same_tag, dispatch_block, false_block)

            self._position_at_end(false_block)
            _ = self._branch(done_block)
            incoming: list[tuple[ContainerIRValueLike, object]] = [
                (self._const_i1(0), self._current_block())
            ]

            current_block = dispatch_block
            for index, (member_type, member_fn) in enumerate(
                zip(normalized.members, member_eqs, strict=True)
            ):
                case_block = self._append_basic_block(wrapper, f"var_eq_case_{index}")
                next_block = (
                    self._append_basic_block(wrapper, f"var_eq_next_{index}")
                    if index + 1 < len(normalized.members)
                    else None
                )
                self._position_at_end(current_block)
                is_member = self._icmp_signed(
                    "==", l_tag, self._const_i64(index), name=f"var_eq_is_{index}"
                )
                _ = self._cbranch(is_member, case_block, next_block or case_block)

                self._position_at_end(case_block)
                member_abi = variant_member_callable_storage_abi(member_abis, index)
                l_member = runtime_host._variant_member_i8_ptr(
                    lhs_var, member_type, f"var_eq_l_{index}", callable_storage_abi=member_abi
                )
                r_member = runtime_host._variant_member_i8_ptr(
                    rhs_var, member_type, f"var_eq_r_{index}", callable_storage_abi=member_abi
                )
                same = self._call(member_fn, [l_member, r_member], name=f"var_meq_{index}")
                _ = self._branch(done_block)
                incoming.append((same, self._current_block()))
                if next_block is not None:
                    current_block = next_block

            self._position_at_end(done_block)
            phi = cast(_PhiLike, self._phi(self._int1, name="var_eq_phi"))
            for val, blk in incoming:
                phi.add_incoming(val, blk)
            _ = self._ret(phi)
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def ensure_invoke_helper(self, helper_key: str) -> ContainerIRFunctionLike:
        """Emit or reuse the internal indirect-dispatch thunk for ``StdTypeDesc`` operations."""
        symbol = TYPE_DESC_INVOKE_SYMBOLS[helper_key]
        existing = self._func_cache.get(symbol)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)

        i8_ptr = self._ptr_to(self._int8)
        desc_struct = _TypeDescriptorEmitter.descriptor_struct_type(self)
        desc_ptr_type = self._ptr_to(desc_struct)

        if helper_key == "copy_init":
            helper = self._create_function(symbol, self._void, [i8_ptr, i8_ptr, i8_ptr])
        elif helper_key == "drop":
            helper = self._create_function(symbol, self._void, [i8_ptr, i8_ptr, self._int1])
        elif helper_key == "hash":
            helper = self._create_function(symbol, self._int64, [i8_ptr, i8_ptr])
        elif helper_key == "eq":
            helper = self._create_function(symbol, self._int1, [i8_ptr, i8_ptr, i8_ptr])
        else:
            raise ValueError(f"Unknown type_desc invoke helper: {helper_key}")

        self._set_linkage(helper, "internal")
        self._func_cache[symbol] = helper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(helper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            args = self._function_args(helper)
            desc_typed = self._bitcast(args[0], desc_ptr_type, name="desc")

            if helper_key == "copy_init":
                dst_raw, src_raw = args[1], args[2]
                fn_slot = self._gep(desc_typed, [self._const_i32(0), self._const_i32(2)])
                fn_raw = self._load(fn_slot, name="copy_fn_raw")
                has_fn = self._icmp_unsigned("!=", fn_raw, self._null(i8_ptr), name="has_copy_fn")
                custom_blk = self._append_basic_block(helper, "custom_copy")
                triv_blk = self._append_basic_block(helper, "trivial_copy")
                memcpy_blk = self._append_basic_block(helper, "do_memcpy")
                done_blk = self._append_basic_block(helper, "done")
                _ = self._cbranch(has_fn, custom_blk, triv_blk)

                self._position_at_end(custom_blk)
                copy_fn_type = self._fn_type(self._void, [i8_ptr, i8_ptr])
                copy_fn = self._bitcast(fn_raw, self._ptr_to(copy_fn_type), name="copy_fn")
                _ = self._call(copy_fn, [dst_raw, src_raw])
                _ = self._ret_void()

                self._position_at_end(triv_blk)
                size_slot = self._gep(desc_typed, [self._const_i32(0), self._const_i32(0)])
                size_val = self._load(size_slot, name="elem_size")
                non_zero = self._icmp_signed(">", size_val, self._const_i64(0), name="size_gt_0")
                _ = self._cbranch(non_zero, memcpy_blk, done_blk)

                self._position_at_end(memcpy_blk)
                memcpy_fn = _TypeDescriptorEmitter.ensure_libc_mem_fn(self, "memcpy")
                _ = self._call(memcpy_fn, [dst_raw, src_raw, size_val])
                _ = self._branch(done_blk)

                self._position_at_end(done_blk)
                _ = self._ret_void()
            elif helper_key == "drop":
                slot_raw, active_flag = args[1], args[2]
                fn_slot = self._gep(desc_typed, [self._const_i32(0), self._const_i32(3)])
                fn_raw = self._load(fn_slot, name="drop_fn_raw")
                has_fn = self._icmp_unsigned("!=", fn_raw, self._null(i8_ptr), name="has_drop_fn")
                call_blk = self._append_basic_block(helper, "call_drop")
                done_blk = self._append_basic_block(helper, "done")
                _ = self._cbranch(has_fn, call_blk, done_blk)

                self._position_at_end(call_blk)
                drop_fn_type = self._fn_type(self._void, [i8_ptr, self._int1])
                drop_fn = self._bitcast(fn_raw, self._ptr_to(drop_fn_type), name="drop_fn")
                _ = self._call(drop_fn, [slot_raw, active_flag])
                _ = self._branch(done_blk)

                self._position_at_end(done_blk)
                _ = self._ret_void()
            elif helper_key == "hash":
                slot_raw = args[1]
                fn_slot = self._gep(desc_typed, [self._const_i32(0), self._const_i32(4)])
                fn_raw = self._load(fn_slot, name="hash_fn_raw")
                has_fn = self._icmp_unsigned("!=", fn_raw, self._null(i8_ptr), name="has_hash_fn")
                call_blk = self._append_basic_block(helper, "call_hash")
                trap_blk = self._append_basic_block(helper, "trap_no_hash")
                _ = self._cbranch(has_fn, call_blk, trap_blk)

                self._position_at_end(call_blk)
                hash_fn_type = self._fn_type(self._int64, [i8_ptr])
                hash_fn = self._bitcast(fn_raw, self._ptr_to(hash_fn_type), name="hash_fn")
                raw_h = self._call(hash_fn, [slot_raw], name="raw_h")
                is_zero = self._icmp_signed("==", raw_h, self._const_i64(0), name="h_zero")
                _ = self._ret(self._select(is_zero, self._const_i64(1), raw_h, name="h_nz"))

                self._position_at_end(trap_blk)
                _ = self._call(self._get_global("cy_panic_null_ref"), [])
                _ = self._unreachable()
            else:
                lhs_raw, rhs_raw = args[1], args[2]
                fn_slot = self._gep(desc_typed, [self._const_i32(0), self._const_i32(5)])
                fn_raw = self._load(fn_slot, name="eq_fn_raw")
                has_fn = self._icmp_unsigned("!=", fn_raw, self._null(i8_ptr), name="has_eq_fn")
                call_blk = self._append_basic_block(helper, "call_eq")
                trap_blk = self._append_basic_block(helper, "trap_no_eq")
                _ = self._cbranch(has_fn, call_blk, trap_blk)

                self._position_at_end(call_blk)
                eq_fn_type = self._fn_type(self._int1, [i8_ptr, i8_ptr])
                eq_fn = self._bitcast(fn_raw, self._ptr_to(eq_fn_type), name="eq_fn")
                res = self._call(eq_fn, [lhs_raw, rhs_raw], name="eq_res")
                _ = self._ret(res)

                self._position_at_end(trap_blk)
                _ = self._call(self._get_global("cy_panic_null_ref"), [])
                _ = self._unreachable()
        finally:
            self._set_codegen_builder(saved_builder)
        return helper


def llvm_type_size_and_align(
    host: TypeDescriptorCodegenHost,
    llvm_type: object,
) -> tuple[int, int]:
    """Return the padded target ABI ``(size, align)`` in bytes for ``llvm_type``."""

    return _TypeDescriptorEmitter.llvm_size_and_align(
        cast(_TypeDescriptorEmitter, host),
        llvm_type,
    )


def ensure_libc_mem_function(
    host: TypeDescriptorCodegenHost,
    name: str,
) -> ContainerIRFunctionLike:
    """Lazily declare ``memcpy``, ``memmove``, or ``memcmp`` in the current LLVM module."""

    return _TypeDescriptorEmitter.ensure_libc_mem_fn(
        cast(_TypeDescriptorEmitter, host),
        name,
    )


def emit_type_descriptor_pointer(
    host: TypeDescriptorCodegenHost,
    hir_type: HirType | None,
    *,
    callable_storage_abi: CallableStorageAbi | None = None,
) -> ContainerIRValueLike:
    """Emit (or reuse) the 48-byte constant ``StdTypeDesc`` global for ``hir_type``."""

    return _TypeDescriptorEmitter.emit_descriptor_pointer(
        cast(_TypeDescriptorEmitter, host),
        hir_type,
        callable_storage_abi,
    )


def ensure_type_desc_invoke_helper(
    host: TypeDescriptorCodegenHost,
    helper_key: str,
) -> ContainerIRFunctionLike:
    """Emit (or reuse) the module-internal ``StdTypeDesc`` dispatch helper for ``helper_key``."""

    return _TypeDescriptorEmitter.ensure_invoke_helper(
        cast(_TypeDescriptorEmitter, host),
        helper_key,
    )
