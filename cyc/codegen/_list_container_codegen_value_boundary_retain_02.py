"""List container codegen 的 value_boundary_retain 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.container_list import (
    CallableStorageAbi,
    HirListType,
    list_element_callable_storage_abi,
    projected_list_element_fields,
)

class _ListContainerCodegenValueBoundaryRetain02:
    """封装 value_boundary_retain 相关的 list/array LLVM 生成。"""

    def _retain_list_for_value_boundary(
        self,
        list_ptr,
        list_type: HirListType,
        source_var=None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ):
        if bool(getattr(source_var, "_list_owned", False)):
            source_var._list_moved = True
            return list_ptr
        elem_storage_abi = (
            callable_storage_abi
            or list_element_callable_storage_abi(getattr(source_var, "callable_storage_abi", None))
        )
        projected = projected_list_element_fields(elem_storage_abi)

        def pick(projected_key: str, provided, source_attr: str):
            return projected.get(projected_key) or provided or getattr(source_var, source_attr, None)

        return self._emit_list_copy_value(
            list_ptr,
            list_type,
            "list_retain",
            callable_storage_abi=elem_storage_abi,
            elem_callable_abi=pick("elem_callable_abi", elem_callable_abi, "list_elem_callable_abi"),
            elem_list_elem_callable_abi=pick(
                "elem_list_elem_callable_abi",
                elem_list_elem_callable_abi,
                "list_elem_list_elem_callable_abi",
            ),
            elem_tuple_elem_callable_abis=pick(
                "elem_tuple_elem_callable_abis",
                elem_tuple_elem_callable_abis,
                "list_elem_tuple_elem_callable_abis",
            ),
            elem_tuple_elem_list_elem_callable_abis=pick(
                "elem_tuple_elem_list_elem_callable_abis",
                elem_tuple_elem_list_elem_callable_abis,
                "list_elem_tuple_elem_list_elem_callable_abis",
            ),
            elem_tuple_elem_tuple_elem_callable_abis=pick(
                "elem_tuple_elem_tuple_elem_callable_abis",
                elem_tuple_elem_tuple_elem_callable_abis,
                "list_elem_tuple_elem_tuple_elem_callable_abis",
            ),
            elem_tuple_elem_dict_value_callable_abis=pick(
                "elem_tuple_elem_dict_value_callable_abis",
                elem_tuple_elem_dict_value_callable_abis,
                "list_elem_tuple_elem_dict_value_callable_abis",
            ),
            elem_dict_value_callable_abi=pick(
                "elem_dict_value_callable_abi",
                elem_dict_value_callable_abi,
                "list_elem_dict_value_callable_abi",
            ),
            elem_dict_value_list_elem_callable_abi=pick(
                "elem_dict_value_list_elem_callable_abi",
                elem_dict_value_list_elem_callable_abi,
                "list_elem_dict_value_list_elem_callable_abi",
            ),
            elem_dict_value_tuple_elem_callable_abis=pick(
                "elem_dict_value_tuple_elem_callable_abis",
                elem_dict_value_tuple_elem_callable_abis,
                "list_elem_dict_value_tuple_elem_callable_abis",
            ),
            elem_dict_value_tuple_elem_list_elem_callable_abis=pick(
                "elem_dict_value_tuple_elem_list_elem_callable_abis",
                elem_dict_value_tuple_elem_list_elem_callable_abis,
                "list_elem_dict_value_tuple_elem_list_elem_callable_abis",
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=pick(
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis",
                elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis",
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=pick(
                "elem_dict_value_tuple_elem_dict_value_callable_abis",
                elem_dict_value_tuple_elem_dict_value_callable_abis,
                "list_elem_dict_value_tuple_elem_dict_value_callable_abis",
            ),
        )
