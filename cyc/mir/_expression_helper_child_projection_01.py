"""Expression helper 的 child_projection 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.expr_utils import (
    HirType,
    MirVar,
    project_callable_storage_fields_for_abi,
)

class _ExpressionHelperChildProjection01:
    """封装 child_projection 相关的 MIR helper。"""

    def _has_registered_cleanup_owner(self, var_name: str) -> bool:
        return any(
            name == var_name
            for _kind, name, _metadata in self._cleanup_vars
        )

    def _callable_storage_child_abi(self, abi, expected_kind: str):
        if abi is None or not hasattr(abi, "child"):
            return None
        return abi.child(expected_kind)

    def _callable_storage_children_for(self, abi, expected_kind: str):
        if abi is None or not hasattr(abi, "children_for"):
            return ()
        return abi.children_for(expected_kind)

    def _callable_storage_has_child_coverage(self, abi, expected_kind: str, count: int) -> bool:
        return len(self._callable_storage_children_for(abi, expected_kind)) >= count

    def _list_element_callable_storage_abi(self, list_var: MirVar | None, list_callable_storage_abi=None):
        if list_callable_storage_abi is None and list_var is not None:
            list_callable_storage_abi = getattr(list_var, "callable_storage_abi", None)
        return self._callable_storage_child_abi(list_callable_storage_abi, "list")

    def _dict_value_callable_storage_abi(self, dict_var: MirVar | None, dict_callable_storage_abi=None):
        if dict_callable_storage_abi is None and dict_var is not None:
            dict_callable_storage_abi = getattr(dict_var, "callable_storage_abi", None)
        return self._callable_storage_child_abi(dict_callable_storage_abi, "dict_value")

    def _set_element_callable_storage_abi(self, set_var: MirVar | None, set_callable_storage_abi=None):
        if set_callable_storage_abi is None and set_var is not None:
            set_callable_storage_abi = getattr(set_var, "callable_storage_abi", None)
        return self._callable_storage_child_abi(set_callable_storage_abi, "set")

    def _ref_inner_callable_storage_abi(self, ref_var: MirVar | None, ref_callable_storage_abi=None):
        if ref_callable_storage_abi is None and ref_var is not None:
            ref_callable_storage_abi = getattr(ref_var, "callable_storage_abi", None)
        return self._callable_storage_child_abi(ref_callable_storage_abi, "ref")

    def _callable_storage_legacy_field(
        self,
        projected_fields: dict[str, object],
        key: str,
        source: MirVar | None = None,
        source_key: str | None = None,
    ):
        value = projected_fields.get(key)
        if value is not None:
            return value
        if source is None:
            return None
        return getattr(source, source_key or key, None)

    def _merge_callable_storage_metadata(
        self,
        projected_fields: dict[str, object],
        fallback_fields: dict[str, object],
    ) -> dict[str, object]:
        return {
            key: projected_fields.get(key) if projected_fields.get(key) is not None else value
            for key, value in fallback_fields.items()
        }

    def _project_list_element_callable_metadata(self, list_var: MirVar | None, list_callable_storage_abi=None) -> dict[str, object]:
        if list_callable_storage_abi is None and list_var is not None:
            list_callable_storage_abi = getattr(list_var, "callable_storage_abi", None)
        projected = project_callable_storage_fields_for_abi(list_callable_storage_abi)
        elem_storage_abi = self._list_element_callable_storage_abi(list_var, list_callable_storage_abi)
        field_map = (
            ("elem_callable_abi", "list_elem_callable_abi"),
            ("elem_list_elem_callable_abi", "list_elem_list_elem_callable_abi"),
            ("elem_tuple_elem_callable_abis", "list_elem_tuple_elem_callable_abis"),
            ("elem_tuple_elem_list_elem_callable_abis", "list_elem_tuple_elem_list_elem_callable_abis"),
            ("elem_tuple_elem_tuple_elem_callable_abis", "list_elem_tuple_elem_tuple_elem_callable_abis"),
            ("elem_tuple_elem_dict_value_callable_abis", "list_elem_tuple_elem_dict_value_callable_abis"),
            ("elem_dict_value_callable_abi", "list_elem_dict_value_callable_abi"),
            ("elem_dict_value_list_elem_callable_abi", "list_elem_dict_value_list_elem_callable_abi"),
            ("elem_dict_value_tuple_elem_callable_abis", "list_elem_dict_value_tuple_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_list_elem_callable_abis", "list_elem_dict_value_tuple_elem_list_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_tuple_elem_callable_abis", "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_dict_value_callable_abis", "list_elem_dict_value_tuple_elem_dict_value_callable_abis"),
        )
        metadata = {
            key: self._callable_storage_legacy_field(projected, key, list_var, source_key)
            for key, source_key in field_map
        }
        metadata["callable_storage_abi"] = elem_storage_abi
        metadata["elem_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(elem_storage_abi)
        return metadata

    def _project_dict_value_callable_metadata(self, dict_var: MirVar | None, dict_callable_storage_abi=None) -> dict[str, object]:
        if dict_callable_storage_abi is None and dict_var is not None:
            dict_callable_storage_abi = getattr(dict_var, "callable_storage_abi", None)
        projected = project_callable_storage_fields_for_abi(dict_callable_storage_abi)
        value_storage_abi = self._dict_value_callable_storage_abi(dict_var, dict_callable_storage_abi)
        field_map = (
            ("value_callable_abi", "dict_value_callable_abi"),
            ("value_list_elem_callable_abi", "dict_value_list_elem_callable_abi"),
            ("value_tuple_elem_callable_abis", "dict_value_tuple_elem_callable_abis"),
            ("value_tuple_elem_list_elem_callable_abis", "dict_value_tuple_elem_list_elem_callable_abis"),
            ("value_tuple_elem_tuple_elem_callable_abis", "dict_value_tuple_elem_tuple_elem_callable_abis"),
            ("value_tuple_elem_dict_value_callable_abis", "dict_value_tuple_elem_dict_value_callable_abis"),
        )
        metadata = {
            key: self._callable_storage_legacy_field(projected, key, dict_var, source_key)
            for key, source_key in field_map
        }
        metadata["callable_storage_abi"] = value_storage_abi
        metadata["value_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(value_storage_abi)
        return metadata

    def _ref_inner_callable_abi_for_storage_abi(self, abi) -> str | None:
        child = self._ref_inner_callable_storage_abi(None, abi)
        if (
            child is not None
            and getattr(child, "kind", None) == "callable"
        ):
            return "clean"
        return None

    def _project_set_element_callable_metadata(self, set_var: MirVar | None, set_callable_storage_abi=None) -> dict[str, object]:
        if set_callable_storage_abi is None and set_var is not None:
            set_callable_storage_abi = getattr(set_var, "callable_storage_abi", None)
        projected = project_callable_storage_fields_for_abi(set_callable_storage_abi)
        field_map = (
            ("elem_callable_abi", "set_elem_callable_abi"),
            ("elem_list_elem_callable_abi", "set_elem_list_elem_callable_abi"),
            ("elem_tuple_elem_callable_abis", "set_elem_tuple_elem_callable_abis"),
            ("elem_tuple_elem_list_elem_callable_abis", "set_elem_tuple_elem_list_elem_callable_abis"),
            ("elem_tuple_elem_tuple_elem_callable_abis", "set_elem_tuple_elem_tuple_elem_callable_abis"),
            ("elem_tuple_elem_dict_value_callable_abis", "set_elem_tuple_elem_dict_value_callable_abis"),
            ("elem_dict_value_callable_abi", "set_elem_dict_value_callable_abi"),
            ("elem_dict_value_list_elem_callable_abi", "set_elem_dict_value_list_elem_callable_abi"),
            ("elem_dict_value_tuple_elem_callable_abis", "set_elem_dict_value_tuple_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_list_elem_callable_abis", "set_elem_dict_value_tuple_elem_list_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_tuple_elem_callable_abis", "set_elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
            ("elem_dict_value_tuple_elem_dict_value_callable_abis", "set_elem_dict_value_tuple_elem_dict_value_callable_abis"),
        )
        metadata = {
            key: self._callable_storage_legacy_field(projected, key, set_var, source_key)
            for key, source_key in field_map
        }
        elem_storage_abi = self._set_element_callable_storage_abi(set_var, set_callable_storage_abi)
        metadata["callable_storage_abi"] = elem_storage_abi
        metadata["elem_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(elem_storage_abi)
        return metadata

    def _array_element_callable_storage_abi(self, array_var: MirVar | None, array_callable_storage_abi=None):
        if array_callable_storage_abi is None and array_var is not None:
            array_callable_storage_abi = (
                getattr(array_var, "ref_inner_callable_storage_abi", None)
                or getattr(array_var, "callable_storage_abi", None)
            )
        ref_inner_abi = self._ref_inner_callable_storage_abi(None, array_callable_storage_abi)
        if ref_inner_abi is not None:
            array_callable_storage_abi = ref_inner_abi
        return self._callable_storage_child_abi(array_callable_storage_abi, "array")

    def _apply_array_element_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        array_var: MirVar | None,
        array_callable_storage_abi=None,
    ):
        elem_storage_abi = self._array_element_callable_storage_abi(array_var, array_callable_storage_abi)
        target.callable_storage_abi = elem_storage_abi
        self._apply_projected_callable_storage_metadata(
            target,
            target_type,
            project_callable_storage_fields_for_abi(elem_storage_abi),
        )
        return elem_storage_abi

    def _container_free_callable_metadata(self, container_var: MirVar, kind: str) -> dict[str, object]:
        callable_storage_abi = getattr(container_var, "callable_storage_abi", None)
        if kind == "list":
            metadata = self._project_list_element_callable_metadata(container_var, callable_storage_abi)
        elif kind == "dict":
            metadata = self._project_dict_value_callable_metadata(container_var, callable_storage_abi)
        elif kind == "set":
            metadata = self._project_set_element_callable_metadata(container_var, callable_storage_abi)
        else:
            metadata = {}
        return {
            **metadata,
            "callable_storage_abi": callable_storage_abi,
        }

    def _tuple_child_callable_storage_abi(
        self,
        tuple_callable_storage_abi,
        index: int,
    ):
        if tuple_callable_storage_abi is None:
            return None
        return tuple_callable_storage_abi.child_at("tuple", index)

    def _tuple_child_callable_storage_abis(self, tuple_callable_storage_abi):
        return self._callable_storage_children_for(tuple_callable_storage_abi, "tuple")

    def _variant_member_callable_storage_abi(
        self,
        variant_callable_storage_abi,
        index: int,
    ):
        if variant_callable_storage_abi is None:
            return None
        return variant_callable_storage_abi.child_at("variant", index)

    def _variant_member_callable_storage_abis(self, variant_callable_storage_abi):
        return self._callable_storage_children_for(variant_callable_storage_abi, "variant")
