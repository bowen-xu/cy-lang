"""Container cleanup codegen 的 container_free 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.container_cleanup import (
    CallableStorageAbi,
    dict_value_callable_storage_abi,
    list_element_callable_storage_abi,
)

class _ContainerCleanupCodegenContainerFree01:
    """封装 container_free 相关的 cleanup 与析构生成。"""

    def _emit_container_free(self, operand, meta: dict) -> None:
        kind = meta.get("kind")
        container_type = meta.get("type")
        ptr = self._get_operand(operand)
        self._emit_container_free_value(
            ptr,
            kind,
            container_type,
            **self._container_free_kwargs_from_meta(meta),
        )

    def _container_free_kwargs_from_meta(self, meta: dict) -> dict:
        return {
            "callable_storage_abi": meta.get("callable_storage_abi"),
            "elem_callable_abi": meta.get("elem_callable_abi"),
            "elem_tuple_elem_callable_abis": meta.get("elem_tuple_elem_callable_abis"),
            "elem_tuple_elem_list_elem_callable_abis": meta.get("elem_tuple_elem_list_elem_callable_abis"),
            "elem_tuple_elem_tuple_elem_callable_abis": meta.get("elem_tuple_elem_tuple_elem_callable_abis"),
            "elem_tuple_elem_dict_value_callable_abis": meta.get("elem_tuple_elem_dict_value_callable_abis"),
            "elem_list_elem_callable_abi": meta.get("elem_list_elem_callable_abi"),
            "elem_dict_value_callable_abi": meta.get("elem_dict_value_callable_abi"),
            "elem_dict_value_list_elem_callable_abi": meta.get("elem_dict_value_list_elem_callable_abi"),
            "elem_dict_value_tuple_elem_callable_abis": meta.get("elem_dict_value_tuple_elem_callable_abis"),
            "elem_dict_value_tuple_elem_list_elem_callable_abis": meta.get("elem_dict_value_tuple_elem_list_elem_callable_abis"),
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis": meta.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
            "elem_dict_value_tuple_elem_dict_value_callable_abis": meta.get("elem_dict_value_tuple_elem_dict_value_callable_abis"),
            "value_callable_abi": meta.get("value_callable_abi"),
            "value_list_elem_callable_abi": meta.get("value_list_elem_callable_abi"),
            "value_tuple_elem_callable_abis": meta.get("value_tuple_elem_callable_abis"),
            "value_tuple_elem_list_elem_callable_abis": meta.get("value_tuple_elem_list_elem_callable_abis"),
            "value_tuple_elem_tuple_elem_callable_abis": meta.get("value_tuple_elem_tuple_elem_callable_abis"),
            "value_tuple_elem_dict_value_callable_abis": meta.get("value_tuple_elem_dict_value_callable_abis"),
        }

    def _emit_container_free_value(
        self,
        ptr,
        kind: str,
        container_type,
        *,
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
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        if kind == "list":
            elem_storage_abi = list_element_callable_storage_abi(callable_storage_abi)
            self._emit_list_element_dtors(
                ptr,
                container_type,
                callable_storage_abi=elem_storage_abi,
                elem_callable_abi=elem_callable_abi,
                elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
                elem_tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
                elem_list_elem_callable_abi=elem_list_elem_callable_abi,
                elem_dict_value_callable_abi=elem_dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
                elem_dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=elem_dict_value_tuple_elem_list_elem_callable_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=elem_dict_value_tuple_elem_dict_value_callable_abis,
            )
            fn_name = "cy_list_free"
        elif kind == "dict":
            value_storage_abi = dict_value_callable_storage_abi(callable_storage_abi)
            self._emit_dict_value_dtors(
                ptr,
                container_type,
                callable_storage_abi=value_storage_abi,
                value_callable_abi=value_callable_abi,
                value_list_elem_callable_abi=value_list_elem_callable_abi,
                value_tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                value_tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
                value_tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                value_tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
            )
            fn_name = "cy_dict_free"
        elif kind == "set":
            fn_name = "cy_set_free"
        else:
            raise TypeError(f"Unknown container cleanup kind: {kind}")
        fn = self._get_global(fn_name)
        self._call(fn, [self._coerce_value_to_type(ptr, self._ptr_to(self._int8))])
