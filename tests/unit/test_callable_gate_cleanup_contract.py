"""Verify callable ABI gate inspection of current cleanup structures."""

from __future__ import annotations

import unittest

from cyc.hir.nodes import HirArrayType, HirPrimitiveType, PrimitiveKind
from cyc.mir.cleanup_models import ArrayCleanupPayload
from cyc.mir.eh import MirAggregateFreeInvokeTerminator
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from tools.compiler_gate_steps.callable_storage_prepare_05 import (
    _list_handlers_use_projected_types,  # pyright: ignore[reportPrivateUsage]  # Verify internal gate inspection contract
)
from tools.compiler_gate_steps.callable_storage_verify_03 import (
    _cleanup_metadata,  # pyright: ignore[reportPrivateUsage]  # Verify internal gate inspection contract
)


class CallableGateCleanupContractTests(unittest.TestCase):
    """The gate recognizes both normal instructions and explicit exception edges."""

    def test_array_cleanup_metadata_accepts_instruction_and_invoke(self) -> None:
        array_type = HirArrayType(
            inner=HirPrimitiveType(kind=PrimitiveKind.INT64), size=1
        )
        payload: ArrayCleanupPayload = {
            "array_type": array_type,
            "callable_storage_abi": None,
            "constructed_count": 1,
            "owns_storage": False,
        }
        instruction = MirInstr(
            opcode=Opcode.ARRAY_CTOR_CLEANUP,
            rhs=MirOperand(kind="const", value=payload),
        )
        invoke = MirAggregateFreeInvokeTerminator(
            slot=MirVar(name="%slot"),
            payload=payload,
            normal_label="normal",
            unwind_label="unwind",
        )
        self.assertEqual(_cleanup_metadata(instruction), payload)
        self.assertEqual(_cleanup_metadata(invoke), payload)
        self.assertIsNone(_cleanup_metadata(MirInstr(opcode=Opcode.TRAP)))

    def test_dispatched_list_handlers_must_use_projected_element_types(self) -> None:
        names = (
            "_emit_list_new",
            "_emit_list_append",
            "_emit_list_get_addr",
            "_emit_list_concat",
        )
        source = "\n".join(
            f"def {name}(host):\n    host._llvm_list_elem_type_from_meta()\n"
            for name in names
        )
        dispatcher = " ".join(names)
        self.assertTrue(_list_handlers_use_projected_types(source, dispatcher))
        self.assertFalse(
            _list_handlers_use_projected_types(source, " ".join(names[:-1]))
        )
        altered = source.replace(
            "_llvm_list_elem_type_from_meta", "_llvm_list_elem_type", 1
        )
        self.assertFalse(_list_handlers_use_projected_types(altered, dispatcher))
