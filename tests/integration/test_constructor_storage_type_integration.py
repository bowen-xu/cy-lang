"""Verify the MIR storage type for direct class construction."""

from __future__ import annotations

import unittest

from cyc.hir.nodes import HirFunction, HirUnresolvedType, HirVarDecl
from cyc.mir.ir import MirInstr, MirVar, Opcode
from cyc.mir.lower import MirLowerer
from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source


class ConstructorStorageTypeIntegrationTests(unittest.TestCase):
    """Construction slots must carry the actual object type resolved during semantic analysis."""

    def test_direct_constructor_slots_keep_concrete_type_and_behavior(self) -> None:
        module, ir = compile_source(
            """
            class Base:
                value: int64
                def __init__(self, value: int64):
                    self.value = value

            class Child(Base):
                extra: int64
                def __init__(self, value: int64):
                    self.value = value
                    self.extra = 5

            def main() -> int64:
                inferred = Base(10)
                annotated: Base = Base(12)
                derived: Base = Child(20)
                return inferred.value + annotated.value + derived.value
            """
        )
        lowered = MirLowerer().lower_module(module)
        main = next(
            function for function in lowered.functions if function.name == "main"
        )
        slots = {local.name: local for local in main.locals}
        for name, expected in (
            ("%inferred_addr", "Base"),
            ("%annotated_addr", "Base"),
            ("%derived_addr", "Child"),
        ):
            with self.subTest(name=name):
                slot_type = slots[name].type
                self.assertIsInstance(slot_type, HirUnresolvedType)
                assert isinstance(slot_type, HirUnresolvedType)
                self.assertEqual(slot_type.name, expected)
        reset_jit_state()
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "constructor_slot_type"), 42
        )

    def test_specialized_generic_constructor_keeps_concrete_type(self) -> None:
        module, ir = compile_source(
            """
            class Box[T]:
                value: T
                def __init__(self, value: T):
                    self.value = value

            def main() -> int64:
                box: Box[int64] = Box[int64](42)
                return box.value
            """
        )
        lowered = MirLowerer().lower_module(module)
        main = next(
            function for function in lowered.functions if function.name == "main"
        )
        slot = next(local for local in main.locals if local.name == "%box_addr")
        self.assertIsInstance(slot.type, HirUnresolvedType)
        hir_main = next(
            decl
            for decl in module.declarations
            if isinstance(decl, HirFunction) and decl.name == "main"
        )
        declaration = next(
            stmt for stmt in hir_main.body if isinstance(stmt, HirVarDecl)
        )
        assert declaration.initializer is not None
        self.assertIs(slot.type, declaration.initializer.resolved_type)
        reset_jit_state()
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "generic_constructor_slot_type"),
            42,
        )

    def test_class_return_materialization_keeps_return_type(self) -> None:
        module, ir = compile_source(
            """
            class Box:
                value: int64
                def __init__(self, value: int64):
                    self.value = value

            def make() -> Box:
                return Box(42)

            def main() -> int64:
                box = make()
                return box.value
            """
        )
        lowered = MirLowerer().lower_module(module)
        make = next(
            function for function in lowered.functions if function.name == "make"
        )
        returns = [
            block.terminator
            for block in make.blocks.values()
            if isinstance(block.terminator, MirInstr)
            and block.terminator.opcode == Opcode.RET
        ]
        self.assertEqual(len(returns), 1)
        terminator = returns[0]
        assert isinstance(terminator, MirInstr)
        assert terminator.lhs is not None
        result = terminator.lhs.value
        self.assertIsInstance(result, MirVar)
        assert isinstance(result, MirVar)
        self.assertIs(result.type, make.return_type)
        reset_jit_state()
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "class_return_type"), 42
        )
