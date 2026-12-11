"""Define stable symbol naming for vref, witness table, and type-object ABIs."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import cast

from cyc.hir.nodes import HirType
from cyc.hir.type_identity import semantic_type_spelling

__all__: list[str] = [
    "INTERFACE_ABI_MANIFEST_COUNT_SYMBOL",
    "INTERFACE_ABI_MANIFEST_INDEX_SYMBOL",
    "INTERFACE_ABI_MODULE_MANIFEST_VERSION",
    "TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION",
    "TYPE_OBJECT_CONSTRUCTOR_TABLE_COUNT_SYMBOL",
    "TYPE_OBJECT_CONSTRUCTOR_TABLE_INDEX_SYMBOL",
    "TYPE_OBJECT_OWNED_RESULT_ABI_VERSION",
    "TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL",
    "TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL",
    "TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION",
    "TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL",
    "TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL",
    "TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION",
    "TYPE_OBJECT_STATIC_WITNESS_TABLE_COUNT_SYMBOL",
    "TYPE_OBJECT_STATIC_WITNESS_TABLE_INDEX_SYMBOL",
    "VREF_PROTOCOL_METHOD_NAMES",
    "VREF_WITNESS_DESCRIPTOR_ABI_VERSION",
    "VREF_WITNESS_DESCRIPTOR_COUNT_SYMBOL",
    "VREF_WITNESS_DESCRIPTOR_INDEX_SYMBOL",
    "VREF_WITNESS_LOOKUP_COUNT_SYMBOL",
    "VREF_WITNESS_LOOKUP_INDEX_SYMBOL",
    "VrefInterfaceSlotKey",
    "abi_identity_hash",
    "is_vref_protocol_method_name",
    "module_abi_symbol_component",
    "module_interface_abi_manifest_count_symbol",
    "module_interface_abi_manifest_index_symbol",
    "module_interface_abi_manifest_symbol",
    "module_type_object_constructor_table_count_symbol",
    "module_type_object_constructor_table_index_symbol",
    "module_type_object_result_layout_count_symbol",
    "module_type_object_result_layout_index_symbol",
    "module_type_object_static_witness_table_count_symbol",
    "module_type_object_static_witness_table_index_symbol",
    "module_vref_witness_descriptor_count_symbol",
    "module_vref_witness_descriptor_index_symbol",
    "type_object_constructor_argument_key",
    "type_object_constructor_helper_symbol",
    "type_object_constructor_table_symbol",
    "type_object_result_drop_symbol",
    "type_object_result_layout_symbol",
    "type_object_static_witness_table_symbol",
    "vref_symbol_component",
    "vref_unimplemented_symbol",
    "vref_wrapper_symbol",
    "vtable_clean_slots_symbol",
    "vtable_descriptor_symbol",
    "vtable_handle_symbol",
    "vtable_slots_symbol",
    "vtable_symbol",
]

type VrefInterfaceSlotKey = tuple[str, str, tuple[str, ...], str]


VREF_PROTOCOL_METHOD_NAMES = frozenset({
    "__len__",
    "__getitem__",
    "__setitem__",
    "__iter__",
    "__next__",
})

VREF_WITNESS_DESCRIPTOR_ABI_VERSION = 3
INTERFACE_ABI_MODULE_MANIFEST_VERSION = 1
INTERFACE_ABI_MANIFEST_INDEX_SYMBOL = "__cy_interface_abi_manifests"
INTERFACE_ABI_MANIFEST_COUNT_SYMBOL = "__cy_interface_abi_manifest_count"
VREF_WITNESS_DESCRIPTOR_INDEX_SYMBOL = "__cy_vref_witness_descriptors"
VREF_WITNESS_DESCRIPTOR_COUNT_SYMBOL = "__cy_vref_witness_descriptor_count"
VREF_WITNESS_LOOKUP_INDEX_SYMBOL = "__cy_vref_witness_lookup_entries"
VREF_WITNESS_LOOKUP_COUNT_SYMBOL = "__cy_vref_witness_lookup_entry_count"
TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION = 1
TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION = 1
TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION = 1
TYPE_OBJECT_OWNED_RESULT_ABI_VERSION = 1
TYPE_OBJECT_STATIC_WITNESS_TABLE_INDEX_SYMBOL = "__cy_type_object_static_witness_tables"
TYPE_OBJECT_STATIC_WITNESS_TABLE_COUNT_SYMBOL = "__cy_type_object_static_witness_table_count"
TYPE_OBJECT_CONSTRUCTOR_TABLE_INDEX_SYMBOL = "__cy_type_object_constructor_tables"
TYPE_OBJECT_CONSTRUCTOR_TABLE_COUNT_SYMBOL = "__cy_type_object_constructor_table_count"
TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL = "__cy_type_object_result_layouts"
TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL = "__cy_type_object_result_layout_count"
TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL = "cy_type_object_owned_result_alloc"
TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL = "cy_type_object_owned_result_destroy"


def is_vref_protocol_method_name(name: str | None) -> bool:
    """Return whether a name is a reserved method of the vref protocol."""

    return bool(name in VREF_PROTOCOL_METHOD_NAMES)


def vref_symbol_component(text: str) -> str:
    """Normalize an arbitrary name into a component suitable for embedding in an ABI symbol."""

    return "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in text)


def module_abi_symbol_component(module_name: str) -> str:
    """Return the ABI symbol fragment for a module name."""

    return vref_symbol_component(module_name or "module")


def abi_identity_hash(text: str) -> int:
    """Compute a stable non-negative ABI identity hash."""

    digest = hashlib.blake2b(text.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "little") & 0x7fff_ffff_ffff_ffff


def vtable_symbol(actual_name: str, target_name: str) -> str:
    """Build the vtable symbol for a concrete type implementing a target interface."""

    actual = vref_symbol_component(actual_name)
    target = vref_symbol_component(target_name)
    return f"__cy_vtable_{actual}_as_{target}"


def vtable_slots_symbol(vtable_name: str) -> str:
    """Build the vtable slot array symbol."""

    return f"{vtable_name}_slots"


def vtable_clean_slots_symbol(vtable_name: str) -> str:
    """Build the clean-callable vtable slot array symbol."""

    return f"{vtable_name}_clean_slots"


def vtable_descriptor_symbol(vtable_name: str) -> str:
    """Build the vtable descriptor symbol."""

    return f"{vtable_name}_descriptor"


def vtable_handle_symbol(
    *, module_name: str, target_key_hash: int, actual_type_id: int
) -> str:
    """Build the module-local vref witness vtable handle symbol."""

    module = module_abi_symbol_component(module_name)
    return f"__cy_vref_witness_vtable_{module}_{target_key_hash}_{actual_type_id}"


def type_object_static_witness_table_symbol(
    *, target_name: str, method_name: str, ordinal: int
) -> str:
    """Build the type-object static witness table symbol."""

    target = vref_symbol_component(target_name)
    method = vref_symbol_component(method_name)
    return f"__cy_type_object_static_witness_{target}_{method}_{ordinal}"


def type_object_constructor_table_symbol(*, target_name: str, ordinal: int) -> str:
    """Build the type-object constructor witness table symbol."""

    target = vref_symbol_component(target_name)
    return f"__cy_type_object_constructor_witness_{target}_{ordinal}"


def type_object_constructor_argument_key(arg_types: Sequence[object]) -> str:
    """Build the stable parameter ABI key used by type-object constructor overloads."""

    arg_items = tuple(_constructor_argument_spelling(arg_type) for arg_type in arg_types)
    if not arg_items:
        return "noargs"
    arg_text = "|".join(arg_items)
    return f"args_{abi_identity_hash(arg_text):016x}"


def _constructor_argument_spelling(value: object) -> str:
    if isinstance(value, HirType):
        return semantic_type_spelling(value)
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace("'", "\\'")
        return f"'{escaped}'"
    if isinstance(value, tuple):
        tuple_items = cast(tuple[object, ...], value)
        items = ", ".join(
            _constructor_argument_spelling(item) for item in tuple_items
        )
        suffix = "," if len(tuple_items) == 1 else ""
        return f"({items}{suffix})"
    if isinstance(value, list):
        items = ", ".join(
            _constructor_argument_spelling(item)
            for item in cast(list[object], value)
        )
        return f"[{items}]"
    raise TypeError(
        f"unsupported type-object constructor argument key: {type(value).__name__}"
    )


def type_object_constructor_helper_symbol(
    *, module_name: str, actual_name: str, arg_key: str
) -> str:
    """Build the type-object constructor boxing helper symbol."""

    module = module_abi_symbol_component(module_name)
    actual = vref_symbol_component(actual_name)
    args = vref_symbol_component(arg_key or "noargs")
    return f"__cy_type_object_constructor_box_{module}_{actual}_{args}"


def type_object_result_layout_symbol(*, module_name: str, actual_name: str) -> str:
    """Build the type-object owned result layout symbol."""

    module = module_abi_symbol_component(module_name)
    actual = vref_symbol_component(actual_name)
    return f"__cy_type_object_result_layout_{module}_{actual}"


def type_object_result_drop_symbol(*, module_name: str, actual_name: str) -> str:
    """Build the type-object owned result destructor symbol."""

    module = module_abi_symbol_component(module_name)
    actual = vref_symbol_component(actual_name)
    return f"__cy_type_object_result_drop_{module}_{actual}"


def module_vref_witness_descriptor_index_symbol(module_name: str) -> str:
    """Build the module vref witness descriptor array symbol."""

    return f"__cy_module_{module_abi_symbol_component(module_name)}_vref_witness_descriptors"


def module_vref_witness_descriptor_count_symbol(module_name: str) -> str:
    """Build the module vref witness descriptor count symbol."""

    return f"__cy_module_{module_abi_symbol_component(module_name)}_vref_witness_descriptor_count"


def module_type_object_static_witness_table_index_symbol(module_name: str) -> str:
    """Build the module type-object static witness table array symbol."""

    module = module_abi_symbol_component(module_name)
    return f"__cy_module_{module}_type_object_static_witness_tables"


def module_type_object_static_witness_table_count_symbol(module_name: str) -> str:
    """Build the module type-object static witness table count symbol."""

    module = module_abi_symbol_component(module_name)
    return f"__cy_module_{module}_type_object_static_witness_table_count"


def module_type_object_constructor_table_index_symbol(module_name: str) -> str:
    """Build the module type-object constructor table array symbol."""

    return f"__cy_module_{module_abi_symbol_component(module_name)}_type_object_constructor_tables"


def module_type_object_constructor_table_count_symbol(module_name: str) -> str:
    """Build the module type-object constructor table count symbol."""

    module = module_abi_symbol_component(module_name)
    return f"__cy_module_{module}_type_object_constructor_table_count"


def module_type_object_result_layout_index_symbol(module_name: str) -> str:
    """Build the module type-object result layout array symbol."""

    return f"__cy_module_{module_abi_symbol_component(module_name)}_type_object_result_layouts"


def module_type_object_result_layout_count_symbol(module_name: str) -> str:
    """Build the module type-object result layout count symbol."""

    return f"__cy_module_{module_abi_symbol_component(module_name)}_type_object_result_layout_count"


def module_interface_abi_manifest_symbol(module_name: str) -> str:
    """Build the module interface ABI manifest symbol."""

    return f"__cy_module_{module_abi_symbol_component(module_name)}_interface_abi_manifest"


def module_interface_abi_manifest_index_symbol(module_name: str) -> str:
    """Build the module interface ABI manifest array symbol."""

    return f"__cy_module_{module_abi_symbol_component(module_name)}_interface_abi_manifests"


def module_interface_abi_manifest_count_symbol(module_name: str) -> str:
    """Build the module interface ABI manifest count symbol."""

    return f"__cy_module_{module_abi_symbol_component(module_name)}_interface_abi_manifest_count"


def vref_wrapper_symbol(
    *,
    actual_name: str,
    owner_name: str,
    method_name: str,
    clean: bool,
    slot_key: VrefInterfaceSlotKey | None = None,
) -> str:
    """Build the clean vref wrapper symbol."""

    if not clean:
        raise ValueError("legacy vref wrapper symbols have been retired")
    prefix = "__cy_vref_clean_wrap"
    actual = vref_symbol_component(actual_name)
    owner = vref_symbol_component(owner_name)
    method = vref_symbol_component(method_name)
    slot = "" if slot_key is None else f"_slot_{abi_identity_hash(repr(slot_key)):016x}"
    return f"{prefix}_{actual}_as_{owner}_{method}{slot}"


def vref_unimplemented_symbol(
    *,
    actual_name: str,
    owner_name: str,
    source_name: str,
    method_name: str,
    clean: bool,
    slot_key: VrefInterfaceSlotKey | None = None,
) -> str:
    """Build the clean vref unimplemented method symbol."""

    if not clean:
        raise ValueError("legacy vref unimplemented symbols have been retired")
    prefix = "__cy_clean_unimplemented"
    actual = vref_symbol_component(actual_name)
    owner = vref_symbol_component(owner_name)
    source = vref_symbol_component(source_name)
    method = vref_symbol_component(method_name)
    slot = "" if slot_key is None else f"_slot_{abi_identity_hash(repr(slot_key)):016x}"
    return f"{prefix}_{actual}_as_{owner}_{source}_{method}{slot}"
