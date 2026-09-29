"""在 codegen 边界绑定递归 callable storage ABI metadata。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeVar, cast

from cyc.codegen.callable_storage_projection import (
    array_element_callable_storage_abi,
    child_callable_storage_abi,
    dict_value_callable_storage_abi,
    list_element_callable_storage_abi,
    projected_dict_value_fields,
    projected_list_element_fields,
    projected_set_element_fields,
    ref_inner_callable_storage_abi,
    set_element_callable_storage_abi,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
    with_projected_callable_storage_fields,
)
from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "array_element_callable_storage_abi",
    "bind_dict_metadata_from_meta",
    "bind_dict_value_metadata_from_meta",
    "bind_list_element_metadata_from_meta",
    "bind_list_metadata_from_meta",
    "bind_set_element_metadata_from_meta",
    "bind_set_metadata_from_meta",
    "bind_storage_value_metadata_from_meta",
    "bind_tuple_metadata_from_meta",
    "child_callable_storage_abi",
    "dict_value_callable_storage_abi",
    "list_element_callable_storage_abi",
    "projected_dict_value_fields",
    "projected_list_element_fields",
    "projected_set_element_fields",
    "ref_inner_callable_storage_abi",
    "set_element_callable_storage_abi",
    "tuple_child_callable_storage_metadata",
    "variant_member_callable_storage_abi",
    "variant_member_callable_storage_abis",
    "with_projected_callable_storage_fields",
]

type _CallableStorageMetadata = dict[str, object]
type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]
_ValueT = TypeVar("_ValueT")


@dataclass(frozen=True, slots=True)
class _TupleProjection:
    """保存一组固定深度 tuple callable ABI 投影。"""

    callable_abis: tuple[str | None, ...] | None
    list_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_callable_abis: _NestedCallableAbis | None
    dict_value_callable_abis: tuple[str | None, ...] | None
    ref_inner_callable_abis: tuple[str | None, ...] | None


def _at(values: tuple[_ValueT, ...] | None, index: int) -> _ValueT | None:
    """返回 tuple 中存在的指定元素。"""

    return values[index] if values is not None and index < len(values) else None


def _storage_abi(
    metadata: _CallableStorageMetadata,
    key: str = "callable_storage_abi",
) -> CallableStorageAbi | None:
    """读取已经由 MIR lowering 验证的 recursive callable ABI。"""

    return cast(CallableStorageAbi | None, metadata.get(key))


def _text(metadata: _CallableStorageMetadata, key: str) -> str | None:
    """读取一个可选 legacy callable ABI 标签。"""

    return cast(str | None, metadata.get(key))


def _string_tuple(
    metadata: _CallableStorageMetadata,
    key: str,
) -> tuple[str | None, ...] | None:
    """读取一层 tuple callable ABI 投影。"""

    return cast(tuple[str | None, ...] | None, metadata.get(key))


def _nested_string_tuple(
    metadata: _CallableStorageMetadata,
    key: str,
) -> _NestedCallableAbis | None:
    """读取两层 tuple callable ABI 投影。"""

    return cast(_NestedCallableAbis | None, metadata.get(key))


def _hir_type(metadata: _CallableStorageMetadata, key: str) -> HirType | None:
    """读取一个已经由 MIR payload 验证的 HIR type。"""

    return cast(HirType | None, metadata.get(key))


def _read_tuple_projection(
    metadata: _CallableStorageMetadata,
    source_root: str,
) -> _TupleProjection:
    """从 MIR metadata 读取一组 tuple 投影。"""

    return _TupleProjection(
        callable_abis=_string_tuple(metadata, f"{source_root}_callable_abis"),
        list_elem_callable_abis=_string_tuple(
            metadata,
            f"{source_root}_list_elem_callable_abis",
        ),
        tuple_elem_callable_abis=_nested_string_tuple(
            metadata,
            f"{source_root}_tuple_elem_callable_abis",
        ),
        dict_value_callable_abis=_string_tuple(
            metadata,
            f"{source_root}_dict_value_callable_abis",
        ),
        ref_inner_callable_abis=_string_tuple(
            metadata,
            f"{source_root}_ref_inner_callable_abis",
        ),
    )


def tuple_child_callable_storage_metadata(
    index: int,
    *,
    callable_storage_abi: CallableStorageAbi | None = None,
    elem_callable_abis: tuple[str | None, ...] | None = None,
    elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
    elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
    elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    elem_ref_inner_callable_abis: tuple[str | None, ...] | None = None,
) -> _CallableStorageMetadata:
    """返回一个 tuple child 的 cleanup/copy callable metadata。"""

    return {
        "callable_storage_abi": (
            callable_storage_abi.child_at("tuple", index)
            if callable_storage_abi is not None
            else None
        ),
        "callable_abi": _at(elem_callable_abis, index),
        "list_elem_callable_abi": _at(elem_list_elem_callable_abis, index),
        "tuple_elem_callable_abis": _at(elem_tuple_elem_callable_abis, index),
        "dict_value_callable_abi": _at(elem_dict_value_callable_abis, index),
        "ref_inner_callable_abi": _at(elem_ref_inner_callable_abis, index),
    }


def _bind_list_element_tuple_projection(
    var: MirVar,
    metadata: _CallableStorageMetadata,
    source_root: str,
) -> None:
    """绑定 list element 中的 tuple 投影。"""

    projection = _read_tuple_projection(metadata, source_root)
    var.list_elem_tuple_elem_callable_abis = projection.callable_abis
    var.list_elem_tuple_elem_list_elem_callable_abis = (
        projection.list_elem_callable_abis
    )
    var.list_elem_tuple_elem_tuple_elem_callable_abis = (
        projection.tuple_elem_callable_abis
    )
    var.list_elem_tuple_elem_dict_value_callable_abis = (
        projection.dict_value_callable_abis
    )


def _bind_list_element_dict_value_tuple_projection(
    var: MirVar,
    metadata: _CallableStorageMetadata,
    source_root: str,
) -> None:
    """绑定 list element 内 dict value 的 tuple 投影。"""

    projection = _read_tuple_projection(metadata, source_root)
    var.list_elem_dict_value_tuple_elem_callable_abis = projection.callable_abis
    var.list_elem_dict_value_tuple_elem_list_elem_callable_abis = (
        projection.list_elem_callable_abis
    )
    var.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
        projection.tuple_elem_callable_abis
    )
    var.list_elem_dict_value_tuple_elem_dict_value_callable_abis = (
        projection.dict_value_callable_abis
    )


def _bind_set_element_tuple_projection(
    var: MirVar,
    metadata: _CallableStorageMetadata,
    source_root: str,
) -> None:
    """绑定 set element 中的 tuple 投影。"""

    projection = _read_tuple_projection(metadata, source_root)
    var.set_elem_tuple_elem_callable_abis = projection.callable_abis
    var.set_elem_tuple_elem_list_elem_callable_abis = projection.list_elem_callable_abis
    var.set_elem_tuple_elem_tuple_elem_callable_abis = (
        projection.tuple_elem_callable_abis
    )
    var.set_elem_tuple_elem_dict_value_callable_abis = (
        projection.dict_value_callable_abis
    )


def _bind_set_element_dict_value_tuple_projection(
    var: MirVar,
    metadata: _CallableStorageMetadata,
    source_root: str,
) -> None:
    """绑定 set element 内 dict value 的 tuple 投影。"""

    projection = _read_tuple_projection(metadata, source_root)
    var.set_elem_dict_value_tuple_elem_callable_abis = projection.callable_abis
    var.set_elem_dict_value_tuple_elem_list_elem_callable_abis = (
        projection.list_elem_callable_abis
    )
    var.set_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
        projection.tuple_elem_callable_abis
    )
    var.set_elem_dict_value_tuple_elem_dict_value_callable_abis = (
        projection.dict_value_callable_abis
    )


def _bind_dict_value_tuple_projection(
    var: MirVar,
    metadata: _CallableStorageMetadata,
    source_root: str,
) -> None:
    """绑定 dict value 中的 tuple 投影。"""

    projection = _read_tuple_projection(metadata, source_root)
    var.dict_value_tuple_elem_callable_abis = projection.callable_abis
    var.dict_value_tuple_elem_list_elem_callable_abis = (
        projection.list_elem_callable_abis
    )
    var.dict_value_tuple_elem_tuple_elem_callable_abis = (
        projection.tuple_elem_callable_abis
    )
    var.dict_value_tuple_elem_dict_value_callable_abis = (
        projection.dict_value_callable_abis
    )


def _bind_tuple_value_projection(
    var: MirVar,
    metadata: _CallableStorageMetadata,
    source_root: str,
) -> None:
    """绑定当前 value 自身的 tuple 投影。"""

    projection = _read_tuple_projection(metadata, source_root)
    var.tuple_elem_callable_abis = projection.callable_abis
    var.tuple_elem_list_elem_callable_abis = projection.list_elem_callable_abis
    var.tuple_elem_tuple_elem_callable_abis = projection.tuple_elem_callable_abis
    var.tuple_elem_dict_value_callable_abis = projection.dict_value_callable_abis
    var.tuple_elem_ref_inner_callable_abis = projection.ref_inner_callable_abis


def bind_list_metadata_from_meta(
    var: MirVar,
    metadata: _CallableStorageMetadata,
) -> None:
    """把 list-level callable metadata 绑定到 MIR variable。"""

    projected = with_projected_callable_storage_fields(metadata)
    var.callable_storage_abi = _storage_abi(projected)
    var.list_elem_callable_abi = _text(projected, "elem_callable_abi")
    var.list_elem_list_elem_callable_abi = _text(
        projected,
        "elem_list_elem_callable_abi",
    )
    _bind_list_element_tuple_projection(var, projected, "elem_tuple_elem")
    var.list_elem_dict_value_callable_abi = _text(
        projected,
        "elem_dict_value_callable_abi",
    )
    var.list_elem_dict_value_list_elem_callable_abi = _text(
        projected,
        "elem_dict_value_list_elem_callable_abi",
    )
    _bind_list_element_dict_value_tuple_projection(
        var,
        projected,
        "elem_dict_value_tuple_elem",
    )


def bind_list_element_metadata_from_meta(
    var: MirVar,
    metadata: _CallableStorageMetadata,
) -> None:
    """把 list element callable metadata 绑定到 MIR variable。"""

    projected = with_projected_callable_storage_fields(metadata)
    var.callable_storage_abi = list_element_callable_storage_abi(projected)
    var.callable_abi = _text(projected, "elem_callable_abi")
    element_type = _hir_type(projected, "elem_type")
    _bind_ref_inner_callable_metadata(
        var,
        element_type,
        _text(projected, "elem_ref_inner_callable_abi"),
        var.callable_storage_abi,
    )
    _bind_list_value_metadata(
        var,
        element_type,
        _text(projected, "elem_list_elem_callable_abi"),
        source_prefix="elem",
        metadata=projected,
    )
    _bind_list_element_tuple_projection(var, projected, "elem_tuple_elem")
    var.dict_value_callable_abi = _text(projected, "elem_dict_value_callable_abi")
    var.dict_value_list_elem_callable_abi = _text(
        projected,
        "elem_dict_value_list_elem_callable_abi",
    )
    _bind_dict_value_tuple_projection(
        var,
        projected,
        "elem_dict_value_tuple_elem",
    )
    _bind_tuple_value_projection(var, projected, "elem_tuple_elem")


def bind_dict_value_metadata_from_meta(
    var: MirVar,
    metadata: _CallableStorageMetadata,
) -> None:
    """把 dict value callable metadata 绑定到 MIR variable。"""

    projected = with_projected_callable_storage_fields(metadata)
    var.callable_storage_abi = dict_value_callable_storage_abi(projected)
    var.callable_abi = _text(projected, "value_callable_abi")
    value_type = _hir_type(projected, "value_type")
    _bind_ref_inner_callable_metadata(
        var,
        value_type,
        _text(projected, "value_ref_inner_callable_abi"),
        var.callable_storage_abi,
    )
    value_list_element_abi = _text(projected, "value_list_elem_callable_abi")
    _bind_list_value_metadata(
        var,
        value_type,
        value_list_element_abi,
        source_prefix="value",
        metadata=projected,
    )
    if isinstance(value_type, HirDictType):
        var.dict_value_callable_abi = _text(projected, "value_callable_abi")
        var.dict_value_list_elem_callable_abi = value_list_element_abi
        _bind_dict_value_tuple_projection(var, projected, "value_tuple_elem")
    _bind_tuple_value_projection(var, projected, "value_tuple_elem")


def bind_dict_metadata_from_meta(
    var: MirVar,
    metadata: _CallableStorageMetadata,
) -> None:
    """把 dict-level callable metadata 绑定到 MIR variable。"""

    projected = with_projected_callable_storage_fields(metadata)
    var.callable_storage_abi = _storage_abi(projected)
    var.dict_value_callable_abi = _text(projected, "value_callable_abi")
    var.dict_value_list_elem_callable_abi = _text(
        projected,
        "value_list_elem_callable_abi",
    )
    _bind_dict_value_tuple_projection(var, projected, "value_tuple_elem")


def bind_tuple_metadata_from_meta(
    var: MirVar,
    metadata: _CallableStorageMetadata,
) -> None:
    """把 tuple-level callable metadata 绑定到 MIR variable。"""

    projected = with_projected_callable_storage_fields(metadata)
    var.callable_storage_abi = _storage_abi(projected)
    _bind_tuple_value_projection(var, projected, "tuple_elem")


def bind_storage_value_metadata_from_meta(
    var: MirVar,
    value_type: HirType,
    metadata: _CallableStorageMetadata,
) -> None:
    """按 HIR storage 类型绑定对应 callable metadata。"""

    projected = with_projected_callable_storage_fields(metadata)
    if isinstance(value_type, HirFuncType):
        var.callable_storage_abi = _storage_abi(projected)
        var.callable_abi = _text(projected, "callable_abi")
    elif isinstance(value_type, (HirRefType, HirCrefType)):
        var.callable_storage_abi = _storage_abi(projected)
        _bind_ref_inner_callable_metadata(
            var,
            value_type,
            _text(projected, "ref_inner_callable_abi"),
            var.callable_storage_abi,
        )
    elif isinstance(value_type, HirListType):
        bind_list_metadata_from_meta(var, projected)
    elif isinstance(value_type, HirDictType):
        bind_dict_metadata_from_meta(var, projected)
    elif isinstance(value_type, HirSetType):
        bind_set_metadata_from_meta(var, projected)
    elif isinstance(value_type, HirTupleType):
        bind_tuple_metadata_from_meta(var, projected)
    elif isinstance(value_type, HirArrayType) or is_variant_family_type(value_type):
        var.callable_storage_abi = _storage_abi(projected)


def bind_set_metadata_from_meta(
    var: MirVar,
    metadata: _CallableStorageMetadata,
) -> None:
    """把 set-level callable metadata 绑定到 MIR variable。"""

    projected = with_projected_callable_storage_fields(metadata)
    var.callable_storage_abi = _storage_abi(projected)
    var.set_elem_callable_abi = _text(projected, "elem_callable_abi")
    var.set_elem_list_elem_callable_abi = _text(
        projected,
        "elem_list_elem_callable_abi",
    )
    _bind_set_element_tuple_projection(var, projected, "elem_tuple_elem")
    var.set_elem_dict_value_callable_abi = _text(
        projected,
        "elem_dict_value_callable_abi",
    )
    var.set_elem_dict_value_list_elem_callable_abi = _text(
        projected,
        "elem_dict_value_list_elem_callable_abi",
    )
    _bind_set_element_dict_value_tuple_projection(
        var,
        projected,
        "elem_dict_value_tuple_elem",
    )


def bind_set_element_metadata_from_meta(
    var: MirVar,
    metadata: _CallableStorageMetadata,
    element_storage_abi: CallableStorageAbi | None = None,
) -> None:
    """把 set element callable metadata 绑定到 MIR variable。"""

    if element_storage_abi is not None and _storage_abi(metadata) is None:
        metadata = {
            **metadata,
            "callable_storage_abi": CallableStorageAbi.set(element_storage_abi),
        }
    projected = with_projected_callable_storage_fields(metadata)
    var.callable_storage_abi = (
        element_storage_abi
        if element_storage_abi is not None
        else child_callable_storage_abi(_storage_abi(projected), "set")
    )
    var.callable_abi = _text(projected, "elem_callable_abi")
    _bind_list_value_metadata(
        var,
        _hir_type(projected, "elem_type"),
        _text(projected, "elem_list_elem_callable_abi"),
        source_prefix="elem",
        metadata=projected,
    )
    _bind_tuple_value_projection(var, projected, "elem_tuple_elem")
    var.dict_value_callable_abi = _text(projected, "elem_dict_value_callable_abi")
    var.dict_value_list_elem_callable_abi = _text(
        projected,
        "elem_dict_value_list_elem_callable_abi",
    )
    _bind_dict_value_tuple_projection(
        var,
        projected,
        "elem_dict_value_tuple_elem",
    )


def _bind_list_value_metadata(
    var: MirVar,
    value_type: HirType | None,
    list_element_callable_abi: str | None,
    *,
    source_prefix: str,
    metadata: _CallableStorageMetadata,
) -> None:
    """绑定作为当前 value 的 list 所携带的 legacy callable metadata。"""

    if not isinstance(value_type, HirListType):
        return
    inner = value_type.inner
    if isinstance(inner, HirFuncType):
        var.list_elem_callable_abi = list_element_callable_abi
    elif isinstance(inner, HirListType):
        var.list_elem_list_elem_callable_abi = list_element_callable_abi
    elif isinstance(inner, HirDictType):
        inner_value = inner.value
        var.list_elem_dict_value_callable_abi = (
            list_element_callable_abi if isinstance(inner_value, HirFuncType) else None
        )
        var.list_elem_dict_value_list_elem_callable_abi = (
            list_element_callable_abi
            if isinstance(inner_value, (HirListType, HirDictType))
            else None
        )
        var.list_elem_dict_value_tuple_elem_callable_abis = _string_tuple(
            metadata,
            f"{source_prefix}_tuple_elem_callable_abis",
        )


def _bind_ref_inner_callable_metadata(
    var: MirVar,
    value_type: HirType | None,
    ref_inner_callable_abi: str | None,
    callable_storage_abi: CallableStorageAbi | None,
) -> None:
    """绑定 ref[callable] 的 clean ABI 标记。"""

    if not isinstance(value_type, (HirRefType, HirCrefType)) or not isinstance(
        value_type.inner,
        HirFuncType,
    ):
        return
    child = ref_inner_callable_storage_abi(callable_storage_abi)
    if ref_inner_callable_abi == "clean" or (
        child is not None and child.kind == "callable"
    ):
        var.ref_inner_callable_abi = "clean"
