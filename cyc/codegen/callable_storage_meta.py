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
    HirUnionType,
    HirVariantType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi, project_callable_storage_fields_for_abi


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


def list_element_callable_storage_abi(meta: dict) -> CallableStorageAbi | None:
    return child_callable_storage_abi(meta.get("callable_storage_abi"), "list")


def dict_value_callable_storage_abi(meta: dict) -> CallableStorageAbi | None:
    return child_callable_storage_abi(meta.get("callable_storage_abi"), "dict_value")


def child_callable_storage_abi(
    abi: CallableStorageAbi | None,
    expected_kind: str,
) -> CallableStorageAbi | None:
    if abi is None or abi.kind != expected_kind or not abi.children:
        return None
    return abi.children[0]


def bind_list_metadata_from_meta(var, meta: dict) -> None:
    meta = with_projected_callable_storage_fields(meta)
    var.callable_storage_abi = meta.get("callable_storage_abi")
    var.list_elem_callable_abi = meta.get("elem_callable_abi")
    var.list_elem_list_elem_callable_abi = meta.get("elem_list_elem_callable_abi")
    var.list_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
    var.list_elem_tuple_elem_list_elem_callable_abis = meta.get("elem_tuple_elem_list_elem_callable_abis")
    var.list_elem_tuple_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_tuple_elem_callable_abis")
    var.list_elem_tuple_elem_dict_value_callable_abis = meta.get("elem_tuple_elem_dict_value_callable_abis")
    var.list_elem_dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
    var.list_elem_dict_value_list_elem_callable_abi = meta.get("elem_dict_value_list_elem_callable_abi")
    var.list_elem_dict_value_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_callable_abis")
    var.list_elem_dict_value_tuple_elem_list_elem_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_list_elem_callable_abis"
    )
    var.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
    )
    var.list_elem_dict_value_tuple_elem_dict_value_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_dict_value_callable_abis"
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
    var.list_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
    var.list_elem_tuple_elem_list_elem_callable_abis = meta.get("elem_tuple_elem_list_elem_callable_abis")
    var.list_elem_tuple_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_tuple_elem_callable_abis")
    var.list_elem_tuple_elem_dict_value_callable_abis = meta.get("elem_tuple_elem_dict_value_callable_abis")
    var.dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
    var.dict_value_list_elem_callable_abi = meta.get("elem_dict_value_list_elem_callable_abi")
    var.dict_value_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_callable_abis")
    var.dict_value_tuple_elem_list_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
    var.dict_value_tuple_elem_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
    var.dict_value_tuple_elem_dict_value_callable_abis = meta.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
    var.tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
    var.tuple_elem_list_elem_callable_abis = meta.get("elem_tuple_elem_list_elem_callable_abis")
    var.tuple_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_tuple_elem_callable_abis")
    var.tuple_elem_dict_value_callable_abis = meta.get("elem_tuple_elem_dict_value_callable_abis")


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
        var.dict_value_tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
        var.dict_value_tuple_elem_list_elem_callable_abis = meta.get("value_tuple_elem_list_elem_callable_abis")
        var.dict_value_tuple_elem_tuple_elem_callable_abis = meta.get("value_tuple_elem_tuple_elem_callable_abis")
        var.dict_value_tuple_elem_dict_value_callable_abis = meta.get("value_tuple_elem_dict_value_callable_abis")
    var.tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
    var.tuple_elem_list_elem_callable_abis = meta.get("value_tuple_elem_list_elem_callable_abis")
    var.tuple_elem_tuple_elem_callable_abis = meta.get("value_tuple_elem_tuple_elem_callable_abis")
    var.tuple_elem_dict_value_callable_abis = meta.get("value_tuple_elem_dict_value_callable_abis")


