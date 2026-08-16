"""Expression helper 的递归 callable child ABI 投影。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from cyc.hir.nodes import HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_helper_contract import (
    CallableStorageMetadata,
    callable_storage_metadata_for_abi,
)
from cyc.mir.expression_helper_host import ExpressionHelperHost
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirVar

__all__: list[str] = ["ExpressionCallableChildProjectionMixin"]


def _preferred[ValueT](
    projected: ValueT | None, fallback: ValueT | None
) -> ValueT | None:
    """优先返回递归 ABI 投影，否则保留 legacy 兼容字段。"""

    return projected if projected is not None else fallback


class ExpressionCallableChildProjectionMixin:
    """投影 list、dict、set、array、tuple 与 variant 的 child ABI。"""

    def _has_registered_cleanup_owner(
        self: ExpressionHelperHost, variable_name: str
    ) -> bool:
        return any(entry.variable_name == variable_name for entry in self._cleanup_vars)

    def _callable_storage_child_abi(
        self: ExpressionHelperHost,
        abi: CallableStorageAbi | None,
        expected_kind: str,
    ) -> CallableStorageAbi | None:
        return None if abi is None else abi.child(expected_kind)

    def _callable_storage_children_for(
        self: ExpressionHelperHost,
        abi: CallableStorageAbi | None,
        expected_kind: str,
    ) -> tuple[CallableStorageAbi | None, ...]:
        return () if abi is None else abi.children_for(expected_kind)

    def _callable_storage_has_child_coverage(
        self: FunctionLoweringHost,
        abi: CallableStorageAbi | None,
        expected_kind: str,
        count: int,
    ) -> bool:
        return len(self._callable_storage_children_for(abi, expected_kind)) >= count

    def _list_element_callable_storage_abi(
        self: ExpressionHelperHost,
        list_var: MirVar | None,
        list_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None:
        if list_callable_storage_abi is None and list_var is not None:
            list_callable_storage_abi = list_var.callable_storage_abi
        return self._callable_storage_child_abi(list_callable_storage_abi, "list")

    def _dict_value_callable_storage_abi(
        self: ExpressionHelperHost,
        dict_var: MirVar | None,
        dict_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None:
        if dict_callable_storage_abi is None and dict_var is not None:
            dict_callable_storage_abi = dict_var.callable_storage_abi
        return self._callable_storage_child_abi(dict_callable_storage_abi, "dict_value")

    def _set_element_callable_storage_abi(
        self: ExpressionHelperHost,
        set_var: MirVar | None,
        set_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None:
        if set_callable_storage_abi is None and set_var is not None:
            set_callable_storage_abi = set_var.callable_storage_abi
        return self._callable_storage_child_abi(set_callable_storage_abi, "set")

    def _ref_inner_callable_storage_abi(
        self: ExpressionHelperHost,
        ref_var: MirVar | None,
        ref_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None:
        if ref_callable_storage_abi is None and ref_var is not None:
            ref_callable_storage_abi = ref_var.callable_storage_abi
        return self._callable_storage_child_abi(ref_callable_storage_abi, "ref")

    def _merge_callable_storage_metadata(
        self: ExpressionHelperHost,
        projected_fields: Mapping[str, object],
        fallback_fields: Mapping[str, object],
    ) -> CallableStorageMetadata:
        merged = {
            key: projected_fields.get(key)
            if projected_fields.get(key) is not None
            else value
            for key, value in fallback_fields.items()
        }
        return cast(CallableStorageMetadata, cast(object, merged))

    def _project_list_element_callable_metadata(
        self: ExpressionHelperHost,
        list_var: MirVar | None,
        list_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageMetadata:
        if list_callable_storage_abi is None and list_var is not None:
            list_callable_storage_abi = list_var.callable_storage_abi
        projected = callable_storage_metadata_for_abi(list_callable_storage_abi)
        element_abi = self._list_element_callable_storage_abi(
            list_var, list_callable_storage_abi
        )
        metadata = CallableStorageMetadata(
            elem_callable_abi=_preferred(
                projected.get("elem_callable_abi"),
                None if list_var is None else list_var.list_elem_callable_abi,
            ),
            elem_list_elem_callable_abi=_preferred(
                projected.get("elem_list_elem_callable_abi"),
                None if list_var is None else list_var.list_elem_list_elem_callable_abi,
            ),
            elem_tuple_elem_callable_abis=_preferred(
                projected.get("elem_tuple_elem_callable_abis"),
                None
                if list_var is None
                else list_var.list_elem_tuple_elem_callable_abis,
            ),
            elem_tuple_elem_list_elem_callable_abis=_preferred(
                projected.get("elem_tuple_elem_list_elem_callable_abis"),
                None
                if list_var is None
                else list_var.list_elem_tuple_elem_list_elem_callable_abis,
            ),
            elem_tuple_elem_tuple_elem_callable_abis=_preferred(
                projected.get("elem_tuple_elem_tuple_elem_callable_abis"),
                None
                if list_var is None
                else list_var.list_elem_tuple_elem_tuple_elem_callable_abis,
            ),
            elem_tuple_elem_dict_value_callable_abis=_preferred(
                projected.get("elem_tuple_elem_dict_value_callable_abis"),
                None
                if list_var is None
                else list_var.list_elem_tuple_elem_dict_value_callable_abis,
            ),
            elem_dict_value_callable_abi=_preferred(
                projected.get("elem_dict_value_callable_abi"),
                None
                if list_var is None
                else list_var.list_elem_dict_value_callable_abi,
            ),
            elem_dict_value_list_elem_callable_abi=_preferred(
                projected.get("elem_dict_value_list_elem_callable_abi"),
                None
                if list_var is None
                else list_var.list_elem_dict_value_list_elem_callable_abi,
            ),
            elem_dict_value_tuple_elem_callable_abis=_preferred(
                projected.get("elem_dict_value_tuple_elem_callable_abis"),
                None
                if list_var is None
                else list_var.list_elem_dict_value_tuple_elem_callable_abis,
            ),
            elem_dict_value_tuple_elem_list_elem_callable_abis=_preferred(
                projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis"),
                None
                if list_var is None
                else list_var.list_elem_dict_value_tuple_elem_list_elem_callable_abis,
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=_preferred(
                projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
                None
                if list_var is None
                else list_var.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=_preferred(
                projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis"),
                None
                if list_var is None
                else list_var.list_elem_dict_value_tuple_elem_dict_value_callable_abis,
            ),
            callable_storage_abi=element_abi,
            elem_ref_inner_callable_abi=self._ref_inner_callable_abi_for_storage_abi(
                element_abi
            ),
        )
        return metadata

    def _project_dict_value_callable_metadata(
        self: ExpressionHelperHost,
        dict_var: MirVar | None,
        dict_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageMetadata:
        if dict_callable_storage_abi is None and dict_var is not None:
            dict_callable_storage_abi = dict_var.callable_storage_abi
        projected = callable_storage_metadata_for_abi(dict_callable_storage_abi)
        value_abi = self._dict_value_callable_storage_abi(
            dict_var, dict_callable_storage_abi
        )
        return CallableStorageMetadata(
            value_callable_abi=_preferred(
                projected.get("value_callable_abi"),
                None if dict_var is None else dict_var.dict_value_callable_abi,
            ),
            value_list_elem_callable_abi=_preferred(
                projected.get("value_list_elem_callable_abi"),
                None
                if dict_var is None
                else dict_var.dict_value_list_elem_callable_abi,
            ),
            value_tuple_elem_callable_abis=_preferred(
                projected.get("value_tuple_elem_callable_abis"),
                None
                if dict_var is None
                else dict_var.dict_value_tuple_elem_callable_abis,
            ),
            value_tuple_elem_list_elem_callable_abis=_preferred(
                projected.get("value_tuple_elem_list_elem_callable_abis"),
                None
                if dict_var is None
                else dict_var.dict_value_tuple_elem_list_elem_callable_abis,
            ),
            value_tuple_elem_tuple_elem_callable_abis=_preferred(
                projected.get("value_tuple_elem_tuple_elem_callable_abis"),
                None
                if dict_var is None
                else dict_var.dict_value_tuple_elem_tuple_elem_callable_abis,
            ),
            value_tuple_elem_dict_value_callable_abis=_preferred(
                projected.get("value_tuple_elem_dict_value_callable_abis"),
                None
                if dict_var is None
                else dict_var.dict_value_tuple_elem_dict_value_callable_abis,
            ),
            callable_storage_abi=value_abi,
            value_ref_inner_callable_abi=self._ref_inner_callable_abi_for_storage_abi(
                value_abi
            ),
        )

    def _ref_inner_callable_abi_for_storage_abi(
        self: ExpressionHelperHost,
        abi: CallableStorageAbi | None,
    ) -> str | None:
        child = self._ref_inner_callable_storage_abi(None, abi)
        return "clean" if child is not None and child.kind == "callable" else None

    def _project_set_element_callable_metadata(
        self: ExpressionHelperHost,
        set_var: MirVar | None,
        set_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageMetadata:
        if set_callable_storage_abi is None and set_var is not None:
            set_callable_storage_abi = set_var.callable_storage_abi
        projected = callable_storage_metadata_for_abi(set_callable_storage_abi)
        element_abi = self._set_element_callable_storage_abi(
            set_var, set_callable_storage_abi
        )
        return CallableStorageMetadata(
            elem_callable_abi=_preferred(
                projected.get("elem_callable_abi"),
                None if set_var is None else set_var.set_elem_callable_abi,
            ),
            elem_list_elem_callable_abi=_preferred(
                projected.get("elem_list_elem_callable_abi"),
                None if set_var is None else set_var.set_elem_list_elem_callable_abi,
            ),
            elem_tuple_elem_callable_abis=_preferred(
                projected.get("elem_tuple_elem_callable_abis"),
                None if set_var is None else set_var.set_elem_tuple_elem_callable_abis,
            ),
            elem_tuple_elem_list_elem_callable_abis=_preferred(
                projected.get("elem_tuple_elem_list_elem_callable_abis"),
                None
                if set_var is None
                else set_var.set_elem_tuple_elem_list_elem_callable_abis,
            ),
            elem_tuple_elem_tuple_elem_callable_abis=_preferred(
                projected.get("elem_tuple_elem_tuple_elem_callable_abis"),
                None
                if set_var is None
                else set_var.set_elem_tuple_elem_tuple_elem_callable_abis,
            ),
            elem_tuple_elem_dict_value_callable_abis=_preferred(
                projected.get("elem_tuple_elem_dict_value_callable_abis"),
                None
                if set_var is None
                else set_var.set_elem_tuple_elem_dict_value_callable_abis,
            ),
            elem_dict_value_callable_abi=_preferred(
                projected.get("elem_dict_value_callable_abi"),
                None if set_var is None else set_var.set_elem_dict_value_callable_abi,
            ),
            elem_dict_value_list_elem_callable_abi=_preferred(
                projected.get("elem_dict_value_list_elem_callable_abi"),
                None
                if set_var is None
                else set_var.set_elem_dict_value_list_elem_callable_abi,
            ),
            elem_dict_value_tuple_elem_callable_abis=_preferred(
                projected.get("elem_dict_value_tuple_elem_callable_abis"),
                None
                if set_var is None
                else set_var.set_elem_dict_value_tuple_elem_callable_abis,
            ),
            elem_dict_value_tuple_elem_list_elem_callable_abis=_preferred(
                projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis"),
                None
                if set_var is None
                else set_var.set_elem_dict_value_tuple_elem_list_elem_callable_abis,
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=_preferred(
                projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
                None
                if set_var is None
                else set_var.set_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=_preferred(
                projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis"),
                None
                if set_var is None
                else set_var.set_elem_dict_value_tuple_elem_dict_value_callable_abis,
            ),
            callable_storage_abi=element_abi,
            elem_ref_inner_callable_abi=self._ref_inner_callable_abi_for_storage_abi(
                element_abi
            ),
        )

    def _array_element_callable_storage_abi(
        self: FunctionLoweringHost,
        array_var: MirVar | None,
        array_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None:
        if array_callable_storage_abi is None and array_var is not None:
            array_callable_storage_abi = (
                array_var.ref_inner_callable_storage_abi
                or array_var.callable_storage_abi
            )
        ref_inner_abi = self._ref_inner_callable_storage_abi(
            None, array_callable_storage_abi
        )
        if ref_inner_abi is not None:
            array_callable_storage_abi = ref_inner_abi
        return self._callable_storage_child_abi(array_callable_storage_abi, "array")

    def _apply_array_element_callable_storage_metadata(
        self: ExpressionHelperHost,
        target: MirVar,
        target_type: HirType | None,
        array_var: MirVar | None,
        array_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None:
        element_abi = self._array_element_callable_storage_abi(
            array_var, array_callable_storage_abi
        )
        target.callable_storage_abi = element_abi
        self._apply_projected_callable_storage_metadata(
            target,
            target_type,
            callable_storage_metadata_for_abi(element_abi),
        )
        return element_abi

    def _container_free_callable_metadata(
        self: ExpressionHelperHost,
        container_var: MirVar,
        kind: str,
    ) -> CallableStorageMetadata:
        storage_abi = container_var.callable_storage_abi
        if kind == "list":
            metadata = self._project_list_element_callable_metadata(
                container_var, storage_abi
            )
        elif kind == "dict":
            metadata = self._project_dict_value_callable_metadata(
                container_var, storage_abi
            )
        elif kind == "set":
            metadata = self._project_set_element_callable_metadata(
                container_var, storage_abi
            )
        else:
            metadata = CallableStorageMetadata()
        metadata["callable_storage_abi"] = storage_abi
        return metadata

    def _tuple_child_callable_storage_abi(
        self: ExpressionHelperHost,
        tuple_callable_storage_abi: CallableStorageAbi | None,
        index: int,
    ) -> CallableStorageAbi | None:
        if tuple_callable_storage_abi is None:
            return None
        return tuple_callable_storage_abi.child_at("tuple", index)

    def _tuple_child_callable_storage_abis(
        self: ExpressionHelperHost,
        tuple_callable_storage_abi: CallableStorageAbi | None,
    ) -> tuple[CallableStorageAbi | None, ...]:
        return self._callable_storage_children_for(tuple_callable_storage_abi, "tuple")

    def _variant_member_callable_storage_abi(
        self: ExpressionHelperHost,
        variant_callable_storage_abi: CallableStorageAbi | None,
        index: int,
    ) -> CallableStorageAbi | None:
        if variant_callable_storage_abi is None:
            return None
        return variant_callable_storage_abi.child_at("variant", index)

    def _variant_member_callable_storage_abis(
        self: ExpressionHelperHost,
        variant_callable_storage_abi: CallableStorageAbi | None,
    ) -> tuple[CallableStorageAbi | None, ...]:
        return self._callable_storage_children_for(
            variant_callable_storage_abi, "variant"
        )
