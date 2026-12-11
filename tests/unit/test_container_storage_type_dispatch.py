"""Tests for container element LLVM storage type dispatch."""

from __future__ import annotations

import unittest

from cyc.codegen.container_dict import DictContainerCodegenMixin
from cyc.codegen.container_list import ListContainerCodegenMixin
from cyc.hir.nodes import HirPrimitiveType, HirType, PrimitiveKind
from cyc.mir.callable_storage_abi import CallableStorageAbi


class _RecordingContainerCodegen(
    ListContainerCodegenMixin,
    DictContainerCodegenMixin,
):
    """Record arguments passed by list/dict compatibility entrypoints to the shared resolver."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.result = object()

    def _llvm_container_storage_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
    ) -> object:
        self.calls.append(
            {
                "hir_type": hir_type,
                "callable_storage_abi": callable_storage_abi,
                "clean_callable": clean_callable,
                "ref_inner_callable_abi": ref_inner_callable_abi,
                "tuple_elem_callable_abis": tuple_elem_callable_abis,
                "tuple_elem_tuple_elem_callable_abis": tuple_elem_tuple_elem_callable_abis,
            }
        )
        return self.result


class ContainerStorageTypeDispatchTests(unittest.TestCase):
    """Verify that both legacy entrypoints share the same ABI type resolution rules."""

    def test_list_and_dict_entrypoints_forward_identical_metadata(self) -> None:
        codegen = _RecordingContainerCodegen()
        hir_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        expected_call: dict[str, object] = {
            "hir_type": hir_type,
            "callable_storage_abi": None,
            "clean_callable": True,
            "ref_inner_callable_abi": "clean",
            "tuple_elem_callable_abis": ("clean", None),
            "tuple_elem_tuple_elem_callable_abis": (("clean",), None),
        }

        list_result = codegen._llvm_list_elem_type(
            hir_type,
            clean_callable=True,
            ref_inner_callable_abi="clean",
            tuple_elem_callable_abis=("clean", None),
            tuple_elem_tuple_elem_callable_abis=(("clean",), None),
        )
        dict_result = codegen._llvm_dict_value_type(
            hir_type,
            clean_callable=True,
            ref_inner_callable_abi="clean",
            tuple_elem_callable_abis=("clean", None),
            tuple_elem_tuple_elem_callable_abis=(("clean",), None),
        )

        self.assertIs(list_result, codegen.result)
        self.assertIs(dict_result, codegen.result)
        self.assertEqual(codegen.calls, [expected_call, expected_call])


if __name__ == "__main__":
    unittest.main()