def bind_dict_metadata_from_meta(var, meta: dict) -> None:
    meta = with_projected_callable_storage_fields(meta)
    var.callable_storage_abi = meta.get("callable_storage_abi")
    var.dict_value_callable_abi = meta.get("value_callable_abi")
    var.dict_value_list_elem_callable_abi = meta.get("value_list_elem_callable_abi")
    var.dict_value_tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
    var.dict_value_tuple_elem_list_elem_callable_abis = meta.get("value_tuple_elem_list_elem_callable_abis")
    var.dict_value_tuple_elem_tuple_elem_callable_abis = meta.get("value_tuple_elem_tuple_elem_callable_abis")
    var.dict_value_tuple_elem_dict_value_callable_abis = meta.get("value_tuple_elem_dict_value_callable_abis")


def bind_tuple_metadata_from_meta(var, meta: dict) -> None:
    meta = with_projected_callable_storage_fields(meta)
    var.callable_storage_abi = meta.get("callable_storage_abi")
    var.tuple_elem_callable_abis = meta.get("tuple_elem_callable_abis")
    var.tuple_elem_list_elem_callable_abis = meta.get("tuple_elem_list_elem_callable_abis")
    var.tuple_elem_tuple_elem_callable_abis = meta.get("tuple_elem_tuple_elem_callable_abis")
    var.tuple_elem_dict_value_callable_abis = meta.get("tuple_elem_dict_value_callable_abis")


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
    elif isinstance(value_type, (HirVariantType, HirUnionType)):
        var.callable_storage_abi = meta.get("callable_storage_abi")


def bind_set_metadata_from_meta(var, meta: dict) -> None:
    meta = with_projected_callable_storage_fields(meta)
    var.callable_storage_abi = meta.get("callable_storage_abi")
    var.set_elem_callable_abi = meta.get("elem_callable_abi")
    var.set_elem_list_elem_callable_abi = meta.get("elem_list_elem_callable_abi")
    var.set_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
    var.set_elem_tuple_elem_list_elem_callable_abis = meta.get("elem_tuple_elem_list_elem_callable_abis")
    var.set_elem_tuple_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_tuple_elem_callable_abis")
    var.set_elem_tuple_elem_dict_value_callable_abis = meta.get("elem_tuple_elem_dict_value_callable_abis")
    var.set_elem_dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
    var.set_elem_dict_value_list_elem_callable_abi = meta.get("elem_dict_value_list_elem_callable_abi")
    var.set_elem_dict_value_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_callable_abis")
    var.set_elem_dict_value_tuple_elem_list_elem_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_list_elem_callable_abis"
    )
    var.set_elem_dict_value_tuple_elem_tuple_elem_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
    )
    var.set_elem_dict_value_tuple_elem_dict_value_callable_abis = meta.get(
        "elem_dict_value_tuple_elem_dict_value_callable_abis"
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
    var.tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
    var.tuple_elem_list_elem_callable_abis = meta.get("elem_tuple_elem_list_elem_callable_abis")
    var.tuple_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_tuple_elem_callable_abis")
    var.tuple_elem_dict_value_callable_abis = meta.get("elem_tuple_elem_dict_value_callable_abis")
    var.dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
    var.dict_value_list_elem_callable_abi = meta.get("elem_dict_value_list_elem_callable_abi")
    var.dict_value_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_callable_abis")
    var.dict_value_tuple_elem_list_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
    var.dict_value_tuple_elem_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
    var.dict_value_tuple_elem_dict_value_callable_abis = meta.get("elem_dict_value_tuple_elem_dict_value_callable_abis")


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
        var.list_elem_dict_value_tuple_elem_callable_abis = meta.get(f"{source_prefix}_tuple_elem_callable_abis")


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
    child = (
        callable_storage_abi.children[0]
        if callable_storage_abi is not None
        and callable_storage_abi.kind == "ref"
        and bool(callable_storage_abi.children)
        else None
    )
    if ref_inner_callable_abi == "clean" or (child is not None and child.kind == "callable"):
        var.ref_inner_callable_abi = "clean"
