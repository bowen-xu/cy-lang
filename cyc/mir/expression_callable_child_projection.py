"""Recursive callable child ABI projection for expression helpers."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.nodes import HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_helper_contract import (
    CallableStorageMetadata,
    callable_storage_metadata_for_abi,
)
from cyc.mir.expression_helper_host import ExpressionHelperHost
from cyc.mir.ir import MirVar

if TYPE_CHECKING:
    _ExpressionCallableChildProjectionHostBase = ExpressionHelperHost

else:

    class _ExpressionCallableChildProjectionHostBase:
        pass

__all__: list[str] = ["ExpressionCallableChildProjectionMixin"]


class ExpressionCallableChildProjectionMixin(
    _ExpressionCallableChildProjectionHostBase,
    ABC,
):
    """Project child ABIs for ref, array, tuple, variant, and class fields."""

    def _has_registered_cleanup_owner(
        self, variable_name: str
    ) -> bool:
        return any(entry.variable_name == variable_name for entry in self._cleanup_vars)

    def _callable_storage_child_abi(
        self,
        abi: CallableStorageAbi | None,
        expected_kind: str,
    ) -> CallableStorageAbi | None:
        return None if abi is None else abi.child(expected_kind)

    def _callable_storage_children_for(
        self,
        abi: CallableStorageAbi | None,
        expected_kind: str,
    ) -> tuple[CallableStorageAbi | None, ...]:
        return () if abi is None else abi.children_for(expected_kind)

    def _callable_storage_has_child_coverage(
        self,
        abi: CallableStorageAbi | None,
        expected_kind: str,
        count: int,
    ) -> bool:
        return len(self._callable_storage_children_for(abi, expected_kind)) >= count

    def _field_callable_storage_abi(
        self,
        owner_var: MirVar | None,
        field_name: str,
        owner_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None:
        if owner_callable_storage_abi is None and owner_var is not None:
            owner_callable_storage_abi = (
                owner_var.ref_inner_callable_storage_abi
                or owner_var.callable_storage_abi
            )
        ref_inner_abi = self._ref_inner_callable_storage_abi(
            None, owner_callable_storage_abi
        )
        if ref_inner_abi is not None:
            owner_callable_storage_abi = ref_inner_abi
        if owner_callable_storage_abi is None:
            return None
        return owner_callable_storage_abi.field(field_name)

    def _project_field_callable_metadata(
        self,
        owner_var: MirVar | None,
        field_name: str,
        owner_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageMetadata:
        field_abi = self._field_callable_storage_abi(
            owner_var, field_name, owner_callable_storage_abi
        )
        return callable_storage_metadata_for_abi(field_abi)

    @override
    def _ref_inner_callable_storage_abi(
        self,
        ref_var: MirVar | None,
        ref_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None:
        if ref_callable_storage_abi is None and ref_var is not None:
            ref_callable_storage_abi = ref_var.callable_storage_abi
        return self._callable_storage_child_abi(ref_callable_storage_abi, "ref")

    def _ref_inner_callable_abi_for_storage_abi(
        self,
        abi: CallableStorageAbi | None,
    ) -> str | None:
        child = self._ref_inner_callable_storage_abi(None, abi)
        return "clean" if child is not None and child.kind == "callable" else None

    def _array_element_callable_storage_abi(
        self,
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
        self,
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

    @override
    def _tuple_child_callable_storage_abi(
        self,
        tuple_callable_storage_abi: CallableStorageAbi | None,
        index: int,
    ) -> CallableStorageAbi | None:
        if tuple_callable_storage_abi is None:
            return None
        return tuple_callable_storage_abi.child_at("tuple", index)

    def _tuple_child_callable_storage_abis(
        self,
        tuple_callable_storage_abi: CallableStorageAbi | None,
    ) -> tuple[CallableStorageAbi | None, ...]:
        return self._callable_storage_children_for(tuple_callable_storage_abi, "tuple")

    def _variant_member_callable_storage_abi(
        self,
        variant_callable_storage_abi: CallableStorageAbi | None,
        index: int,
    ) -> CallableStorageAbi | None:
        if variant_callable_storage_abi is None:
            return None
        return variant_callable_storage_abi.child_at("variant", index)

    def _variant_member_callable_storage_abis(
        self,
        variant_callable_storage_abi: CallableStorageAbi | None,
    ) -> tuple[CallableStorageAbi | None, ...]:
        return self._callable_storage_children_for(
            variant_callable_storage_abi, "variant"
        )
