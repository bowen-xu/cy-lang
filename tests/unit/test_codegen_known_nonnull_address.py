"""Verify known-nonnull address null-check elision and nullable pointer trap preservation."""

from __future__ import annotations

import os
import unittest
from typing import Protocol, cast, runtime_checkable
from unittest import mock

from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.ir_backend_registry import (
    PRODUCER_BACKEND_ENV,
    create_default_ir_backend_provider,
)
from cyc.codegen.llvm_gen import LLVMCodeGen
from cyc.codegen.memory_contracts import ir_struct_element_count
from cyc.hir.nodes import (
    HirArrayType,
    HirPrimitiveType,
    HirType,
    PrimitiveKind,
)
from cyc.lljit_loader import load_lljit
from cyc.mir.ir import MirFunction, MirInstr, MirModule, MirOperand, MirVar, Opcode
from tests.integration.lljit_execution_helpers import (
    run_linked_main_result_isolated,
    run_linked_main_value,
)
from tests.integration.ref_model_helpers import compile_source
from tests.llvm_ir_assertions import extract_ir_function
from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider

__all__: list[str] = ["KnownNonnullAddressCodegenTests"]


class _LLJITVerifier(Protocol):
    """Declare the IR verification entry point exposed by the LLJIT module."""

    def verify_ir(self, ir: str, *, module_name: str = ...) -> None:
        """Verify textual LLVM IR."""

        ...


@runtime_checkable
class _ClosableProvider(Protocol):
    """Declare optional provider lifecycle cleanup capability."""

    def close(self) -> None:
        """Release native IR context handles."""

        ...


def _count_null_traps(ir_text: str) -> int:
    """Count runtime ``cy_panic_null_ref`` call sites in an LLVM IR snippet."""

    return ir_text.count("call void @cy_panic_null_ref()") + ir_text.count(
        'call void @"cy_panic_null_ref"()'
    )


def _compile_both_providers(source: str) -> tuple[tuple[str, str], ...]:
    """Compile Cy source through both the default native provider and legacy test provider."""

    _, native_ir = compile_source(source)
    _, legacy_ir = compile_source(
        source,
        ir_backend_provider=create_test_ir_backend_provider(),
    )
    return (("native", native_ir), ("legacy", legacy_ir))


