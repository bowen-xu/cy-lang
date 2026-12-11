"""MIR emission tests for clean-vref indirect calls."""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from cyc.hir.nodes import (
    HirFunction,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.mir.exception_context import CleanVrefInvokeMixin
from cyc.mir.ir import MirBasicBlock, MirFunction, MirOperand, MirVar, Opcode


@dataclass(frozen=True)
class _InvokeRecord:
    """Stores the zero-cost invoke arguments observed during testing."""

    callee: MirOperand
    args: tuple[MirVar, ...]
    dest: MirVar
    return_type: object
    unwind_label: str


class _RecordingCleanVrefLowerer(CleanVrefInvokeMixin):
    """Provides the minimal lowering context required by the clean-vref emitter."""

    def __init__(self, *, unwind_label: str | None) -> None:
        self._unwind_label = unwind_label
        self._current_func = MirFunction(name="caller")
        self._current_block = self._current_func.new_block("entry")
        self.invokes: list[_InvokeRecord] = []

    def _active_zero_cost_call_unwind_label(self) -> str | None:
        return self._unwind_label

    def _zero_cost_function_needs_cleanup(self) -> bool:
        return False

    def _zero_cost_function_cleanup_unwind_label(self, *, force: bool) -> str:
        if not force:
            raise AssertionError("clean-vref cleanup unwind 必须强制创建")
        return "cleanup"

    def _canonical_type(self, hir_type: HirType | None) -> HirType:
        if hir_type is None:
            raise AssertionError("clean-vref receiver 必须具有已解析类型")
        return hir_type

    def _emit_zero_cost_invoke_call(
        self,
        *,
        callee: MirOperand,
        args: list[MirVar],
        dest: MirVar,
        return_type: object,
        unwind_label: str,
        normal_label_prefix: str = "invoke_normal",
    ) -> MirBasicBlock:
        del normal_label_prefix
        self.invokes.append(
            _InvokeRecord(
                callee=callee,
                args=tuple(args),
                dest=dest,
                return_type=return_type,
                unwind_label=unwind_label,
            )
        )
        return self._current_block


class CleanVrefInvokeTests(unittest.TestCase):
    """Verifies shared clean-vref ABI emission invariants for sequence/iterator."""

    def test_emitter_extracts_receiver_and_method_before_invoke(self) -> None:
        lowerer = _RecordingCleanVrefLowerer(unwind_label="catch")
        receiver = MirVar(
            name="%receiver",
            type=HirVrefType(inner=HirUnresolvedType(name="Sequence")),
        )
        argument = MirVar(
            name="%index",
            type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        result = MirVar(
            name="%result",
            type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        method = HirFunction(name="Sequence____getitem__", params=[], body=[])

        emitted = lowerer._emit_clean_vref_method_invoke(
            receiver,
            method,
            [argument],
            result,
        )

        self.assertTrue(emitted)
        self.assertEqual(
            [instruction.opcode for instruction in lowerer._current_block.instructions],
            [Opcode.VREF_CALL, Opcode.VREF_CALL],
        )
        raw_extract, method_extract = lowerer._current_block.instructions
        self.assertEqual(raw_extract.rhs.value, {"extract_raw_object": True})
        self.assertEqual(method_extract.rhs.value["method"], method)
        self.assertEqual(method_extract.rhs.value["vref_abi"], "clean")
        self.assertEqual(len(lowerer.invokes), 1)
        self.assertEqual(lowerer.invokes[0].unwind_label, "catch")
        self.assertEqual(lowerer.invokes[0].dest, result)
        self.assertEqual(lowerer.invokes[0].args[1], argument)

    def test_emitter_defers_when_call_site_has_no_unwind_edge(self) -> None:
        lowerer = _RecordingCleanVrefLowerer(unwind_label=None)
        receiver = MirVar(
            name="%receiver",
            type=HirVrefType(inner=HirUnresolvedType(name="Sequence")),
        )
        result = MirVar(
            name="%result",
            type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        method = HirFunction(name="Sequence____len__", params=[], body=[])

        emitted = lowerer._emit_clean_vref_method_invoke(receiver, method, [], result)

        self.assertFalse(emitted)
        self.assertEqual(lowerer._current_block.instructions, [])
        self.assertEqual(lowerer.invokes, [])


if __name__ == "__main__":
    unittest.main()
