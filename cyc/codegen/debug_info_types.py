"""Map Cy ``HirType`` and storage slot layouts to byte-accurate ABI-aligned DWARF ``DIType`` nodes."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import cast

from cyc.codegen.ir_backend_debug_provider import IRBackendDebugInfoProvider
from cyc.codegen.llvm_type_contracts import (
    LLVMArrayTypeLike,
    LLVMLiteralStructTypeLike,
    concrete_array_size,
)
from cyc.codegen.value_codegen_contracts import (
    ir_value_type,
    optional_pointer_pointee,
)
from cyc.codegen.variant_codegen_contracts import normalize_variant_type
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirUrefType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_identity import (
    format_cy_source_type_with_classes,
    std_class_template_name,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.ir import MirFunction, MirVar

__all__: list[str] = [
    "DebugInfoCodegenCallbacks",
    "DwarfTypeBuilder",
]

_DW_ATE_BOOLEAN: int = 0x02
_DW_ATE_FLOAT: int = 0x04
_DW_ATE_SIGNED: int = 0x05
_DW_ATE_SIGNED_CHAR: int = 0x06
_DW_ATE_UNSIGNED: int = 0x07


@dataclass(frozen=True, slots=True)
class DebugInfoCodegenCallbacks:
    """Expose narrow type and instruction-building callbacks from ``LLVMCodeGen`` to the DWARF emitter."""

    llvm_type: Callable[[HirType | None], object]
    struct_type: Callable[[list[object]], object]
    array_type: Callable[[object, int], object]
    ptr_to: Callable[[object], object]
    alloca: Callable[[object, str, object], object]
    store: Callable[[object, object, object], object]
    lookup_mir_var: Callable[[MirVar], object]
    current_block: Callable[[], object]
    current_builder: Callable[[], object | None]
    builder_current_function: Callable[[object], object]
    hir_class_map: Mapping[str, HirClass]
    class_types: Mapping[str, object]
    ordered_class_field_names: Callable[[HirClass], list[str]]
    ordered_class_field_types: Callable[[HirClass], list[HirType | None]]
    int8: object
    int64: object
    str_type: object
    vref_type: object


class DwarfTypeBuilder:
    """Construct and cache ``DIType`` nodes within a compile unit while breaking recursive class reference cycles."""

    _backend: IRBackendDebugInfoProvider
    _callbacks: DebugInfoCodegenCallbacks
    _debug_builder: object
    _default_file_scope: object
    _default_source_path: str
    _file_scope_resolver: Callable[[str], object]
    _di_type_cache: dict[str, object]
    _active_classes: set[str]

    def __init__(
        self,
        *,
        backend: IRBackendDebugInfoProvider,
        callbacks: DebugInfoCodegenCallbacks,
        debug_builder: object,
        default_file_scope: object,
        default_source_path: str,
        file_scope_resolver: Callable[[str], object],
    ) -> None:
        """Initialize the type builder bound to the current compile unit's ``DIBuilder``."""

        self._backend = backend
        self._callbacks = callbacks
        self._debug_builder = debug_builder
        self._default_file_scope = default_file_scope
        self._default_source_path = default_source_path
        self._file_scope_resolver = file_scope_resolver
        self._di_type_cache = {}
        self._active_classes = set()

    def di_type_for_storage_slot(
        self,
        *,
        var_name: str,
        slot: MirVar,
        storage_value: object,
        function: MirFunction,
    ) -> object:
        """Resolve the exact ``DIType`` from both the ``MirVar`` semantic type and its actual ``alloca`` storage form."""

        allocated_ir_type = optional_pointer_pointee(ir_value_type(storage_value))
        allocated_is_pointer = (
            allocated_ir_type is not None
            and optional_pointer_pointee(allocated_ir_type) is not None
        )
        if (
            var_name == "self"
            and function.binds_receiver
            and function.owner_type_name
        ):
            cls_di = self.di_type_for_class(function.owner_type_name)
            return self._backend.debug_pointer_type(
                self._debug_builder,
                cls_di,
                f"ref[{function.owner_type_name}]",
            )
        slot_hir = slot.type if isinstance(slot.type, HirType) else None
        if slot_hir is not None:
            if (
                isinstance(slot_hir, HirUnresolvedType)
                and slot_hir.name in self._callbacks.hir_class_map
                and allocated_is_pointer
            ):
                cls_di = self.di_type_for_class(slot_hir.name)
                return self._backend.debug_pointer_type(
                    self._debug_builder,
                    cls_di,
                    f"ref[{slot_hir.name}]",
                )
            resolved = self.di_type_for_hir_type(slot_hir)
            if resolved is not None:
                return resolved
        if slot.type_hint and slot.type_hint in self._callbacks.hir_class_map:
            cls_di = self.di_type_for_class(slot.type_hint)
            if allocated_is_pointer:
                return self._backend.debug_pointer_type(
                    self._debug_builder,
                    cls_di,
                    f"ref[{slot.type_hint}]",
                )
            return cls_di
        return self.int64_di()

    def di_type_for_hir_type(self, hir_type: HirType | None) -> object | None:
        """Recursively map a Cy ``HirType`` to a DWARF ``DIType`` byte-aligned with its ABI memory layout."""

        if hir_type is None:
            return None
        if isinstance(hir_type, HirConstType):
            return self.di_type_for_hir_type(hir_type.inner)
        if isinstance(hir_type, HirPrimitiveType):
            return self._di_type_for_primitive(hir_type.kind)

        cache_key = f"hir:{self._format_source_type(hir_type)}"
        cached = self._di_type_cache.get(cache_key)
        if cached is not None:
            return cached

        result: object | None = None
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            inner_di = self.di_type_for_hir_type(hir_type.inner)
            result = self._backend.debug_pointer_type(
                self._debug_builder,
                inner_di,
                self._format_source_type(hir_type),
            )
        elif isinstance(hir_type, HirUrefType):
            result = self._void_ptr_di("uref")
        elif isinstance(hir_type, HirVrefType):
            spelling = self._format_source_type(hir_type)
            vptr = self._void_ptr_di()
            result = self._backend.debug_struct_type(
                self._debug_builder,
                self._default_file_scope,
                f"cy_{spelling}",
                0,
                self._callbacks.vref_type,
                ("data", "vtable"),
                (vptr, vptr),
            )
        elif isinstance(hir_type, HirListType):
            result = self._di_type_for_list(hir_type)
        elif isinstance(hir_type, HirDictType):
            result = self._di_type_for_dict(hir_type)
        elif isinstance(hir_type, HirSetType):
            result = self._di_type_for_set(hir_type)
        elif isinstance(hir_type, HirTupleType):
            result = self._di_type_for_tuple(hir_type)
        elif isinstance(hir_type, HirArrayType):
            elem_di = self.di_type_for_hir_type(hir_type.inner) or self.int64_di()
            count = concrete_array_size(hir_type)
            ir_arr = self._callbacks.llvm_type(hir_type)
            result = self._backend.debug_array_type(
                self._debug_builder,
                elem_di,
                count,
                ir_arr,
            )
        elif is_variant_family_type(hir_type):
            result = self._di_type_for_variant(hir_type)
        elif (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._callbacks.hir_class_map
        ):
            result = self.di_type_for_class(hir_type.name)
        else:
            result = self.int64_di()

        if result is not None:
            self._di_type_cache[cache_key] = result
        return result

    def di_type_for_class(self, class_name: str) -> object:
        """Build a ``DICompositeType`` from ordered class field layouts, falling back to a pointer on reference cycles."""

        if class_name == "str":
            str_di = self._di_type_for_primitive(PrimitiveKind.STR)
            if str_di is not None:
                return str_di
        cache_key = f"class:{class_name}"
        cached = self._di_type_cache.get(cache_key)
        if cached is not None:
            return cached
        cls = self._callbacks.hir_class_map.get(class_name)
        ir_cls = self._callbacks.class_types.get(class_name)
        if cls is None or ir_cls is None or class_name in self._active_classes:
            return self._void_ptr_di(class_name)

        self._active_classes.add(class_name)
        try:
            std_container_di = self._di_type_for_std_container_class(cls, ir_cls)
            if std_container_di is not None:
                self._di_type_cache[cache_key] = std_container_di
                return std_container_di
            field_names = self._callbacks.ordered_class_field_names(cls)
            field_types = self._callbacks.ordered_class_field_types(cls)
            member_di_types: list[object] = []
            for idx in range(len(field_names)):
                f_type = field_types[idx] if idx < len(field_types) else None
                member_di_types.append(
                    self._di_type_for_class_field(f_type) or self.int64_di()
                )
            line = cls.span.start.line if cls.span and not cls.span.is_synthetic else 0
            src_path = (
                os.path.abspath(cls.provenance.origin_source_path)
                if cls.provenance.origin_source_path
                else self._default_source_path
            )
            created = self._backend.debug_struct_type(
                self._debug_builder,
                self._file_scope_resolver(src_path),
                class_name,
                line,
                ir_cls,
                field_names,
                member_di_types,
            )
            self._di_type_cache[cache_key] = created
            return created
        finally:
            self._active_classes.discard(class_name)

    def int64_di(self) -> object:
        """Return the ``int64`` ``DIBasicType``."""

        res = self._di_type_for_primitive(PrimitiveKind.INT64)
        if res is None:
            raise RuntimeError("failed to construct DWARF int64 basic type")
        return res

    def _di_type_for_primitive(self, kind: PrimitiveKind) -> object | None:
        if kind == PrimitiveKind.NONETYPE:
            return None
        key = f"prim:{kind.name}"
        cached = self._di_type_cache.get(key)
        if cached is not None:
            return cached

        if kind == PrimitiveKind.STR:
            char_ty = self._backend.debug_basic_type(
                self._debug_builder, "char", 8, _DW_ATE_SIGNED_CHAR
            )
            char_ptr = self._backend.debug_pointer_type(
                self._debug_builder, char_ty, "const char*"
            )
            created = self._backend.debug_struct_type(
                self._debug_builder,
                self._default_file_scope,
                "cy_str_t",
                0,
                self._callbacks.str_type,
                ("ptr", "len"),
                (char_ptr, self.int64_di()),
            )
            self._di_type_cache[key] = created
            return created

        table: dict[PrimitiveKind, tuple[str, int, int]] = {
            PrimitiveKind.INT8: ("int8", 8, _DW_ATE_SIGNED),
            PrimitiveKind.INT16: ("int16", 16, _DW_ATE_SIGNED),
            PrimitiveKind.INT32: ("int32", 32, _DW_ATE_SIGNED),
            PrimitiveKind.INT64: ("int64", 64, _DW_ATE_SIGNED),
            PrimitiveKind.UINT8: ("uint8", 8, _DW_ATE_UNSIGNED),
            PrimitiveKind.UINT16: ("uint16", 16, _DW_ATE_UNSIGNED),
            PrimitiveKind.UINT32: ("uint32", 32, _DW_ATE_UNSIGNED),
            PrimitiveKind.UINT64: ("uint64", 64, _DW_ATE_UNSIGNED),
            PrimitiveKind.FLOAT32: ("float32", 32, _DW_ATE_FLOAT),
            PrimitiveKind.FLOAT64: ("float64", 64, _DW_ATE_FLOAT),
            PrimitiveKind.BOOL: ("bool", 8, _DW_ATE_BOOLEAN),
        }
        name, bits, encoding = table[kind]
        created = self._backend.debug_basic_type(
            self._debug_builder, name, bits, encoding
        )
        self._di_type_cache[key] = created
        return created

    def _format_source_type(self, hir_type: HirType | None) -> str:
        return format_cy_source_type_with_classes(
            hir_type, self._callbacks.hir_class_map
        )

    def _di_type_for_std_container_class(
        self, cls: HirClass, ir_cls: object
    ) -> object | None:
        if not cls.is_generic_class_instance or not cls.generic_type_args:
            return None
        template_name = std_class_template_name(cls)
        if template_name == "list" and len(cls.generic_type_args) == 1:
            elem_type = cls.generic_type_args[0]
            elem_spelling = self._format_source_type(elem_type)
            elem_di = self._di_type_for_pointer_element(elem_type)
            data_ptr_di = self._backend.debug_pointer_type(
                self._debug_builder, elem_di, f"{elem_spelling}*"
            )
            i64_di = self.int64_di()
            return self._backend.debug_struct_type(
                self._debug_builder,
                self._default_file_scope,
                f"cy_list[{elem_spelling}]",
                0,
                ir_cls,
                ("data", "len", "cap"),
                (data_ptr_di, i64_di, i64_di),
            )
        if template_name == "dict" and len(cls.generic_type_args) == 2:
            key_type, val_type = cls.generic_type_args[0], cls.generic_type_args[1]
            k_spell = self._format_source_type(key_type)
            v_spell = self._format_source_type(val_type)
            k_ptr = self._backend.debug_pointer_type(
                self._debug_builder,
                self._di_type_for_pointer_element(key_type),
                f"{k_spell}*",
            )
            v_ptr = self._backend.debug_pointer_type(
                self._debug_builder,
                self._di_type_for_pointer_element(val_type),
                f"{v_spell}*",
            )
            u8_ptr = self._uint8_ptr_di()
            i64_di = self.int64_di()
            return self._backend.debug_struct_type(
                self._debug_builder,
                self._default_file_scope,
                f"cy_dict[{k_spell}, {v_spell}]",
                0,
                ir_cls,
                ("keys", "values", "states", "len", "cap"),
                (k_ptr, v_ptr, u8_ptr, i64_di, i64_di),
            )
        if template_name == "set" and len(cls.generic_type_args) == 1:
            elem_type = cls.generic_type_args[0]
            e_spell = self._format_source_type(elem_type)
            e_ptr = self._backend.debug_pointer_type(
                self._debug_builder,
                self._di_type_for_pointer_element(elem_type),
                f"{e_spell}*",
            )
            u8_ptr = self._uint8_ptr_di()
            i64_di = self.int64_di()
            return self._backend.debug_struct_type(
                self._debug_builder,
                self._default_file_scope,
                f"cy_set[{e_spell}]",
                0,
                ir_cls,
                ("elems", "states", "len", "cap"),
                (e_ptr, u8_ptr, i64_di, i64_di),
            )
        return None

    def _di_type_for_list(self, hir_type: HirListType) -> object:
        elem_spelling = self._format_source_type(hir_type.inner)
        elem_di = self._di_type_for_pointer_element(hir_type.inner)
        data_ptr_di = self._backend.debug_pointer_type(
            self._debug_builder, elem_di, f"{elem_spelling}*"
        )
        u8_ptr_di = self._uint8_ptr_di()
        i64_di = self.int64_di()
        p = self._callbacks.ptr_to(self._callbacks.int8)
        i64 = self._callbacks.int64
        ir_layout = self._callbacks.struct_type([p, p, i64, i64, i64])
        storage_di = self._backend.debug_struct_type(
            self._debug_builder,
            self._default_file_scope,
            f"cy_list_storage[{elem_spelling}]",
            0,
            ir_layout,
            ("data", "elem_states", "len", "cap", "elem_size"),
            (data_ptr_di, u8_ptr_di, i64_di, i64_di, i64_di),
        )
        return self._backend.debug_pointer_type(
            self._debug_builder, storage_di, f"cy_list[{elem_spelling}]"
        )

    def _di_type_for_dict(self, hir_type: HirDictType) -> object:
        k_spell = self._format_source_type(hir_type.key)
        v_spell = self._format_source_type(hir_type.value)
        k_ptr = self._backend.debug_pointer_type(
            self._debug_builder,
            self._di_type_for_pointer_element(hir_type.key),
            f"{k_spell}*",
        )
        v_ptr = self._backend.debug_pointer_type(
            self._debug_builder,
            self._di_type_for_pointer_element(hir_type.value),
            f"{v_spell}*",
        )
        u8_ptr = self._uint8_ptr_di()
        i64_di = self.int64_di()
        p = self._callbacks.ptr_to(self._callbacks.int8)
        i64 = self._callbacks.int64
        ir_layout = self._callbacks.struct_type(
            [p, p, p, i64, i64, i64, i64, i64, p, p, p, p]
        )
        storage_di = self._backend.debug_struct_type(
            self._debug_builder,
            self._default_file_scope,
            f"cy_dict_storage[{k_spell}, {v_spell}]",
            0,
            ir_layout,
            ("keys", "values", "states", "len", "cap", "key_size", "value_size", "key_kind"),
            (k_ptr, v_ptr, u8_ptr, i64_di, i64_di, i64_di, i64_di, i64_di),
        )
        return self._backend.debug_pointer_type(
            self._debug_builder, storage_di, f"cy_dict[{k_spell}, {v_spell}]"
        )

    def _di_type_for_set(self, hir_type: HirSetType) -> object:
        e_spell = self._format_source_type(hir_type.inner)
        e_ptr = self._backend.debug_pointer_type(
            self._debug_builder,
            self._di_type_for_pointer_element(hir_type.inner),
            f"{e_spell}*",
        )
        u8_ptr = self._uint8_ptr_di()
        i64_di = self.int64_di()
        p = self._callbacks.ptr_to(self._callbacks.int8)
        i64 = self._callbacks.int64
        ir_layout = self._callbacks.struct_type([p, p, i64, i64, i64, i64, p, p, p, p])
        storage_di = self._backend.debug_struct_type(
            self._debug_builder,
            self._default_file_scope,
            f"cy_set_storage[{e_spell}]",
            0,
            ir_layout,
            ("elems", "states", "len", "cap", "elem_size", "elem_kind"),
            (e_ptr, u8_ptr, i64_di, i64_di, i64_di, i64_di),
        )
        return self._backend.debug_pointer_type(
            self._debug_builder, storage_di, f"cy_set[{e_spell}]"
        )

    def _di_type_for_tuple(self, hir_type: HirTupleType) -> object:
        try:
            ir_tuple = self._callbacks.llvm_type(hir_type)
        except TypeError:
            return self._void_ptr_di(self._format_source_type(hir_type))
        names = [f"_{idx}" for idx in range(len(hir_type.elements))]
        types = [
            self.di_type_for_hir_type(elem) or self._uint8_di()
            for elem in hir_type.elements
        ]
        return self._backend.debug_struct_type(
            self._debug_builder,
            self._default_file_scope,
            f"cy_{self._format_source_type(hir_type)}",
            0,
            ir_tuple,
            names,
            types,
        )

    def _di_type_for_variant(self, hir_type: HirType) -> object:
        normalized = normalize_variant_type(hir_type)
        for member in normalized.members:
            _ = self._di_type_for_pointer_element(member)
        try:
            ir_variant = self._callbacks.llvm_type(hir_type)
        except TypeError:
            return self._void_ptr_di(self._format_source_type(hir_type))
        struct_like = cast(LLVMLiteralStructTypeLike, ir_variant)
        payload_ir = struct_like.elements[1]
        payload_count = cast(LLVMArrayTypeLike, payload_ir).count
        payload_di = self._backend.debug_array_type(
            self._debug_builder,
            self._uint8_di(),
            payload_count,
            payload_ir,
        )
        spelling = " | ".join(self._format_source_type(m) for m in normalized.members)
        return self._backend.debug_struct_type(
            self._debug_builder,
            self._default_file_scope,
            f"cy_variant[{spelling}]",
            0,
            ir_variant,
            ("tag", "payload"),
            (self.int64_di(), payload_di),
        )

    def _di_type_for_class_field(self, field_type: HirType | None) -> object | None:
        if (
            isinstance(field_type, (HirRefType, HirCrefType))
            and isinstance(field_type.inner, HirUnresolvedType)
            and field_type.inner.name in self._active_classes
        ):
            return self._void_ptr_di(self._format_source_type(field_type))
        return self.di_type_for_hir_type(field_type)

    def _di_type_for_pointer_element(self, elem_type: HirType) -> object | None:
        if (
            isinstance(elem_type, HirUnresolvedType)
            and elem_type.name in self._active_classes
        ):
            return None
        return self.di_type_for_hir_type(elem_type)

    def _uint8_di(self) -> object:
        res = self._di_type_for_primitive(PrimitiveKind.UINT8)
        if res is None:
            raise RuntimeError("failed to construct DWARF uint8 basic type")
        return res

    def _uint8_ptr_di(self) -> object:
        cached = self._di_type_cache.get("ptr:uint8")
        if cached is not None:
            return cached
        created = self._backend.debug_pointer_type(
            self._debug_builder, self._uint8_di(), "uint8*"
        )
        self._di_type_cache["ptr:uint8"] = created
        return created

    def _void_ptr_di(self, name: str = "void*") -> object:
        key = f"void_ptr:{name}"
        cached = self._di_type_cache.get(key)
        if cached is not None:
            return cached
        created = self._backend.debug_pointer_type(self._debug_builder, None, name)
        self._di_type_cache[key] = created
        return created