class KnownNonnullAddressCodegenTests(unittest.TestCase):
    """Test static non-null address elision and runtime null-dereference traps."""

    def test_native_provider_marks_builder_alloca_as_alloca_instruction(self) -> None:
        """Verify ``NativeIRProvider.builder_alloca`` exposes the ``AllocaInstr`` capability."""

        with mock.patch.dict(os.environ, {PRODUCER_BACKEND_ENV: "native"}):
            provider: IRBackendProvider = create_default_ir_backend_provider()
        try:
            i64 = provider.int_type(64)
            fn_type = provider.function_type(i64, ())
            module = provider.module("alloca_capability_probe")
            function = provider.function(module, fn_type, "probe")
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)
            slot = provider.builder_alloca(builder, i64, "slot")
            loaded = provider.builder_load(builder, slot, "loaded")

            self.assertTrue(provider.is_backend_instance(slot, "AllocaInstr"))
            self.assertTrue(provider.is_backend_instance(slot, "Instruction"))
            self.assertFalse(provider.is_backend_instance(loaded, "AllocaInstr"))
        finally:
            if isinstance(provider, _ClosableProvider):
                provider.close()

    def test_local_scalars_for_range_classes_arrays_and_globals_emit_zero_null_checks(
        self,
    ) -> None:
        """Verify direct local stack slots, inbounds aggregate GEPs, and globals omit null traps."""

        source = """
        class Base:
            base_val: int64
            def __init__(self, base_val: int64):
                self.base_val = base_val

        class Point(Base):
            x: int64
            y: int64
            def __init__(self, x: int64, y: int64):
                self.base_val = 100
                self.x = x
                self.y = y

        G_BIAS: int64 = 7

        def compute(n: int64) -> int64:
            global G_BIAS
            p = Point(3, 4)
            p.x = p.x + p.base_val + G_BIAS
            G_BIAS = G_BIAS + 1
            arr = array[int64, 4]([10, 20, 30, 40])
            arr[2] = arr[1] + 5
            variant_local: int64 | float64 = 9
            total: int64 = 0
            for i in range(n):
                total = total + i
            if isinstance(variant_local, int64):
                total = total + variant_local
            return total + p.x + p.y + arr[2] + G_BIAS

        def main() -> int64:
            return compute(5)
        """
        for label, ir_text in _compile_both_providers(source):
            with self.subTest(provider=label):
                compute_ir = extract_ir_function(ir_text, "compute")
                self.assertEqual(_count_null_traps(compute_ir), 0, compute_ir)

        _, native_ir = compile_source(source)
        # total = (0+1+2+3+4) + 9 = 19; p.x = 110; p.y = 4; arr[2] = 25; G_BIAS = 8 -> 166
        self.assertEqual(
            run_linked_main_value(native_ir, module_name="nonnull_locals_value"),
            166,
        )

    def test_local_list_allocas_and_nested_list_calls_emit_zero_caller_null_checks(
        self,
    ) -> None:
        """Verify local ``list[int64]`` slots and cleanup flags emit no null traps in caller IR."""

        source = """
        def head(xs: list[int64]) -> int64:
            return xs[0]

        def build_and_sum() -> int64:
            local_items: list[int64] = [10, 20]
            nested_val: int64 = head([head([32])])
            return head(local_items) + nested_val

        def main() -> int64:
            return build_and_sum()
        """
        for label, ir_text in _compile_both_providers(source):
            with self.subTest(provider=label):
                caller_ir = extract_ir_function(ir_text, "build_and_sum")
                callee_ir = extract_ir_function(ir_text, "head")
                self.assertEqual(_count_null_traps(caller_ir), 0, caller_ir)
                # ``head`` dereferences the ``ref[int64]`` pointer returned by ``__getitem__``.
                self.assertEqual(_count_null_traps(callee_ir), 1, callee_ir)

        _, native_ir = compile_source(source)
        self.assertEqual(
            run_linked_main_value(native_ir, module_name="nonnull_list_caller"),
            42,
        )

    def test_out_of_bounds_synthetic_constant_gep_keeps_null_trap(self) -> None:
        """Verify synthetic out-of-bounds constant GEPs are not treated as known-nonnull."""

        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        array_type: HirType = HirArrayType(inner=int64_type, size=4)
        verifier = cast(_LLJITVerifier, cast(object, load_lljit()))

        struct_provider = create_default_ir_backend_provider()
        try:
            i64_llvm = struct_provider.int_type(64)
            pair_llvm = struct_provider.literal_struct_type((i64_llvm, i64_llvm))
            self.assertEqual(ir_struct_element_count(pair_llvm), 2)
        finally:
            if isinstance(struct_provider, _ClosableProvider):
                struct_provider.close()

        for case_name, bad_index in (
            ("negative_array_index", -1),
            ("past_end_array_index", 4),
        ):
            with self.subTest(case=case_name):
                func = MirFunction(name="probe_oob", return_type=int64_type)
                slot = MirVar(name="%slot", type=array_type)
                elem_ptr = MirVar(name="%elem_ptr", type=int64_type)
                loaded = MirVar(name="%loaded", type=int64_type)
                entry = func.new_block("entry")
                entry.instructions.extend(
                    [
                        MirInstr(opcode=Opcode.ALLOCA, dest=slot),
                        MirInstr(
                            opcode=Opcode.GEP,
                            dest=elem_ptr,
                            lhs=MirOperand(kind="var", value=slot),
                            rhs=MirOperand(kind="const", value=bad_index),
                        ),
                        MirInstr(
                            opcode=Opcode.LOAD,
                            dest=loaded,
                            lhs=MirOperand(kind="var", value=elem_ptr),
                        ),
                    ]
                )
                entry.terminator = MirInstr(
                    opcode=Opcode.RET,
                    lhs=MirOperand(kind="var", value=loaded),
                )

                codegen = LLVMCodeGen("oob_gep_probe")
                backend = codegen.ir_backend()
                try:
                    _ = codegen.generate(
                        MirModule(name="oob_gep_probe", functions=[func])
                    )
                    ir_text = backend.module_ir(codegen.module)
                finally:
                    if isinstance(backend, _ClosableProvider):
                        backend.close()
                verifier.verify_ir(ir_text, module_name="oob_gep_probe")
                self.assertEqual(
                    _count_null_traps(extract_ir_function(ir_text, "probe_oob")),
                    1,
                )

    def test_dynamic_and_oob_var_fixed_array_gep_keep_null_traps(self) -> None:
        """Verify dynamic runtime array indices and OOB constant var GEPs retain null traps."""

        dynamic_source = """
        def read_dyn(i: int64) -> int64:
            arr = array[int64, 4]([10, 20, 30, 40])
            return arr[i]

        def main() -> int64:
            return read_dyn(2)
        """
        for label, ir_text in _compile_both_providers(dynamic_source):
            with self.subTest(provider=label):
                read_dyn_ir = extract_ir_function(ir_text, "read_dyn")
                self.assertEqual(_count_null_traps(read_dyn_ir), 1, read_dyn_ir)

        _, native_ir = compile_source(dynamic_source)
        self.assertEqual(
            run_linked_main_value(native_ir, module_name="dynamic_array_gep_value"),
            30,
        )

        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        array_type: HirType = HirArrayType(inner=int64_type, size=4)
        verifier = cast(_LLJITVerifier, cast(object, load_lljit()))
        for case_name, const_val, expected_traps in (
            ("inbounds_const_var_index", 2, 0),
            ("negative_const_var_index", -1, 1),
            ("past_end_const_var_index", 4, 1),
        ):
            with self.subTest(case=case_name):
                func = MirFunction(name="probe_var_gep", return_type=int64_type)
                slot = MirVar(name="%slot", type=array_type)
                idx_var = MirVar(name="%idx", type=int64_type)
                elem_ptr = MirVar(name="%elem_ptr", type=int64_type)
                loaded = MirVar(name="%loaded", type=int64_type)
                entry = func.new_block("entry")
                entry.instructions.extend(
                    [
                        MirInstr(opcode=Opcode.ALLOCA, dest=slot),
                        MirInstr(
                            opcode=Opcode.ADD,
                            dest=idx_var,
                            lhs=MirOperand(kind="const", value=const_val),
                            rhs=MirOperand(kind="const", value=0),
                        ),
                        MirInstr(
                            opcode=Opcode.GEP,
                            dest=elem_ptr,
                            lhs=MirOperand(kind="var", value=slot),
                            rhs=MirOperand(kind="var", value=idx_var),
                        ),
                        MirInstr(
                            opcode=Opcode.LOAD,
                            dest=loaded,
                            lhs=MirOperand(kind="var", value=elem_ptr),
                        ),
                    ]
                )
                entry.terminator = MirInstr(
                    opcode=Opcode.RET,
                    lhs=MirOperand(kind="var", value=loaded),
                )

                codegen = LLVMCodeGen("var_gep_probe")
                backend = codegen.ir_backend()
                try:
                    _ = codegen.generate(
                        MirModule(name="var_gep_probe", functions=[func])
                    )
                    ir_text = backend.module_ir(codegen.module)
                finally:
                    if isinstance(backend, _ClosableProvider):
                        backend.close()
                verifier.verify_ir(ir_text, module_name="var_gep_probe")
                self.assertEqual(
                    _count_null_traps(extract_ir_function(ir_text, "probe_var_gep")),
                    expected_traps,
                )

    def test_null_ptr_dereference_emits_check_and_traps_at_runtime(self) -> None:
        """Verify null ``ptr[T]`` reads and writes still emit and trigger ``cy_panic_null_ref``."""

        read_source = """
        def read_ptr(p: ptr[int64]) -> int64:
            return p[0]

        def main() -> int64:
            p: ptr[int64] = None
            return read_ptr(p)
        """
        write_source = """
        def write_ptr(p: ptr[int64]):
            p[0] = 99

        def main() -> int64:
            p: ptr[int64] = None
            write_ptr(p)
            return 0
        """
        for case_name, source, fn_name in (
            ("ptr_read", read_source, "read_ptr"),
            ("ptr_write", write_source, "write_ptr"),
        ):
            with self.subTest(case=case_name):
                _, ir_text = compile_source(source)
                self.assertEqual(
                    _count_null_traps(extract_ir_function(ir_text, fn_name)),
                    1,
                )
                result = run_linked_main_result_isolated(
                    ir_text,
                    module_name=f"trap_{case_name}",
                )
                self.assertNotEqual(result.returncode, 0)

    def test_null_ref_and_cref_parameters_and_globals_trap_at_runtime(self) -> None:
        """Verify ``ref[T]`` and ``cref[T]`` parameters, locals, and globals still trap on null."""

        cases: tuple[tuple[str, str, str], ...] = (
            (
                "ref_param_read",
                """
                def read_ref(r: ref[int64]) -> int64:
                    return r()

                def main() -> int64:
                    r: ref[int64] = None
                    return read_ref(r)
                """,
                "read_ref",
            ),
            (
                "ref_param_write",
                """
                def write_ref(r: ref[int64]):
                    r() = 123

                def main() -> int64:
                    r: ref[int64] = None
                    write_ref(r)
                    return 0
                """,
                "write_ref",
            ),
            (
                "cref_param_read",
                """
                def read_cref(c: cref[int64]) -> int64:
                    val: int64 = c
                    return val

                def main() -> int64:
                    p = ptr[int64].null()
                    return read_cref(p.as_cref())
                """,
                "read_cref",
            ),
            (
                "global_ptr_slot_holding_null",
                """
                G_PTR: ptr[int64] = None

                def read_global_ptr() -> int64:
                    return G_PTR[0]

                def main() -> int64:
                    return read_global_ptr()
                """,
                "read_global_ptr",
            ),
            (
                "ref_class_field_gep",
                """
                class Box:
                    value: int64
                    def __init__(self, value: int64):
                        self.value = value

                def read_box_field(r: ref[Box]) -> int64:
                    return r().value

                def main() -> int64:
                    r: ref[Box] = None
                    return read_box_field(r)
                """,
                "read_box_field",
            ),
        )

        for case_name, source, fn_name in cases:
            with self.subTest(case=case_name):
                _, ir_text = compile_source(source)
                self.assertGreaterEqual(
                    _count_null_traps(extract_ir_function(ir_text, fn_name)),
                    1,
                )
                result = run_linked_main_result_isolated(
                    ir_text,
                    module_name=f"trap_{case_name}",
                )
                self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    _ = unittest.main()
