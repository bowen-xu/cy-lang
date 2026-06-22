"""Codegen helpers for recursive callable storage ABI metadata."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi, clean_callable_storage_abi_for_type, project_callable_storage_fields_for_abi


_TUPLE_PROJECTION_SUFFIXES = (
    "callable_abis",
    "list_elem_callable_abis",
    "tuple_elem_callable_abis",
    "dict_value_callable_abis",
)

_TUPLE_VALUE_PROJECTION_SUFFIXES = (*_TUPLE_PROJECTION_SUFFIXES, "ref_inner_callable_abis")


def with_projected_callable_storage_fields(meta: dict) -> dict:
    """Return ``meta`` with old callable-storage fields filled from recursion.

    Recursive metadata wins for fields it can represent.  Older fixed-depth
    fields remain as fallback for paths not yet projected by ``CallableStorageAbi``.
    """

    abi = meta.get("callable_storage_abi")
    if abi is None:
        return meta
    expanded = dict(meta)
    for key, value in project_callable_storage_fields_for_abi(abi).items():
        if value is not None:
            expanded[key] = value
    return expanded


def projected_list_element_fields(elem_storage_abi: CallableStorageAbi | None) -> dict:
    if elem_storage_abi is None:
        return {}
    return with_projected_callable_storage_fields(
        {"callable_storage_abi": CallableStorageAbi.list(elem_storage_abi)}
    )


def projected_dict_value_fields(value_storage_abi: CallableStorageAbi | None) -> dict:
    if value_storage_abi is None:
        return {}
    return with_projected_callable_storage_fields(
        {"callable_storage_abi": CallableStorageAbi.dict_value(value_storage_abi)}
    )


def projected_set_element_fields(elem_storage_abi: CallableStorageAbi | None) -> dict:
    if elem_storage_abi is None:
        return {}
    return with_projected_callable_storage_fields(
        {"callable_storage_abi": CallableStorageAbi.set(elem_storage_abi)}
    )


def list_element_callable_storage_abi(source: dict | CallableStorageAbi | None) -> CallableStorageAbi | None:
    abi = source.get("callable_storage_abi") if isinstance(source, dict) else source
    return child_callable_storage_abi(abi, "list")


def dict_value_callable_storage_abi(source: dict | CallableStorageAbi | None) -> CallableStorageAbi | None:
    abi = source.get("callable_storage_abi") if isinstance(source, dict) else source
    return child_callable_storage_abi(abi, "dict_value")


def set_element_callable_storage_abi(source: dict | CallableStorageAbi | None) -> CallableStorageAbi | None:
    abi = source.get("callable_storage_abi") if isinstance(source, dict) else source
    return child_callable_storage_abi(abi, "set")


def ref_inner_callable_storage_abi(source: dict | CallableStorageAbi | None) -> CallableStorageAbi | None:
    abi = source.get("callable_storage_abi") if isinstance(source, dict) else source
    return child_callable_storage_abi(abi, "ref")


def tuple_child_callable_storage_metadata(
    index: int,
    *,
    callable_storage_abi: CallableStorageAbi | None = None,
    elem_callable_abis: tuple[str | None, ...] | None = None,
    elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
    elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
    elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    elem_ref_inner_callable_abis: tuple[str | None, ...] | None = None,
) -> dict[str, object]:
    """Return codegen cleanup/copy metadata for one tuple child."""

    def at(values):
        return values[index] if values is not None and index < len(values) else None

    return {
        "callable_storage_abi": (
            callable_storage_abi.child_at("tuple", index)
            if callable_storage_abi is not None
            else None
        ),
        "callable_abi": at(elem_callable_abis),
        "list_elem_callable_abi": at(elem_list_elem_callable_abis),
        "tuple_elem_callable_abis": at(elem_tuple_elem_callable_abis),
        "dict_value_callable_abi": at(elem_dict_value_callable_abis),
        "ref_inner_callable_abi": at(elem_ref_inner_callable_abis),
    }


def variant_member_callable_storage_abi(
    member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
    index: int,
) -> CallableStorageAbi | None:
    if member_callable_storage_abis is None or index >= len(member_callable_storage_abis):
        return None
    return member_callable_storage_abis[index]


def variant_member_callable_storage_abis(
    source: dict | CallableStorageAbi | None,
) -> tuple[CallableStorageAbi | None, ...] | None:
    abi = source.get("callable_storage_abi") if isinstance(source, dict) else source
    if abi is None or abi.kind != "variant":
        return None
    return abi.children_for("variant")


def child_callable_storage_abi(
    abi: CallableStorageAbi | None,
    expected_kind: str,
) -> CallableStorageAbi | None:
    if abi is None:
        return None
    return abi.child(expected_kind)


def _bind_projected_metadata_group(
    var,
    meta: dict,
    *,
    source_root: str,
    target_root: str,
    suffixes: tuple[str, ...],
) -> None:
    for suffix in suffixes:
        setattr(var, f"{target_root}_{suffix}", meta.get(f"{source_root}_{suffix}"))


def _bind_tuple_value_projection_metadata(var, meta: dict, *, source_root: str) -> None:
    _bind_projected_metadata_group(
        var,
        meta,
        source_root=source_root,
        target_root="tuple_elem",
        suffixes=_TUPLE_VALUE_PROJECTION_SUFFIXES,
    )


def array_element_callable_storage_abi(
    array_type: HirArrayType | None,
    array_storage_abi: CallableStorageAbi | None = None,
) -> CallableStorageAbi | None:
    array_storage_abi = array_storage_abi or clean_callable_storage_abi_for_type(array_type)
    return child_callable_storage_abi(array_storage_abi, "array")


def bind_list_metadata_from_meta(var, meta: dict) -> None:
    meta = with_projected_callable_storage_fields(meta)
    var.callable_storage_abi = meta.get("callable_storage_abi")
    var.list_elem_callable_abi = meta.get("elem_callable_abi")
    var.list_elem_list_elem_callable_abi = meta.get("elem_list_elem_callable_abi")
    _bind_projected_metadata_group(
        var,
        meta,
        source_root="elem_tuple_elem",
        target_root="list_elem_tuple_elem",
        suffixes=_TUPLE_PROJECTION_SUFFIXES,
    )
    var.list_elem_dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
    var.list_elem_dict_value_list_elem_callable_abi = meta.get("elem_dict_value_list_elem_callable_abi")
    _bind_projected_metadata_group(
        var,
        meta,
        source_root="elem_dict_value_tuple_elem",
        target_root="list_elem_dict_value_tuple_elem",
        suffixes=_TUPLE_PROJECTION_SUFFIXES,
    )


def bind_list_element_metadata_from_meta(var, meta: dict) -> None:
    meta = with_projected_callable_storage_fields(meta)
    var.callable_storage_abi = list_element_callable_storage_abi(meta)
    var.callable_abi = meta.get("elem_callable_abi")
    _bind_ref_inner_callable_metadata(
        var,
        meta.get("elem_type"),
        meta.get("elem_ref_inner_callable_abi"),
        var.callable_storage_abi,
    )
    _bind_list_value_metadata(
        var,
        meta.get("elem_type"),
        meta.get("elem_list_elem_callable_abi"),
        source_prefix="elem",
        meta=meta,
    )
    _bind_projected_metadata_group(
        var,
        meta,
        source_root="elem_tuple_elem",
        target_root="list_elem_tuple_elem",
        suffixes=_TUPLE_PROJECTION_SUFFIXES,
    )
    var.dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
    var.dict_value_list_elem_callable_abi = meta.get("elem_dict_value_list_elem_callable_abi")
    _bind_projected_metadata_group(
        var,
        meta,
        source_root="elem_dict_value_tuple_elem",
        target_root="dict_value_tuple_elem",
        suffixes=_TUPLE_PROJECTION_SUFFIXES,
    )
    _bind_tuple_value_projection_metadata(var, meta, source_root="elem_tuple_elem")


def bind_dict_value_metadata_from_meta(var, meta: dict) -> None:
    meta = with_projected_callable_storage_fields(meta)
    var.callable_storage_abi = dict_value_callable_storage_abi(meta)
    var.callable_abi = meta.get("value_callable_abi")
    value_type = meta.get("value_type")
    _bind_ref_inner_callable_metadata(
        var,
        value_type,
        meta.get("value_ref_inner_callable_abi"),
        var.callable_storage_abi,
    )
    value_list_elem_callable_abi = meta.get("value_list_elem_callable_abi")
    _bind_list_value_metadata(
        var,
        value_type,
        value_list_elem_callable_abi,
        source_prefix="value",
        meta=meta,
    )
    if isinstance(value_type, HirDictType):
        var.dict_value_callable_abi = meta.get("value_callable_abi")
        var.dict_value_list_elem_callable_abi = value_list_elem_callable_abi
        _bind_projected_metadata_group(
            var,
            meta,
            source_root="value_tuple_elem",
            target_root="dict_value_tuple_elem",
            suffixes=_TUPLE_PROJECTION_SUFFIXES,
        )
    _bind_tuple_value_projection_metadata(var, meta, source_root="value_tuple_elem")


def bind_dict_metadata_from_meta(var, meta: dict) -> None:
    meta = with_projected_callable_storage_fields(meta)
    var.callable_storage_abi = meta.get("callable_storage_abi")
    var.dict_value_callable_abi = meta.get("value_callable_abi")
    var.dict_value_list_elem_callable_abi = meta.get("value_list_elem_callable_abi")
    _bind_projected_metadata_group(
        var,
        meta,
        source_root="value_tuple_elem",
        target_root="dict_value_tuple_elem",
        suffixes=_TUPLE_PROJECTION_SUFFIXES,
    )


def bind_tuple_metadata_from_meta(var, meta: dict) -> None:
    meta = with_projected_callable_storage_fields(meta)
    var.callable_storage_abi = meta.get("callable_storage_abi")
    _bind_tuple_value_projection_metadata(var, meta, source_root="tuple_elem")


def bind_storage_value_metadata_from_meta(var, value_type, meta: dict) -> None:
    meta = with_projected_callable_storage_fields(meta)
    if isinstance(value_type, HirFuncType):
        var.callable_storage_abi = meta.get("callable_storage_abi")
        var.callable_abi = meta.get("callable_abi")
    elif isinstance(value_type, (HirRefType, HirCrefType)):
        var.callable_storage_abi = meta.get("callable_storage_abi")
        _bind_ref_inner_callable_metadata(
            var,
            value_type,
            meta.get("ref_inner_callable_abi"),
            var.callable_storage_abi,
        )
    elif isinstance(value_type, HirListType):
        bind_list_metadata_from_meta(var, meta)
    elif isinstance(value_type, HirDictType):
        bind_dict_metadata_from_meta(var, meta)
    elif isinstance(value_type, HirSetType):
        bind_set_metadata_from_meta(var, meta)
    elif isinstance(value_type, HirTupleType):
        bind_tuple_metadata_from_meta(var, meta)
    elif isinstance(value_type, HirArrayType):
        var.callable_storage_abi = meta.get("callable_storage_abi")
    elif is_variant_family_type(value_type):
        var.callable_storage_abi = meta.get("callable_storage_abi")


def bind_set_metadata_from_meta(var, meta: dict) -> None:
    meta = with_projected_callable_storage_fields(meta)
    var.callable_storage_abi = meta.get("callable_storage_abi")
    var.set_elem_callable_abi = meta.get("elem_callable_abi")
    var.set_elem_list_elem_callable_abi = meta.get("elem_list_elem_callable_abi")
    _bind_projected_metadata_group(
        var,
        meta,
        source_root="elem_tuple_elem",
        target_root="set_elem_tuple_elem",
        suffixes=_TUPLE_PROJECTION_SUFFIXES,
    )
    var.set_elem_dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
    var.set_elem_dict_value_list_elem_callable_abi = meta.get("elem_dict_value_list_elem_callable_abi")
    _bind_projected_metadata_group(
        var,
        meta,
        source_root="elem_dict_value_tuple_elem",
        target_root="set_elem_dict_value_tuple_elem",
        suffixes=_TUPLE_PROJECTION_SUFFIXES,
    )


def bind_set_element_metadata_from_meta(
    var,
    meta: dict,
    elem_storage_abi: CallableStorageAbi | None = None,
) -> None:
    if elem_storage_abi is not None and meta.get("callable_storage_abi") is None:
        meta = {**meta, "callable_storage_abi": CallableStorageAbi.set(elem_storage_abi)}
    meta = with_projected_callable_storage_fields(meta)
    var.callable_storage_abi = elem_storage_abi if elem_storage_abi is not None else child_callable_storage_abi(
        meta.get("callable_storage_abi"),
        "set",
    )
    var.callable_abi = meta.get("elem_callable_abi")
    _bind_list_value_metadata(
        var,
        meta.get("elem_type"),
        meta.get("elem_list_elem_callable_abi"),
        source_prefix="elem",
        meta=meta,
    )
    _bind_tuple_value_projection_metadata(var, meta, source_root="elem_tuple_elem")
    var.dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
    var.dict_value_list_elem_callable_abi = meta.get("elem_dict_value_list_elem_callable_abi")
    _bind_projected_metadata_group(
        var,
        meta,
        source_root="elem_dict_value_tuple_elem",
        target_root="dict_value_tuple_elem",
        suffixes=_TUPLE_PROJECTION_SUFFIXES,
    )


def _bind_list_value_metadata(
    var,
    value_type,
    list_elem_callable_abi: str | None,
    *,
    source_prefix: str,
    meta: dict,
) -> None:
    if not isinstance(value_type, HirListType):
        return
    inner = value_type.inner
    if isinstance(inner, HirFuncType):
        var.list_elem_callable_abi = list_elem_callable_abi
    elif isinstance(inner, HirListType):
        var.list_elem_list_elem_callable_abi = list_elem_callable_abi
    elif isinstance(inner, HirDictType):
        inner_value = inner.value
        var.list_elem_dict_value_callable_abi = (
            list_elem_callable_abi if isinstance(inner_value, HirFuncType) else None
        )
        var.list_elem_dict_value_list_elem_callable_abi = (
            list_elem_callable_abi if isinstance(inner_value, (HirListType, HirDictType)) else None
        )
        _bind_projected_metadata_group(
            var,
            meta,
            source_root=f"{source_prefix}_tuple_elem",
            target_root="list_elem_dict_value_tuple_elem",
            suffixes=("callable_abis",),
        )


def _bind_ref_inner_callable_metadata(
    var,
    value_type,
    ref_inner_callable_abi: str | None,
    callable_storage_abi: CallableStorageAbi | None,
) -> None:
    if not (
        isinstance(value_type, (HirRefType, HirCrefType))
        and isinstance(getattr(value_type, "inner", None), HirFuncType)
    ):
        return
    child = ref_inner_callable_storage_abi(callable_storage_abi)
    if ref_inner_callable_abi == "clean" or (child is not None and child.kind == "callable"):
        var.ref_inner_callable_abi = "clean"
