"""Generate destructor wrappers for runtime-backed containers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast

from cyc.codegen.container_cleanup_contracts import (
    container_cleanup_callable_projection,
)
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import ContainerIRFunctionLike
from cyc.hir.nodes import (
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.hir.type_identity import storage_abi_type_key
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerCleanupContainerDestructorsMixin"]


@dataclass(frozen=True, slots=True)
class _ContainerDtorProjection:
    """Hold the normalized ABI projection required by container destructor wrappers."""

    kind: Literal["list", "dict", "set"]
    hir_type: HirType
    callable_storage_abi: CallableStorageAbi | None
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    list_elem_callable_abi: str | None
    list_elem_list_elem_callable_abi: str | None
    list_elem_dict_value_callable_abi: str | None
    list_elem_dict_value_list_elem_callable_abi: str | None
    list_elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None
    list_elem_dict_value_tuple_elem_list_elem_callable_abis: (
        tuple[str | None, ...] | None
    )
    list_elem_dict_value_tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    )
    list_elem_dict_value_tuple_elem_dict_value_callable_abis: (
        tuple[str | None, ...] | None
    )
    list_elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    list_elem_tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    )
    list_elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None
    dict_value_callable_abi: str | None
    dict_value_list_elem_callable_abi: str | None
    dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None
    dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    dict_value_tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    )
    dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None


def _project_container_dtor_for_type(
    hir_type: HirType,
    *,
    elem_callable_abi: str | None = None,
    tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
    tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
    | None = None,
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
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
) -> _ContainerDtorProjection | None:
    """Normalize the recursive callable ABI required by destructors according to container kind."""

    if isinstance(hir_type, HirListType):
        kind = "list"
        projected = container_cleanup_callable_projection(callable_storage_abi)
        elem_callable_abi = projected.elem_callable_abi or elem_callable_abi
        tuple_elem_callable_abis = (
            projected.elem_tuple_elem_callable_abis or tuple_elem_callable_abis
        )
        tuple_elem_list_elem_callable_abis = (
            projected.elem_tuple_elem_list_elem_callable_abis
            or tuple_elem_list_elem_callable_abis
        )
        tuple_elem_tuple_elem_callable_abis = (
            projected.elem_tuple_elem_tuple_elem_callable_abis
            or tuple_elem_tuple_elem_callable_abis
        )
        tuple_elem_dict_value_callable_abis = (
            projected.elem_tuple_elem_dict_value_callable_abis
            or tuple_elem_dict_value_callable_abis
        )
        elem_dict_value_callable_abi = (
            projected.elem_dict_value_callable_abi or elem_dict_value_callable_abi
        )
        elem_dict_value_list_elem_callable_abi = (
            projected.elem_dict_value_list_elem_callable_abi
            or elem_dict_value_list_elem_callable_abi
        )
        elem_dict_value_tuple_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_list_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_list_elem_callable_abis
            or elem_dict_value_tuple_elem_list_elem_callable_abis
        )
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_dict_value_callable_abis = (
            projected.elem_dict_value_tuple_elem_dict_value_callable_abis
            or elem_dict_value_tuple_elem_dict_value_callable_abis
        )
        list_elem_callable_abi = (
            elem_callable_abi if isinstance(hir_type.inner, HirFuncType) else None
        )
        list_elem_list_elem_callable_abi = (
            elem_callable_abi if isinstance(hir_type.inner, HirListType) else None
        )
        list_elem_dict_value_callable_abi = None
        list_elem_dict_value_list_elem_callable_abi = None
        if isinstance(hir_type.inner, HirDictType):
            dict_value_type = hir_type.inner.value
            list_elem_dict_value_callable_abi = elem_dict_value_callable_abi or (
                elem_callable_abi if isinstance(dict_value_type, HirFuncType) else None
            )
            list_elem_dict_value_list_elem_callable_abi = (
                elem_dict_value_list_elem_callable_abi
                or (
                    elem_callable_abi
                    if isinstance(dict_value_type, (HirListType, HirDictType))
                    else None
                )
            )
        list_elem_dict_value_tuple_elem_callable_abis = (
            (elem_dict_value_tuple_elem_callable_abis or tuple_elem_callable_abis)
            if isinstance(hir_type.inner, HirDictType)
            else None
        )
        list_elem_tuple_elem_list_elem_callable_abis = (
            tuple_elem_list_elem_callable_abis
            if isinstance(hir_type.inner, HirTupleType)
            else None
        )
        list_elem_tuple_elem_dict_value_callable_abis = (
            tuple_elem_dict_value_callable_abis
            if isinstance(hir_type.inner, HirTupleType)
            else None
        )
        list_elem_dict_value_tuple_elem_list_elem_callable_abis = (
            elem_dict_value_tuple_elem_list_elem_callable_abis
            if isinstance(hir_type.inner, HirDictType)
            else None
        )
        list_elem_tuple_elem_tuple_elem_callable_abis = (
            tuple_elem_tuple_elem_callable_abis
            if isinstance(hir_type.inner, HirTupleType)
            else None
        )
        list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
            elem_dict_value_tuple_elem_tuple_elem_callable_abis
            if isinstance(hir_type.inner, HirDictType)
            else None
        )
        list_elem_dict_value_tuple_elem_dict_value_callable_abis = (
            elem_dict_value_tuple_elem_dict_value_callable_abis
            if isinstance(hir_type.inner, HirDictType)
            else None
        )
        dict_value_callable_abi = None
        dict_value_list_elem_callable_abi = None
        dict_value_tuple_elem_callable_abis = None
        dict_value_tuple_elem_list_elem_callable_abis = None
        dict_value_tuple_elem_tuple_elem_callable_abis = None
        dict_value_tuple_elem_dict_value_callable_abis = None
    elif isinstance(hir_type, HirDictType):
        kind = "dict"
        projected = container_cleanup_callable_projection(callable_storage_abi)
        elem_callable_abi = projected.value_callable_abi or elem_callable_abi
        elem_dict_value_callable_abi = (
            projected.value_callable_abi or elem_dict_value_callable_abi
        )
        elem_dict_value_list_elem_callable_abi = (
            projected.value_list_elem_callable_abi
            or elem_dict_value_list_elem_callable_abi
        )
        elem_dict_value_tuple_elem_callable_abis = (
            projected.value_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_list_elem_callable_abis = (
            projected.value_tuple_elem_list_elem_callable_abis
            or elem_dict_value_tuple_elem_list_elem_callable_abis
        )
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
            projected.value_tuple_elem_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_dict_value_callable_abis = (
            projected.value_tuple_elem_dict_value_callable_abis
            or elem_dict_value_tuple_elem_dict_value_callable_abis
        )
        value_type = hir_type.value
        list_elem_callable_abi = elem_callable_abi
        list_elem_list_elem_callable_abi = None
        list_elem_dict_value_callable_abi = None
        list_elem_dict_value_list_elem_callable_abi = None
        list_elem_dict_value_tuple_elem_callable_abis = None
        list_elem_tuple_elem_list_elem_callable_abis = None
        list_elem_tuple_elem_dict_value_callable_abis = None
        list_elem_dict_value_tuple_elem_list_elem_callable_abis = None
        list_elem_tuple_elem_tuple_elem_callable_abis = None
        list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = None
        list_elem_dict_value_tuple_elem_dict_value_callable_abis = None
        dict_value_callable_abi = elem_dict_value_callable_abi or (
            elem_callable_abi if isinstance(value_type, HirFuncType) else None
        )
        dict_value_list_elem_callable_abi = elem_dict_value_list_elem_callable_abi or (
            elem_callable_abi
            if isinstance(value_type, (HirListType, HirDictType))
            else None
        )
        dict_value_tuple_elem_callable_abis = (
            elem_dict_value_tuple_elem_callable_abis or tuple_elem_callable_abis
        )
        dict_value_tuple_elem_list_elem_callable_abis = (
            elem_dict_value_tuple_elem_list_elem_callable_abis
            or tuple_elem_list_elem_callable_abis
        )
        dict_value_tuple_elem_tuple_elem_callable_abis = (
            elem_dict_value_tuple_elem_tuple_elem_callable_abis
            or tuple_elem_tuple_elem_callable_abis
        )
        dict_value_tuple_elem_dict_value_callable_abis = (
            elem_dict_value_tuple_elem_dict_value_callable_abis
            or tuple_elem_dict_value_callable_abis
        )
    elif isinstance(hir_type, HirSetType):
        kind = "set"
        projected = container_cleanup_callable_projection(callable_storage_abi)
        elem_callable_abi = projected.elem_callable_abi or elem_callable_abi
        tuple_elem_callable_abis = (
            projected.elem_tuple_elem_callable_abis or tuple_elem_callable_abis
        )
        tuple_elem_list_elem_callable_abis = (
            projected.elem_tuple_elem_list_elem_callable_abis
            or tuple_elem_list_elem_callable_abis
        )
        tuple_elem_tuple_elem_callable_abis = (
            projected.elem_tuple_elem_tuple_elem_callable_abis
            or tuple_elem_tuple_elem_callable_abis
        )
        tuple_elem_dict_value_callable_abis = (
            projected.elem_tuple_elem_dict_value_callable_abis
            or tuple_elem_dict_value_callable_abis
        )
        elem_dict_value_callable_abi = (
            projected.elem_dict_value_callable_abi or elem_dict_value_callable_abi
        )
        elem_dict_value_list_elem_callable_abi = (
            projected.elem_dict_value_list_elem_callable_abi
            or elem_dict_value_list_elem_callable_abi
        )
        elem_dict_value_tuple_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_list_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_list_elem_callable_abis
            or elem_dict_value_tuple_elem_list_elem_callable_abis
        )
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_dict_value_callable_abis = (
            projected.elem_dict_value_tuple_elem_dict_value_callable_abis
            or elem_dict_value_tuple_elem_dict_value_callable_abis
        )
        list_elem_callable_abi = elem_callable_abi
        list_elem_list_elem_callable_abi = None
        list_elem_dict_value_callable_abi = None
        list_elem_dict_value_list_elem_callable_abi = None
        list_elem_dict_value_tuple_elem_callable_abis = None
        list_elem_tuple_elem_list_elem_callable_abis = None
        list_elem_tuple_elem_dict_value_callable_abis = None
        list_elem_dict_value_tuple_elem_list_elem_callable_abis = None
        list_elem_tuple_elem_tuple_elem_callable_abis = None
        list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = None
        list_elem_dict_value_tuple_elem_dict_value_callable_abis = None
        dict_value_callable_abi = None
        dict_value_list_elem_callable_abi = None
        dict_value_tuple_elem_callable_abis = None
        dict_value_tuple_elem_list_elem_callable_abis = None
        dict_value_tuple_elem_tuple_elem_callable_abis = None
        dict_value_tuple_elem_dict_value_callable_abis = None
    else:
        return None
    return _ContainerDtorProjection(
        kind=kind,
        hir_type=hir_type,
        callable_storage_abi=callable_storage_abi,
        tuple_elem_callable_abis=tuple_elem_callable_abis,
        list_elem_callable_abi=list_elem_callable_abi,
        list_elem_list_elem_callable_abi=list_elem_list_elem_callable_abi,
        list_elem_dict_value_callable_abi=list_elem_dict_value_callable_abi,
        list_elem_dict_value_list_elem_callable_abi=list_elem_dict_value_list_elem_callable_abi,
        list_elem_dict_value_tuple_elem_callable_abis=list_elem_dict_value_tuple_elem_callable_abis,
        list_elem_dict_value_tuple_elem_list_elem_callable_abis=(
            list_elem_dict_value_tuple_elem_list_elem_callable_abis
        ),
        list_elem_dict_value_tuple_elem_tuple_elem_callable_abis=(
            list_elem_dict_value_tuple_elem_tuple_elem_callable_abis
        ),
        list_elem_dict_value_tuple_elem_dict_value_callable_abis=(
            list_elem_dict_value_tuple_elem_dict_value_callable_abis
        ),
        list_elem_tuple_elem_list_elem_callable_abis=list_elem_tuple_elem_list_elem_callable_abis,
        list_elem_tuple_elem_tuple_elem_callable_abis=list_elem_tuple_elem_tuple_elem_callable_abis,
        list_elem_tuple_elem_dict_value_callable_abis=list_elem_tuple_elem_dict_value_callable_abis,
        dict_value_callable_abi=dict_value_callable_abi,
        dict_value_list_elem_callable_abi=dict_value_list_elem_callable_abi,
        dict_value_tuple_elem_callable_abis=dict_value_tuple_elem_callable_abis,
        dict_value_tuple_elem_list_elem_callable_abis=dict_value_tuple_elem_list_elem_callable_abis,
        dict_value_tuple_elem_tuple_elem_callable_abis=(
            dict_value_tuple_elem_tuple_elem_callable_abis
        ),
        dict_value_tuple_elem_dict_value_callable_abis=(
            dict_value_tuple_elem_dict_value_callable_abis
        ),
    )


class ContainerCleanupContainerDestructorsMixin:
    """Generate a destructor wrapper matching the container storage ABI."""

    def _container_dtor_for_type(
        self: ContainerCleanupHost,
        hir_type: HirType,
        *,
        elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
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
    ) -> ContainerIRFunctionLike | None:
        """Return the destructor wrapper for list, dict, or set value storage."""

        projection = _project_container_dtor_for_type(
            hir_type,
            elem_callable_abi=elem_callable_abi,
            tuple_elem_callable_abis=tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            elem_dict_value_callable_abi=elem_dict_value_callable_abi,
            elem_dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
            elem_dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
            elem_dict_value_tuple_elem_list_elem_callable_abis=(
                elem_dict_value_tuple_elem_list_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=(
                elem_dict_value_tuple_elem_tuple_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=(
                elem_dict_value_tuple_elem_dict_value_callable_abis
            ),
            callable_storage_abi=callable_storage_abi,
        )
        if projection is None:
            return None
        return _emit_container_dtor_wrapper(self, projection)


def _emit_container_dtor_wrapper(
    host: ContainerCleanupHost,
    projection: _ContainerDtorProjection,
) -> ContainerIRFunctionLike | None:
    """Emit a destructor wrapper for a normalized container projection."""

    kind = projection.kind
    hir_type = projection.hir_type
    callable_storage_abi = projection.callable_storage_abi
    tuple_elem_callable_abis = projection.tuple_elem_callable_abis
    list_elem_callable_abi = projection.list_elem_callable_abi
    list_elem_list_elem_callable_abi = projection.list_elem_list_elem_callable_abi
    list_elem_dict_value_callable_abi = projection.list_elem_dict_value_callable_abi
    list_elem_dict_value_list_elem_callable_abi = (
        projection.list_elem_dict_value_list_elem_callable_abi
    )
    list_elem_dict_value_tuple_elem_callable_abis = (
        projection.list_elem_dict_value_tuple_elem_callable_abis
    )
    list_elem_dict_value_tuple_elem_list_elem_callable_abis = (
        projection.list_elem_dict_value_tuple_elem_list_elem_callable_abis
    )
    list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
        projection.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis
    )
    list_elem_dict_value_tuple_elem_dict_value_callable_abis = (
        projection.list_elem_dict_value_tuple_elem_dict_value_callable_abis
    )
    list_elem_tuple_elem_list_elem_callable_abis = (
        projection.list_elem_tuple_elem_list_elem_callable_abis
    )
    list_elem_tuple_elem_tuple_elem_callable_abis = (
        projection.list_elem_tuple_elem_tuple_elem_callable_abis
    )
    list_elem_tuple_elem_dict_value_callable_abis = (
        projection.list_elem_tuple_elem_dict_value_callable_abis
    )
    dict_value_callable_abi = projection.dict_value_callable_abi
    dict_value_list_elem_callable_abi = projection.dict_value_list_elem_callable_abi
    dict_value_tuple_elem_callable_abis = projection.dict_value_tuple_elem_callable_abis
    dict_value_tuple_elem_list_elem_callable_abis = (
        projection.dict_value_tuple_elem_list_elem_callable_abis
    )
    dict_value_tuple_elem_tuple_elem_callable_abis = (
        projection.dict_value_tuple_elem_tuple_elem_callable_abis
    )
    dict_value_tuple_elem_dict_value_callable_abis = (
        projection.dict_value_tuple_elem_dict_value_callable_abis
    )

    if callable_storage_abi is not None:
        abi_parts: list[str] = [callable_storage_abi.describe()]
    else:
        abi_parts = []
        if list_elem_callable_abi:
            abi_parts.append(f"elem_{list_elem_callable_abi}")
        if list_elem_list_elem_callable_abi:
            abi_parts.append(f"elem_list_elem_{list_elem_list_elem_callable_abi}")
        if list_elem_dict_value_callable_abi:
            abi_parts.append(f"elem_dict_value_{list_elem_dict_value_callable_abi}")
        if list_elem_dict_value_list_elem_callable_abi:
            abi_parts.append(
                f"elem_dict_value_list_elem_{list_elem_dict_value_list_elem_callable_abi}"
            )
        if list_elem_dict_value_tuple_elem_callable_abis:
            abi_parts.extend(
                f"elem_dict_tuple_{abi or 'legacy'}"
                for abi in list_elem_dict_value_tuple_elem_callable_abis
            )
        if list_elem_tuple_elem_list_elem_callable_abis:
            abi_parts.extend(
                f"elem_tuple_list_{abi or 'legacy'}"
                for abi in list_elem_tuple_elem_list_elem_callable_abis
            )
        if list_elem_tuple_elem_tuple_elem_callable_abis:
            for inner_abis in list_elem_tuple_elem_tuple_elem_callable_abis:
                abi_parts.append(
                    "elem_tuple_tuple_"
                    + "_".join(abi or "legacy" for abi in (inner_abis or ()))
                )
        if list_elem_tuple_elem_dict_value_callable_abis:
            abi_parts.extend(
                f"elem_tuple_dict_{abi or 'legacy'}"
                for abi in list_elem_tuple_elem_dict_value_callable_abis
            )
        if list_elem_dict_value_tuple_elem_list_elem_callable_abis:
            abi_parts.extend(
                f"elem_dict_tuple_list_{abi or 'legacy'}"
                for abi in list_elem_dict_value_tuple_elem_list_elem_callable_abis
            )
        if list_elem_dict_value_tuple_elem_tuple_elem_callable_abis:
            for inner_abis in list_elem_dict_value_tuple_elem_tuple_elem_callable_abis:
                abi_parts.append(
                    "elem_dict_tuple_tuple_"
                    + "_".join(abi or "legacy" for abi in (inner_abis or ()))
                )
        if list_elem_dict_value_tuple_elem_dict_value_callable_abis:
            abi_parts.extend(
                f"elem_dict_tuple_dict_{abi or 'legacy'}"
                for abi in list_elem_dict_value_tuple_elem_dict_value_callable_abis
            )
        if dict_value_callable_abi:
            abi_parts.append(f"value_{dict_value_callable_abi}")
        if dict_value_list_elem_callable_abi:
            abi_parts.append(f"value_list_elem_{dict_value_list_elem_callable_abi}")
        if dict_value_tuple_elem_callable_abis:
            abi_parts.extend(
                f"value_tuple_{abi or 'legacy'}"
                for abi in dict_value_tuple_elem_callable_abis
            )
        if dict_value_tuple_elem_list_elem_callable_abis:
            abi_parts.extend(
                f"value_tuple_list_{abi or 'legacy'}"
                for abi in dict_value_tuple_elem_list_elem_callable_abis
            )
        if dict_value_tuple_elem_tuple_elem_callable_abis:
            for inner_abis in dict_value_tuple_elem_tuple_elem_callable_abis:
                abi_parts.append(
                    "value_tuple_tuple_"
                    + "_".join(abi or "legacy" for abi in (inner_abis or ()))
                )
        if dict_value_tuple_elem_dict_value_callable_abis:
            abi_parts.extend(
                f"value_tuple_dict_{abi or 'legacy'}"
                for abi in dict_value_tuple_elem_dict_value_callable_abis
            )
        abi_parts.extend(abi or "legacy" for abi in tuple_elem_callable_abis or ())
    abi_key = "_".join(abi_parts)
    suffix = f"_{abi_key}" if abi_key else ""
    identity = storage_abi_type_key(hir_type).stable_text() + suffix
    name = (
        f"__cy_{kind}_dtor_{abi_identity_hash(identity):016x}"
        + host._cleanup_variant_suffix()
    )
    existing = host._func_cache.get(name)
    if existing is not None:
        return cast(ContainerIRFunctionLike, existing)
    i8_ptr = host._ptr_to(host._int8)
    wrapper = host._create_function(name, host._void, [i8_ptr])
    host._set_linkage(wrapper, "internal")
    host._func_cache[name] = wrapper

    saved_builder = host._builder
    block = host._append_basic_block(wrapper, "entry")
    host._set_codegen_builder(host._ir_builder_at(block))
    raw = host._function_args(wrapper)[0]
    raw.name = "raw"
    container_ptr = host._bitcast(
        raw,
        host._ptr_to(host._llvm_type(hir_type)),
        name=f"{kind}_slot",
    )
    container = host._load(container_ptr, name=f"{kind}_value")
    if kind == "list":
        host._emit_container_free_value(
            container,
            kind,
            hir_type,
            callable_storage_abi=callable_storage_abi
            if callable_storage_abi is not None and callable_storage_abi.kind == "list"
            else None,
            elem_callable_abi=list_elem_callable_abi,
            elem_list_elem_callable_abi=list_elem_list_elem_callable_abi,
            elem_tuple_elem_callable_abis=tuple_elem_callable_abis,
            elem_tuple_elem_list_elem_callable_abis=(
                list_elem_tuple_elem_list_elem_callable_abis
            ),
            elem_tuple_elem_tuple_elem_callable_abis=(
                list_elem_tuple_elem_tuple_elem_callable_abis
            ),
            elem_tuple_elem_dict_value_callable_abis=(
                list_elem_tuple_elem_dict_value_callable_abis
            ),
            elem_dict_value_callable_abi=list_elem_dict_value_callable_abi,
            elem_dict_value_list_elem_callable_abi=list_elem_dict_value_list_elem_callable_abi,
            elem_dict_value_tuple_elem_callable_abis=(
                list_elem_dict_value_tuple_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_list_elem_callable_abis=(
                list_elem_dict_value_tuple_elem_list_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=(
                list_elem_dict_value_tuple_elem_tuple_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=(
                list_elem_dict_value_tuple_elem_dict_value_callable_abis
            ),
        )
    elif kind == "dict":
        host._emit_container_free_value(
            container,
            kind,
            hir_type,
            callable_storage_abi=callable_storage_abi
            if callable_storage_abi is not None
            and callable_storage_abi.kind == "dict_value"
            else None,
            value_callable_abi=dict_value_callable_abi,
            value_list_elem_callable_abi=dict_value_list_elem_callable_abi,
            value_tuple_elem_callable_abis=dict_value_tuple_elem_callable_abis,
            value_tuple_elem_list_elem_callable_abis=(
                dict_value_tuple_elem_list_elem_callable_abis
            ),
            value_tuple_elem_tuple_elem_callable_abis=(
                dict_value_tuple_elem_tuple_elem_callable_abis
            ),
            value_tuple_elem_dict_value_callable_abis=(
                dict_value_tuple_elem_dict_value_callable_abis
            ),
        )
    else:
        host._emit_container_free_value(
            container,
            kind,
            hir_type,
            callable_storage_abi=callable_storage_abi
            if callable_storage_abi is not None and callable_storage_abi.kind == "set"
            else None,
            elem_callable_abi=list_elem_callable_abi,
            elem_list_elem_callable_abi=list_elem_list_elem_callable_abi,
            elem_tuple_elem_callable_abis=tuple_elem_callable_abis,
            elem_tuple_elem_list_elem_callable_abis=(
                list_elem_tuple_elem_list_elem_callable_abis
            ),
            elem_tuple_elem_tuple_elem_callable_abis=(
                list_elem_tuple_elem_tuple_elem_callable_abis
            ),
            elem_tuple_elem_dict_value_callable_abis=(
                list_elem_tuple_elem_dict_value_callable_abis
            ),
            elem_dict_value_callable_abi=list_elem_dict_value_callable_abi,
            elem_dict_value_list_elem_callable_abi=list_elem_dict_value_list_elem_callable_abi,
            elem_dict_value_tuple_elem_callable_abis=(
                list_elem_dict_value_tuple_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_list_elem_callable_abis=(
                list_elem_dict_value_tuple_elem_list_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=(
                list_elem_dict_value_tuple_elem_tuple_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=(
                list_elem_dict_value_tuple_elem_dict_value_callable_abis
            ),
        )
    if not host._block_is_terminated():
        _ = host._ret_void()
    host._set_codegen_builder(saved_builder)
    return wrapper
