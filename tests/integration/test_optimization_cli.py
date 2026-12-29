import json
import inspect
import os
import platform
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

from cyc.build_backend import check_in_process_linker_capabilities
from cyc import support as support_module
from cyc.lljit_loader import load_lljit
from cyc.target_info import default_triple

from cyc.compiler import _run_post_inference_hir_passes
from cyc.compiler import compile_file as _compile_file
from cyc.compiler import CompileError
from cyc.grounding.grounded import GroundedFunction, GroundedFunctionKind, InlinePolicy, is_supported_inline_primitive
from cyc.grounding.grounding_space import (
    GroundingSpace,
    all_grounded_functions,
    all_primitive_functions,
    primitive_methods,
    requires_runtime_support_source,
    support_sources,
)
from cyc.hir.modules import load_semantic_hir
from cyc.interface_abi import collect_interface_abi_manifests
from cyc.interface_abi_ir_syntax import global_array_initializer_body, symbol_refs
from cyc.interface_abi_manifest_parsing import parse_type_object_result_layout_descriptor
from cyc.mir.ir import Opcode
from cyc.mir.lower import MirLowerer
from cyc.optimization import (
    assert_no_inline_primitive_calls,
    inline_primitive_symbols,
    optimize_ir,
    parse_optimization_level,
)
from cyc.support import emit_object, ir_needs_zero_cost_eh_execution, jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import ir_function
from tests.unit.codegen_ir_helpers import LLVMCodeGen, create_test_ir_backend_provider
from tools.compare_fibonacci_perf import assert_clean_fibonacci_hot_path, assert_direct_native_fibonacci_call
from tools.compiler_gate_probe_contract import llvm_reachable_cleanup_ir


# Optimization suite retains fine-grained typed-pointer IR text assertions; CLI subprocesses still cover the default native producer.
compile_file = partial(
    _compile_file,
    ir_backend_provider=create_test_ir_backend_provider(),
)


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CY = os.path.join(ROOT, "cy")


def _assert_linked_result_layout_drop_is_declared(
    case: unittest.TestCase, ir: str, dependency_ir: str
) -> None:
    """Verify the actual result layout used and its drop declarations based on source type id."""
    source = collect_interface_abi_manifests([dependency_ir])
    dependency_layouts = [
        layout
        for layout in source.result_layout_headers
        if layout.symbol == "__cy_type_object_result_layout_dep_Dog"
    ]
    case.assertEqual(len(dependency_layouts), 1)
    expected_type_id = dependency_layouts[0].actual_type_id & ((1 << 64) - 1)
    layout_symbols = symbol_refs(
        global_array_initializer_body(ir, "__cy_type_object_result_layouts")
    )
    linked = [
        parse_type_object_result_layout_descriptor(ir, symbol)
        for symbol in layout_symbols
        if symbol.startswith("__cy_linked_type_object_result_layout_")
    ]
    matches = [
        layout
        for layout in linked
        if (layout.actual_type_id & ((1 << 64) - 1)) == expected_type_id
    ]
    case.assertEqual(len(matches), 1)
    drop = matches[0].drop_helper_symbol
    case.assertIsNotNone(drop)
    case.assertRegex(ir, rf'declare void @"?{re.escape(drop or "")}"?\(')


class OptimizationCliTests(unittest.TestCase):
    _in_process_linker_available: bool | None = None

    def setUp(self):
        if self._current_test_invokes_default_executable_build() and not self._has_in_process_linker():
            self.skipTest(
                "default cy build executable tests require an in-process linker; "
                "external clang++/c++ linking is disabled"
            )

    @classmethod
    def _has_in_process_linker(cls) -> bool:
        if cls._in_process_linker_available is None:
            cls._in_process_linker_available = check_in_process_linker_capabilities().available
        return cls._in_process_linker_available

    def _current_test_invokes_default_executable_build(self) -> bool:
        method = getattr(type(self), self._testMethodName)
        try:
            source = inspect.getsource(method)
        except OSError:
            return False
        return (
            "subprocess.run" in source
            and "CY" in source
            and '"build"' in source
            and '"--emit"' not in source
        )

    def _latest_profile_run_dir(self, profile_dir: str) -> str:
        latest = os.path.join(profile_dir, "latest")
        if os.path.islink(latest):
            return os.path.realpath(latest)
        elif os.path.isfile(latest):
            with open(latest) as f:
                return f.read().strip()
        else:
            runs_dir = os.path.join(profile_dir, "runs")
            runs = [
                os.path.join(runs_dir, name)
                for name in os.listdir(runs_dir)
                if os.path.isdir(os.path.join(runs_dir, name))
            ]
            return max(runs, key=os.path.getmtime)

    def _load_latest_profile(self, profile_dir: str) -> dict:
        run_dir = self._latest_profile_run_dir(profile_dir)
        with open(os.path.join(run_dir, "profile.json")) as f:
            return json.load(f)

    def _lower_source_to_mir(self, source: str, tmpdir: str):
        path = os.path.join(tmpdir, "case.cy")
        with open(path, "w") as f:
            f.write(textwrap.dedent(source).lstrip())
        hir_module = load_semantic_hir(
            path,
            search_paths=[tmpdir, ROOT],
            compiled={},
            include_entry_declarations=True,
        )
        hir_module = _run_post_inference_hir_passes(hir_module)
        return MirLowerer().lower_module(hir_module)

    def _mir_function(self, mir_module, name: str):
        for func in mir_module.functions:
            if func.name == name:
                return func
        raise AssertionError(f"MIR function not found: {name}")

    def _mir_call_targets(self, func) -> set[str]:
        targets: set[str] = set()
        for block in func.blocks.values():
            for instr in block.instructions:
                if (
                    getattr(instr, "opcode", None) == Opcode.CALL
                    and instr.lhs is not None
                    and instr.lhs.kind == "const"
                ):
                    targets.add(instr.lhs.value)
            terminator_callee = getattr(getattr(block, "terminator", None), "callee", None)
            if terminator_callee is not None and terminator_callee.kind == "const":
                targets.add(terminator_callee.value)
        return targets

    def test_post_inference_does_not_repeat_const_evaluation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "const_case.cy")
            with open(path, "w") as source_file:
                source_file.write(
                    "value: const[int64] = 4\n\n"
                    "def main() -> int64:\n"
                    "    return value\n"
                )
            hir_module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )
            with mock.patch("cyc.hir.modules.ConstEvaluator") as const_evaluator:
                _run_post_inference_hir_passes(hir_module)
            const_evaluator.assert_not_called()

    def test_parse_optimization_levels(self):
        self.assertEqual(parse_optimization_level(None), 0)
        self.assertEqual(parse_optimization_level("-O0"), 0)
        self.assertEqual(parse_optimization_level("O1"), 1)
        self.assertEqual(parse_optimization_level("2"), 2)
        self.assertEqual(parse_optimization_level(3), 3)
        with self.assertRaises(ValueError):
            parse_optimization_level("-O9")

    def test_optimize_ir_runs_llvm_passes(self):
        ir = textwrap.dedent("""
            ; ModuleID = "opt"
            target triple = "arm64-apple-darwin"

            define i64 @main() {
            entry:
              %value = add i64 1, 2
              ret i64 %value
            }
        """)

        optimized = optimize_ir(ir, 3)

        self.assertIn("ret i64 3", optimized)
        self.assertNotIn("add i64 1, 2", optimized)

    def test_inline_primitive_call_checker_rejects_optimized_leak(self):
        ir = textwrap.dedent("""
            ; ModuleID = "inline-leak"
            target triple = "arm64-apple-darwin"

            define i64 @main() {
            entry:
              %value = call i64 @"_add_int64_int64"(i64 1, i64 2)
              ret i64 %value
            }
        """)

        with self.assertRaisesRegex(RuntimeError, "_add_int64_int64"):
            assert_no_inline_primitive_calls(ir, 3)

        assert_no_inline_primitive_calls(ir, 0)

    def test_inline_primitive_call_checker_rejects_invoke_leak(self):
        ir = textwrap.dedent("""
            ; ModuleID = "inline-invoke-leak"
            target triple = "arm64-apple-darwin"

            declare i32 @__gxx_personality_v0(...)

            define i64 @main() personality i8* bitcast (i32 (...)* @__gxx_personality_v0 to i8*) {
            entry:
              %value = invoke i64 @"_add_int64_int64"(i64 1, i64 2)
                  to label %normal unwind label %landing

            normal:
              ret i64 %value

            landing:
              %lp = landingpad { i8*, i32 }
                  cleanup
              resume { i8*, i32 } %lp
            }
        """)

        with self.assertRaisesRegex(RuntimeError, "_add_int64_int64"):
            assert_no_inline_primitive_calls(ir, 3)

    def test_inline_primitive_call_checker_rejects_symbol_reference_leak(self):
        ir = textwrap.dedent("""
            ; ModuleID = "inline-reference-leak"
            target triple = "arm64-apple-darwin"

            @"leaked_fn" = private global i64 (i64, i64)* @"_add_int64_int64"

            define i64 @main() {
            entry:
              ret i64 0
            }
        """)

        with self.assertRaisesRegex(RuntimeError, "reference survived.*_add_int64_int64"):
            assert_no_inline_primitive_calls(ir, 3)

    def test_inline_primitive_checker_handles_quoted_global_names(self):
        ir = textwrap.dedent("""
            ; ModuleID = "inline-quoted-reference-leak"
            target triple = "arm64-apple-darwin"

            define internal i64 @"_add.int64.int64"(i64 %lhs, i64 %rhs) {
            entry:
              %value = add i64 %lhs, %rhs
              ret i64 %value
            }

            define i64 @main() {
            entry:
              %value = call i64 @"_add.int64.int64"(i64 1, i64 2)
              ret i64 %value
            }
        """)

        with mock.patch("cyc.optimization.inline_primitive_symbols", return_value=frozenset({"_add.int64.int64"})):
            with self.assertRaisesRegex(RuntimeError, "call survived.*_add\\.int64\\.int64"):
                assert_no_inline_primitive_calls(ir, 3)

    def test_inline_primitive_call_checker_rejects_external_declaration_leak(self):
        ir = textwrap.dedent("""
            ; ModuleID = "inline-declaration-leak"
            target triple = "arm64-apple-darwin"

            declare i64 @"_add_int64_int64"(i64, i64)

            define i64 @main() {
            entry:
              ret i64 0
            }
        """)

        with self.assertRaisesRegex(RuntimeError, "declaration survived.*_add_int64_int64"):
            assert_no_inline_primitive_calls(ir, 3)

    def test_inline_primitive_call_checker_rejects_external_definition_leak(self):
        ir = textwrap.dedent("""
            ; ModuleID = "inline-definition-leak"
            target triple = "arm64-apple-darwin"

            define i64 @"_add_int64_int64"(i64 %lhs, i64 %rhs) {
            entry:
              %value = add i64 %lhs, %rhs
              ret i64 %value
            }

            define i64 @main() {
            entry:
              ret i64 0
            }
        """)

        with self.assertRaisesRegex(RuntimeError, "non-internal definition survived.*_add_int64_int64"):
            assert_no_inline_primitive_calls(ir, 3)

    def test_inline_primitive_call_checker_rejects_internal_definition_without_alwaysinline(self):
        ir = textwrap.dedent("""
            ; ModuleID = "inline-definition-without-alwaysinline"
            target triple = "arm64-apple-darwin"

            define internal i64 @"_add_int64_int64"(i64 %lhs, i64 %rhs) {
            entry:
              %value = add i64 %lhs, %rhs
              ret i64 %value
            }

            define i64 @main() {
            entry:
              ret i64 0
            }
        """)

        with self.assertRaisesRegex(RuntimeError, "without alwaysinline.*_add_int64_int64"):
            assert_no_inline_primitive_calls(ir, 3)

    def test_all_always_inline_primitives_have_supported_codegen(self):
        unsupported = [
            grounded.c_symbol or grounded.name
            for grounded in all_grounded_functions()
            if grounded.kind == GroundedFunctionKind.INLINE_PRIMITIVE
            and grounded.inline_policy == InlinePolicy.ALWAYS
            and not is_supported_inline_primitive(grounded)
        ]

        self.assertEqual([], unsupported)

    def test_inline_primitive_support_uses_grounded_name_not_c_symbol_prefix(self):
        supported_with_custom_symbol = GroundedFunction(
            "__add__",
            ("int64", "int64"),
            "int64",
            "_cy_builtin_add64",
            kind=GroundedFunctionKind.INLINE_PRIMITIVE,
            inline_policy=InlinePolicy.ALWAYS,
        )
        unsupported_prefix_collision = GroundedFunction(
            "__checked_add__",
            ("int64", "int64"),
            "int64",
            "_add_checked_int64_int64",
            kind=GroundedFunctionKind.INLINE_PRIMITIVE,
            inline_policy=InlinePolicy.ALWAYS,
        )

        self.assertTrue(is_supported_inline_primitive(supported_with_custom_symbol))
        self.assertFalse(is_supported_inline_primitive(unsupported_prefix_collision))

    def test_inline_primitives_do_not_claim_runtime_support_source(self):
        leaked = [
            (grounded.c_symbol or grounded.name, grounded.support_source)
            for grounded in all_grounded_functions()
            if is_supported_inline_primitive(grounded) and grounded.support_source
        ]

        self.assertEqual([], leaked)

    def test_runtime_support_source_filter_ignores_inline_primitives(self):
        inline_func = GroundedFunction(
            "__add__",
            ("int64", "int64"),
            "int64",
            "_add_int64_int64",
            support_source="support/basic_types.cpp",
            kind=GroundedFunctionKind.INLINE_PRIMITIVE,
            inline_policy=InlinePolicy.ALWAYS,
        )
        runtime_func = GroundedFunction(
            "__str__",
            ("int64",),
            "str",
            "_int64_to_str",
            support_source="support/basic_types.cpp",
        )

        self.assertFalse(requires_runtime_support_source(inline_func))
        self.assertTrue(requires_runtime_support_source(runtime_func))

    def test_grounding_space_uses_cached_primitive_symbol_lookup(self):
        space = GroundingSpace()
        add_i64 = space.function("_add_int64_int64")
        first_add = next(func for func in all_primitive_functions() if func.name == "__add__")

        self.assertIsNotNone(add_i64)
        self.assertEqual("_add_int64_int64", add_i64.c_symbol)
        self.assertIs(first_add, space.function("__add__"))

    def test_grounding_space_uses_cached_primitive_method_signature_lookup(self):
        space = GroundingSpace()

        self.assertEqual(
            "_add_int64_int64",
            space.primitive_method_function("int64", "__add__", ("int64",)).c_symbol,
        )
        self.assertEqual(
            "_neg_int64",
            space.primitive_method_function("int64", "__neg__", ()).c_symbol,
        )
        self.assertIsNone(space.primitive_method_function("int64", "__add__", ()))
        self.assertIs(space.primitive_method_function("int64", "__missing__", ()), False)
        self.assertIs(space.primitive_method_function("missing", "__add__", ("int64",)), False)

    def test_grounding_space_uses_explicit_builtin_visibility(self):
        space = GroundingSpace(
            "generated_print_instance",
            visible_builtin_module="print",
        )

        self.assertIsNotNone(space.function("_print"))

    def test_grounding_registry_enumeration_uses_cached_results(self):
        self.assertIs(all_grounded_functions(), all_grounded_functions())
        self.assertIs(all_primitive_functions(), all_primitive_functions())
        self.assertIs(support_sources(), support_sources())
        self.assertIs(primitive_methods(), primitive_methods())
        self.assertIn("support/eh.cpp", support_sources())
        self.assertIn("_add_int64_int64", {func.c_symbol for func in all_grounded_functions()})
        self.assertEqual("_neg_int64", primitive_methods()["int64"]["__neg__"])
        with self.assertRaises(TypeError):
            primitive_methods()["int64"]["__neg__"] = None
        with self.assertRaises(TypeError):
            primitive_methods()["__test__"] = {}

    def test_generated_primitive_registry_is_in_sync_with_generator(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = os.path.join(tmpdir, "cyc", "grounding")
            os.makedirs(output_dir)
            subprocess.run(
                [sys.executable, os.path.join(ROOT, "generate_basictype_ops.py")],
                cwd=tmpdir,
                check=True,
                capture_output=True,
                text=True,
            )
            with open(os.path.join(output_dir, "primitive_types.py")) as f:
                generated = f.read()
        with open(os.path.join(ROOT, "cyc", "grounding", "primitive_types.py")) as f:
            checked_in = f.read()

        self.assertEqual(checked_in, generated)

    def test_inline_primitive_residual_symbols_are_registry_derived(self):
        supported = frozenset(
            grounded.c_symbol or grounded.name
            for grounded in all_grounded_functions()
            if is_supported_inline_primitive(grounded)
        )

        self.assertGreater(len(supported), 0)
        self.assertEqual(supported, inline_primitive_symbols())

    def test_inline_primitives_are_not_eagerly_emitted(self):
        codegen = LLVMCodeGen("inline_primitives_lazy_probe")
        ir = str(codegen.module)

        self.assertNotIn('"_add_int64_int64"', ir)
        self.assertNotIn('"_sub_int64_int64"', ir)
        self.assertNotIn("declare internal", ir)

    def test_all_supported_inline_primitives_emit_verifiable_internal_bodies(self):
        codegen = LLVMCodeGen("inline_primitives_probe")
        supported = [grounded for grounded in all_grounded_functions() if is_supported_inline_primitive(grounded)]

        self.assertGreater(len(supported), 0)
        for grounded in supported:
            symbol = grounded.c_symbol or grounded.name
            codegen._define_inline_builtin(grounded)
        ir = str(codegen.module)
        for grounded in supported:
            symbol = grounded.c_symbol or grounded.name
            signature = re.search(rf'^define [^\n]+ @"{re.escape(symbol)}"\([^\n]*$', ir, re.MULTILINE)
            self.assertIsNotNone(signature, symbol)
            signature_line = signature.group(0) if signature else ""
            self.assertIn("internal", signature_line, symbol)
            self.assertIn("alwaysinline", signature_line, symbol)
            self.assertIn("nounwind", signature_line, symbol)
            self.assertIn("readnone", signature_line, symbol)
            declaration = re.search(rf'^declare [^\n]+ @"{re.escape(symbol)}"\(', ir, re.MULTILINE)
            self.assertIsNone(declaration, symbol)
        self.assertNotIn("declare internal", ir)
        load_lljit().verify_ir(ir, module_name="inline_primitives_probe")

    def test_native_runtime_does_not_export_inline_primitive_fallbacks(self):
        runtime_symbols = load_lljit().cy_support_runtime_symbols()
        leaked = sorted(set(inline_primitive_symbols()) & set(runtime_symbols))
        self.assertEqual([], leaked)

    def test_compile_file_rejects_optimized_inline_primitive_residuals(self):
        leaked_ir = textwrap.dedent("""
            ; ModuleID = "compile-inline-residual"
            target triple = "arm64-apple-darwin"

            define i64 @main() {
            entry:
              %value = call i64 @"_add_int64_int64"(i64 1, i64 2)
              ret i64 %value
            }
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def main() -> int64:
                        return 0
                """).lstrip())

            with mock.patch("cyc.compiler.optimize_ir", return_value=leaked_ir):
                with self.assertRaisesRegex(RuntimeError, "Inline primitive call survived O3 optimization"):
                    compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

    def test_support_link_rejects_optimized_inline_primitive_residuals(self):
        triple = default_triple()
        leaked_ir = textwrap.dedent(f"""
            ; ModuleID = "linked-inline-residual"
            target triple = "{triple}"

            declare i64 @"_add_int64_int64"(i64, i64)

            define i64 @main() {{
            entry:
              %value = call i64 @"_add_int64_int64"(i64 1, i64 2)
              ret i64 %value
            }}
        """)

        with self.assertRaisesRegex(RuntimeError, "Inline primitive call survived O3 optimization"):
            link_support_into_module(leaked_ir, opt_level=3)

    def test_compile_file_optimization_level_changes_ir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def add() -> int64:
                        return 1 + 2

                    def main() -> int64:
                        return add()
                """).lstrip())

            o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertNotEqual(o0, o3)
        self.assertIn("local_unnamed_addr", o3)

    def test_primitive_operators_lower_to_grounded_inline_calls_in_mir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mir = self._lower_source_to_mir(
                """
                def arithmetic(x: int64, y: int64) -> int64:
                    return (x + y) * (y - x)

                def quotient(x: int64, y: int64) -> int64:
                    return x // y

                def ratio(x: int64, y: int64) -> float64:
                    return x / y

                def remainder(x: int64, y: int64) -> int64:
                    return x % y

                def bit_ops(x: int64, y: int64) -> int64:
                    return (x & y) | (x ^ y)

                def shifted(x: int64, y: int64) -> int64:
                    return (x << y) >> y

                def less(x: int64, y: int64) -> bool:
                    return x < y

                def float_math(x: float64, y: float64) -> float64:
                    return (x + y) / y

                def float_cmp(x: float64, y: float64) -> bool:
                    return x != y

                def bool_bits(x: bool, y: bool) -> bool:
                    return (x & y) | (x ^ y)

                def mixed(x: int64, y: float64) -> float64:
                    return x + y

                def main() -> int64:
                    return 0
                """,
                tmpdir,
            )

        expected = {
            "arithmetic": {"_add_int64_int64", "_sub_int64_int64", "_mul_int64_int64"},
            "quotient": {"_truncdiv_int64_int64"},
            "ratio": {"_div_int64_int64"},
            "remainder": {"_mod_int64_int64"},
            "bit_ops": {"_and_int64_int64", "_or_int64_int64", "_xor_int64_int64"},
            "shifted": {"_shl_int64_int64", "_shr_int64_int64"},
            "less": {"_lt_int64_int64"},
            "float_math": {"_add_float64_float64", "_div_float64_float64"},
            "float_cmp": {"_ne_float64_float64"},
            "bool_bits": {"_and_bool_bool", "_or_bool_bool", "_xor_bool_bool"},
            "mixed": {"_add_int64_float64"},
        }
        numeric_opcodes = {
            Opcode.ADD,
            Opcode.SUB,
            Opcode.MUL,
            Opcode.DIV,
            Opcode.IDIV,
            Opcode.MOD,
            Opcode.AND,
            Opcode.OR,
            Opcode.XOR,
            Opcode.SHL,
            Opcode.SHR,
            Opcode.CMP_EQ,
            Opcode.CMP_NE,
            Opcode.CMP_LT,
            Opcode.CMP_LE,
            Opcode.CMP_GT,
            Opcode.CMP_GE,
        }

        for name, symbols in expected.items():
            with self.subTest(function=name):
                func = self._mir_function(mir, name)
                self.assertTrue(symbols.issubset(self._mir_call_targets(func)))
                leaked = [
                    instr.opcode
                    for block in func.blocks.values()
                    for instr in block.instructions
                    if instr.opcode in numeric_opcodes
                ]
                self.assertEqual([], leaked)

    def test_user_operator_overload_takes_priority_over_inline_primitive_fallback_in_mir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mir = self._lower_source_to_mir(
                """
                class Box:
                    def __init__(self, value: int64):
                        self.value = value

                    def __add__(self, other: Box) -> int64:
                        return 42

                def main() -> int64:
                    a = Box(1)
                    b = Box(2)
                    return a + b
                """,
                tmpdir,
            )

        main_targets = self._mir_call_targets(self._mir_function(mir, "main"))
        self.assertIn("Box____add__", main_targets)
        self.assertNotIn("_add_int64_int64", main_targets)

    def test_unknown_operator_does_not_silently_fallback_to_add_opcode(self):
        with self.assertRaisesRegex(ValueError, "Unsupported direct numeric opcode fallback"):
            MirLowerer()._map_binop("__future_operator__")

    def test_ir_profile_writes_json_snapshots(self):
        source = textwrap.dedent("""
            def add(x: int64, y: int64) -> int64:
                return x + y

            def main() -> int64:
                return add(20, 22)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            profile_dir = os.path.join(tmpdir, "profile")
            with open(path, "w") as f:
                f.write(source)

            subprocess.run(
                [
                    CY,
                    "ir",
                    "--profile",
                    "--profile-dir",
                    profile_dir,
                    "--profile-snapshots",
                    "summary",
                    path,
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

            profile = self._load_latest_profile(profile_dir)
            run_dir = self._latest_profile_run_dir(profile_dir)
            stage_names = {stage["name"] for stage in profile["stages"]}
            snapshot_kinds = {snapshot["kind"] for snapshot in profile["snapshots"]}

            self.assertEqual(profile["schema_version"], 1)
            self.assertIn("parse.cst", stage_names)
            self.assertIn("mir.lower", stage_names)
            self.assertIn("llvm.codegen", stage_names)
            self.assertIn("hir", snapshot_kinds)
            self.assertIn("mir", snapshot_kinds)
            self.assertIn("llvm-ir", snapshot_kinds)
            self.assertGreater(len(profile["snapshots"]), 0)

            snapshot_path = os.path.join(run_dir, profile["snapshots"][0]["path"])
            with open(snapshot_path) as f:
                snapshot = json.load(f)
            snapshot_text = json.dumps(snapshot, ensure_ascii=False)
            self.assertEqual(snapshot["schema_version"], 1)
            self.assertIn("nodes", snapshot)
            self.assertNotRegex(snapshot_text, r"<[^>]+ object at 0x[0-9a-fA-F]+>")

    def test_primitive_integer_arithmetic_uses_inline_grounded_builtins(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def math(x: int64, y: int64) -> int64:
                        return (x + y) * (x - y)

                    def main() -> int64:
                        return math(5, 3)
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal i64 @"_add_int64_int64"', ir_o0)
        self.assertIn("alwaysinline", ir_o0)
        math_o0 = ir_function(ir_o0, "math")
        self.assertIn('call i64 @"_add_int64_int64"', math_o0)
        self.assertIn('call i64 @"_sub_int64_int64"', math_o0)
        self.assertIn('call i64 @"_mul_int64_int64"', math_o0)

        math_o3 = ir_function(ir_o3, "math")
        self.assertIn(" add i64 ", math_o3)
        self.assertIn(" sub i64 ", math_o3)
        self.assertIn(" mul i64 ", math_o3)
        self.assertNotIn(" nsw ", math_o3)
        self.assertNotIn(" nuw ", math_o3)
        self.assertNotIn("_add_int64_int64", math_o3)
        self.assertNotIn("_sub_int64_int64", math_o3)
        self.assertNotIn("_mul_int64_int64", math_o3)

    def test_imported_module_primitive_operators_use_inline_grounded_builtins(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            with open(dep_path, "w") as f:
                f.write(textwrap.dedent("""
                    def scale(x: int64) -> int64:
                        return (x + 1) * (x - 2)
                """).lstrip())

            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from dep import scale

                    def local(y: int64) -> int64:
                        return scale(y) + (y % 5)

                    def main() -> int64:
                        return local(8)
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        dep_o0 = ir_function(ir_o0, "dep__scale")
        local_o0 = ir_function(ir_o0, "local")
        self.assertIn('call i64 @"_add_int64_int64"', dep_o0)
        self.assertIn('call i64 @"_sub_int64_int64"', dep_o0)
        self.assertIn('call i64 @"_mul_int64_int64"', dep_o0)
        self.assertIn('call i64 @"_add_int64_int64"', local_o0)
        self.assertIn('call i64 @"_mod_int64_int64"', local_o0)

        assert_no_inline_primitive_calls(ir_o3, 3)
        dep_o3 = ir_function(ir_o3, "dep__scale")
        local_o3 = ir_function(ir_o3, "local")
        for symbol in (
            "_add_int64_int64",
            "_sub_int64_int64",
            "_mul_int64_int64",
            "_mod_int64_int64",
        ):
            self.assertNotIn(symbol, dep_o3)
            self.assertNotIn(symbol, local_o3)

    def test_primitive_unary_negation_uses_inline_grounded_builtin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def plus_int(x: int64) -> int64:
                        return +x

                    def plus_float(x: float64) -> float64:
                        return +x

                    def plus_bool(x: bool) -> bool:
                        return +x

                    def neg_int(x: int64) -> int64:
                        return -x

                    def neg_float(x: float64) -> float64:
                        return -x

                    def invert_int(x: int64) -> int64:
                        return ~x

                    def invert_bool(x: bool) -> bool:
                        return ~x

                    def main() -> int64:
                        if plus_int(5) == 5 and plus_float(1.5) > 1.0 and plus_bool(True) and neg_int(5) == -5 and neg_float(1.5) < -1.0 and invert_int(5) == -6 and invert_bool(True) == False:
                            return 0
                        return 1
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal i64 @"_pos_int64"', ir_o0)
        self.assertIn('define internal double @"_pos_float64"', ir_o0)
        self.assertIn('define internal i1 @"_pos_bool"', ir_o0)
        self.assertIn('define internal i64 @"_neg_int64"', ir_o0)
        self.assertIn('define internal double @"_neg_float64"', ir_o0)
        self.assertIn('define internal i64 @"_invert_int64"', ir_o0)
        self.assertIn('define internal i1 @"_invert_bool"', ir_o0)
        plus_int_o0 = ir_function(ir_o0, "plus_int")
        plus_float_o0 = ir_function(ir_o0, "plus_float")
        plus_bool_o0 = ir_function(ir_o0, "plus_bool")
        neg_int_o0 = ir_function(ir_o0, "neg_int")
        neg_float_o0 = ir_function(ir_o0, "neg_float")
        invert_int_o0 = ir_function(ir_o0, "invert_int")
        invert_bool_o0 = ir_function(ir_o0, "invert_bool")
        self.assertIn('call i64 @"_pos_int64"', plus_int_o0)
        self.assertIn('call double @"_pos_float64"', plus_float_o0)
        self.assertIn('call i1 @"_pos_bool"', plus_bool_o0)
        self.assertIn('call i64 @"_neg_int64"', neg_int_o0)
        self.assertIn('call double @"_neg_float64"', neg_float_o0)
        self.assertIn('call i64 @"_invert_int64"', invert_int_o0)
        self.assertIn('call i1 @"_invert_bool"', invert_bool_o0)

        plus_int_o3 = ir_function(ir_o3, "plus_int")
        plus_float_o3 = ir_function(ir_o3, "plus_float")
        plus_bool_o3 = ir_function(ir_o3, "plus_bool")
        neg_int_o3 = ir_function(ir_o3, "neg_int")
        neg_float_o3 = ir_function(ir_o3, "neg_float")
        invert_int_o3 = ir_function(ir_o3, "invert_int")
        invert_bool_o3 = ir_function(ir_o3, "invert_bool")
        self.assertIn("ret i64 %x", plus_int_o3)
        self.assertIn("ret double %x", plus_float_o3)
        self.assertIn("ret i1 %x", plus_bool_o3)
        self.assertIn("sub i64 0", neg_int_o3)
        self.assertIn("fsub double 0.000000e+00", neg_float_o3)
        self.assertIn("xor i64", invert_int_o3)
        self.assertIn("xor i1", invert_bool_o3)
        self.assertNotIn("_pos_int64", plus_int_o3)
        self.assertNotIn("_pos_float64", plus_float_o3)
        self.assertNotIn("_pos_bool", plus_bool_o3)
        self.assertNotIn("_neg_int64", neg_int_o3)
        self.assertNotIn("_neg_float64", neg_float_o3)
        self.assertNotIn("_invert_int64", invert_int_o3)
        self.assertNotIn("_invert_bool", invert_bool_o3)
        assert_no_inline_primitive_calls(ir_o3, 3)

    def test_unsupported_unary_operators_fail_during_semantic_analysis(self):
        cases = {
            "plus_str": 'value: str = +"x"',
            "neg_str": 'value: str = -"x"',
            "invert_float": "value: float64 = ~1.5",
            "neg_bool": "value: bool = -True",
        }
        for name, statement in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmpdir:
                path = os.path.join(tmpdir, "case.cy")
                with open(path, "w") as f:
                    f.write(textwrap.dedent(f"""
                        def main() -> int64:
                            {statement}
                            return 0
                    """).lstrip())

                with self.assertRaisesRegex(CompileError, "Unsupported unary operator"):
                    compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)

    def test_inline_primitive_residual_checker_runs_for_all_optimized_levels(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def math(x: int64, y: int64) -> int64:
                        if x < y:
                            return (x + y) * (y - x)
                        return (x & y) | (x ^ y)

                    def quotient(x: int64, y: int64) -> int64:
                        return x // y

                    def ratio(x: int64, y: int64) -> float64:
                        return x / y

                    def remainder(x: int64, y: int64) -> int64:
                        return x % y

                    def main() -> int64:
                        return math(3, 5)
                """).lstrip())

            optimized_by_level = {
                level: compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=level)
                for level in (1, 2, 3)
            }

        for level, ir in optimized_by_level.items():
            with self.subTest(opt_level=level):
                assert_no_inline_primitive_calls(ir, level)
                math_ir = ir_function(ir, "math")
                self.assertNotIn("_add_int64_int64", math_ir)
                self.assertNotIn("_sub_int64_int64", math_ir)
                self.assertNotIn("_mul_int64_int64", math_ir)
                self.assertNotIn("_lt_int64_int64", math_ir)
                self.assertNotIn("_and_int64_int64", math_ir)
                self.assertNotIn("_or_int64_int64", math_ir)
                self.assertNotIn("_xor_int64_int64", math_ir)
                quotient_ir = ir_function(ir, "quotient")
                ratio_ir = ir_function(ir, "ratio")
                remainder_ir = ir_function(ir, "remainder")
                self.assertIn("sdiv i64", quotient_ir)
                self.assertIn("fdiv double", ratio_ir)
                self.assertIn("srem i64", remainder_ir)
                self.assertNotIn("_truncdiv_int64_int64", quotient_ir)
                self.assertNotIn("_div_int64_int64", ratio_ir)
                self.assertNotIn("_mod_int64_int64", remainder_ir)

    def test_repository_fibonacci_hot_path_stays_clean(self):
        ir_o3 = compile_file(os.path.join(ROOT, "benchmarks", "fibonacci", "fibonacci.cy"), search_paths=[ROOT], compiled={}, opt_level=3)

        assert_clean_fibonacci_hot_path(ir_o3)
        fib_ir = ir_function(ir_o3, "fibonacci")

    def test_zero_cost_exception_mainline_matrix_stays_clean(self):
        cases = {
            "direct_try_except": (
                """
                def fail() -> int64:
                    raise ValueError("bad")
                    return 0

                def main() -> int64:
                    try:
                        return fail()
                    except ValueError:
                        return 1
                """,
                ("fail", "main"),
            ),
            "user_exception_payload": (
                """
                class MyError(Exception):
                    def __init__(self, code: int64):
                        self.code = code

                def fail() -> int64:
                    raise MyError(7)
                    return 0

                def main() -> int64:
                    try:
                        return fail()
                    except MyError as e:
                        return e.code
                """,
                ("MyError____init__", "fail", "main"),
            ),
            "callable_try_except": (
                """
                def fail(x: int64) -> int64:
                    raise ValueError("bad")
                    return x

                def apply(f: callable[[int64], int64]) -> int64:
                    return f(1)

                def main() -> int64:
                    try:
                        return apply(fail)
                    except ValueError:
                        return 1
                """,
                ("fail", "apply", "main"),
            ),
            "vref_try_except": (
                """
                class Runner:
                    @interface
                    def run(self) -> int64: ...

                class Dog:
                    def run(self) -> int64:
                        raise ValueError("bad")
                        return 0

                def main() -> int64:
                    d = Dog()
                    item = vref[Runner](d)
                    try:
                        return item.run()
                    except ValueError:
                        return 1
                """,
                ("Dog__run", "main"),
            ),
            "type_object_static_try_except": (
                """
                class Runner:
                    @interface
                    @staticmethod
                    def run(x: int64) -> int64: ...

                class Dog:
                    @staticmethod
                    def run(x: int64) -> int64:
                        if x < 0:
                            raise ValueError("bad")
                        return x

                def main() -> int64:
                    t: type[Runner] = Dog
                    try:
                        return t.run(-1)
                    except ValueError:
                        return 1
                """,
                ("Dog__run", "main"),
            ),
            "type_object_constructor_variant_try_except": (
                """
                class Runner:
                    @interface
                    def run(self) -> int64: ...

                class Dog:
                    def __init__(self, x: int64):
                        if x < 0:
                            raise ValueError("bad")
                        self.x = x

                    def run(self) -> int64:
                        return self.x

                def main() -> int64:
                    t: type[Runner] = Dog
                    try:
                        item = t(-1)
                        return 0
                    except ValueError:
                        return 1
                """,
                ("Dog____init__", "main"),
            ),
            "type_object_owned_result_vref_try_except": (
                """
                class Runner:
                    @interface
                    def run(self) -> int64: ...

                class Dog:
                    def __init__(self, values: list[int64], fail: bool):
                        if fail:
                            raise ValueError("bad")
                        self.value = len(values)

                    def run(self) -> int64:
                        return self.value

                def main() -> int64:
                    t: type[Runner] = Dog
                    try:
                        return vref[Runner](t([1, 2], True)).run()
                    except ValueError:
                        return 1
                """,
                ("Dog____init__", "Dog__run", "main"),
            ),
            "module_global_class_lifecycle": (
                """
                class Box:
                    value: int64

                    def __init__(self):
                        self.value = 41

                    def __del__(self):
                        pass

                box: Box = Box()

                def main() -> int64:
                    try:
                        return box.value + 1
                    except ValueError:
                        return 0
                """,
                ("Box____init__", "Box____del__", "__cy_module_init", "__cy_module_fini", "main"),
            ),
            "module_global_class_lifecycle_with_storage_base": (
                """
                class Base:
                    value: int64

                class Child(Base):
                    extra: int64

                    def __init__(self, value: int64):
                        self.value = value
                        self.extra = value + 1

                    def get(self) -> int64:
                        return self.value + self.extra

                child: Child = Child(41)

                def main() -> int64:
                    try:
                        return child.get()
                    except ValueError:
                        return 0
                """,
                ("Child____init__", "Child__get", "__cy_module_init", "__cy_module_fini", "main"),
            ),
            "module_global_class_lifecycle_with_callable_storage_base": (
                """
                class Base:
                    f: callable[[int64], int64]

                class Child(Base):
                    value: int64

                    def __init__(self, f: callable[[int64], int64], value: int64):
                        self.f = f
                        self.value = value

                    def run(self) -> int64:
                        return self.value

                def inc(x: int64) -> int64:
                    return x + 1

                child: Child = Child(inc, 41)

                def main() -> int64:
                    try:
                        return child.run()
                    except ValueError:
                        return 0
                """,
                ("Child____init__", "Child__run", "inc", "__cy_module_init", "__cy_module_fini", "main"),
            ),
            "module_global_owned_container_lifecycle": (
                """
                values: list[int64] = [1, 2, 3]

                def main() -> int64:
                    try:
                        return len(values)
                    except ValueError:
                        return 0
                """,
                ("__cy_module_init", "__cy_module_fini", "main"),
            ),
        }

        for case_name, (source, functions) in cases.items():
            with self.subTest(case=case_name):
                with tempfile.TemporaryDirectory() as tmpdir:
                    path = os.path.join(tmpdir, "case.cy")
                    with open(path, "w") as f:
                        f.write(textwrap.dedent(source).lstrip())
                    ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)
                for function_name in functions:
                    with self.subTest(case=case_name, function=function_name):
                        fn_ir = ir_function(ir_o3, function_name)
                        self.assertNotIn("__cy_legacy_exc_state", fn_ir)
                        self.assertNotIn("call_exc_flag", fn_ir)

    def test_unrelated_generic_class_does_not_disable_clean_hot_function_abi(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box[T]:
                        value: T

                        def __init__(self, value: T):
                            self.value = value

                    def hot(n: int64) -> int64:
                        if n <= 1:
                            return n
                        return hot(n - 1) + hot(n - 2)

                    def main() -> int64:
                        return hot(8)
                """).lstrip())

            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        hot_ir = ir_function(ir_o3, "hot")
        self.assertIn("define i64 @hot(i64 %n)", hot_ir)
        self.assertNotIn("__cy_legacy_exc_state", hot_ir)
        self.assertNotIn("call_exc_flag", hot_ir)

    def test_static_template_instances_stay_clean_abi(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def identity[T: int64 | float64](x: T) -> T:
                        return x

                    def sum_all(*xs: int64) -> int64:
                        total = 0
                        for x in xs:
                            total = total + x
                        return total

                    def score(**kw: int64) -> int64:
                        return kw["left"] * 10 + kw["right"]

                    def main() -> int64:
                        return identity(5) + sum_all(1, 2, 3) + score(left=4, right=2)
                """).lstrip())

            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        for name in (
            "identity_int64",
            "sum_all__va_3_int64_int64_int64",
            "score__kw_left_int64_right_int64",
            "main",
        ):
            with self.subTest(function=name):
                fn_ir = ir_function(ir_o3, name)
                self.assertNotIn("__cy_legacy_exc_state", fn_ir)
                self.assertNotIn("call_exc_flag", fn_ir)

    def test_plain_helper_constructor_and_method_calls_stay_clean_abi(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def normalize(x: int64) -> int64:
                        return x + 1

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = normalize(value)

                        def get(self) -> int64:
                            return self.value

                    def make(value: int64) -> Box:
                        return Box(value)

                    def main() -> int64:
                        box = make(40)
                        return box.get()
                """).lstrip())

            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        for name in ("normalize", "Box____init__", "Box__get", "make", "main"):
            with self.subTest(function=name):
                fn_ir = ir_function(ir_o3, name)
                self.assertNotIn("__cy_legacy_exc_state", fn_ir)
                self.assertNotIn("call_exc_flag", fn_ir)

    def test_destructible_class_value_return_and_param_stay_clean_abi(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def __del__(self):
                            pass

                    def make_box(value: int64) -> Box:
                        return Box(value)

                    def read_box(box: Box) -> int64:
                        return box.value + 1

                    def main() -> int64:
                        return read_box(make_box(41))
                """).lstrip())

            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        for name in ("Box____init__", "Box____del__", "make_box", "read_box__class_box_Box", "main"):
            with self.subTest(function=name):
                fn_ir = ir_function(ir_o3, name)
                self.assertNotIn("__cy_legacy_exc_state", fn_ir)
                self.assertNotIn("call_exc_flag", fn_ir)

    def test_inherited_clean_callable_field_class_value_stays_clean_abi(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        f: callable[[int64], int64]

                    class Child(Base):
                        value: int64

                        def __init__(self, f: callable[[int64], int64], value: int64):
                            self.f = f
                            self.value = value

                    def inc(x: int64) -> int64:
                        return x + 1

                    def make_child(value: int64) -> Child:
                        return Child(inc, value)

                    def read_child(child: Child) -> int64:
                        return child.value

                    def main() -> int64:
                        return read_child(make_child(41))
                """).lstrip())

            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        for name in ("Child____init__", "inc", "make_child", "read_child__class_child_Child", "main"):
            with self.subTest(function=name):
                fn_ir = ir_function(ir_o3, name)
                self.assertNotIn("__cy_legacy_exc_state", fn_ir)
                self.assertNotIn("call_exc_flag", fn_ir)

    def test_interface_only_base_does_not_disable_clean_class_value_return(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Named:
                        @interface
                        def name(self) -> int64:
                            return 0

                    class User(Named):
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        @interface
                        def name(self) -> int64:
                            return self.value

                    def make_user(value: int64) -> User:
                        return User(value)

                    def main() -> int64:
                        user = make_user(7)
                        return user.name()
                """).lstrip())

            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        for name in ("Named__name", "User____init__", "User__name", "make_user", "main"):
            with self.subTest(function=name):
                fn_ir = ir_function(ir_o3, name)
                self.assertNotIn("__cy_legacy_exc_state", fn_ir)
                self.assertNotIn("call_exc_flag", fn_ir)

    def test_unrelated_generic_class_does_not_disable_clean_callable_target(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box[T]:
                        value: T

                        def __init__(self, value: T):
                            self.value = value

                    def fail(value: int64) -> int64:
                        raise ValueError("boom")

                    def apply(f: callable[[int64], int64]) -> int64:
                        try:
                            return f(1)
                        except ValueError:
                            return 7

                    def main() -> int64:
                        return apply(fail)
                """).lstrip())

            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        fail_ir = ir_function(ir_o3, "fail")
        apply_ir = ir_function(ir_o3, "apply")
        self.assertNotIn("__cy_legacy_exc_state", fail_ir)
        self.assertNotIn("call_exc_flag", fail_ir)
        self.assertNotIn("__cy_legacy_exc_state", apply_ir)
        self.assertNotIn("call_exc_flag", apply_ir)

    def test_unrelated_complex_sibling_method_does_not_disable_clean_class_value_return(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def legacy_boundary(self, values: list[int64]) -> int64:
                            return len(values)

                    def make_box(value: int64) -> Box:
                        return Box(value)

                    def main() -> int64:
                        box = make_box(7)
                        return box.value
                """).lstrip())

            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        make_ir = ir_function(ir_o3, "make_box")
        self.assertNotIn("__cy_legacy_exc_state", make_ir)
        self.assertNotIn("call_exc_flag", make_ir)
        boundary_ir = ir_function(ir_o3, "Box__legacy_boundary")
        self.assertNotIn("__cy_legacy_exc_state", boundary_ir)
        self.assertNotIn("call_exc_flag", boundary_ir)

    def test_unrelated_declarations_do_not_disable_clean_callable_field_storage(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Generic[T]:
                        value: T

                        def __init__(self, value: T):
                            self.value = value

                    def fail(value: int64) -> int64:
                        raise ValueError("boom")

                    class Box:
                        f: callable[[int64], int64]

                        def __init__(self, f: callable[[int64], int64]):
                            self.f = f

                        def legacy_boundary(self, values: list[int64]) -> int64:
                            return len(values)

                    def apply(box: ref[Box]) -> int64:
                        try:
                            return box.f(1)
                        except ValueError:
                            return 7

                    def main() -> int64:
                        box: ref[Box] = new Box(fail)
                        return apply(box)
                """).lstrip())

            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        fail_ir = ir_function(ir_o3, "fail")
        init_ir = ir_function(ir_o3, "Box____init__")
        apply_ir = ir_function(ir_o3, "apply")
        boundary_ir = ir_function(ir_o3, "Box__legacy_boundary")
        self.assertIn('__cy_callable_clean_thunk_fail_', ir_o3)
        self.assertNotIn('__cy_callable_thunk_fail_', ir_o3)
        self.assertNotIn("__cy_legacy_exc_state", fail_ir)
        self.assertNotIn("__cy_legacy_exc_state", init_ir)
        self.assertNotIn("__cy_legacy_exc_state", apply_ir)
        self.assertNotIn("call_exc_flag", apply_ir)
        self.assertNotIn("__cy_legacy_exc_state", boundary_ir)
        self.assertNotIn("call_exc_flag", boundary_ir)

    def test_primitive_integer_division_uses_inline_grounded_builtin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def div(x: int64, y: int64) -> float64:
                        return x / y

                    def main() -> int64:
                        value: float64 = div(7, 2)
                        if value > 3.4 and value < 3.6:
                            return 0
                        return 1
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal double @"_div_int64_int64"', ir_o0)
        div_o0 = ir_function(ir_o0, "div")
        self.assertIn('call double @"_div_int64_int64"', div_o0)

        div_o3 = ir_function(ir_o3, "div")
        self.assertIn("fdiv double", div_o3)
        self.assertNotIn("_div_int64_int64", div_o3)

    def test_float_arithmetic_uses_inline_grounded_builtin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def elapsed(start: float64, end: float64) -> float64:
                        return end - start

                    def main() -> int64:
                        value: float64 = elapsed(1.25, 3.5)
                        if value > 2.0 and value < 3.0:
                            return 0
                        return 1
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal double @"_sub_float64_float64"', ir_o0)
        elapsed_o0 = ir_function(ir_o0, "elapsed")
        self.assertIn('call double @"_sub_float64_float64"', elapsed_o0)

        elapsed_o3 = ir_function(ir_o3, "elapsed")
        self.assertIn("fsub double", elapsed_o3)
        self.assertNotIn("_sub_float64_float64", elapsed_o3)

    def test_integer_modulo_uses_inline_grounded_builtin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def rem(x: int64, y: int64) -> int64:
                        return x % y

                    def urem(x: uint64, y: uint64) -> uint64:
                        return x % y

                    def main() -> int64:
                        print(rem(17, 5))
                        return 0
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal i64 @"_mod_int64_int64"', ir_o0)
        self.assertIn('define internal i64 @"_mod_uint64_uint64"', ir_o0)
        rem_o0 = ir_function(ir_o0, "rem")
        urem_o0 = ir_function(ir_o0, "urem")
        self.assertIn('call i64 @"_mod_int64_int64"', rem_o0)
        self.assertIn('call i64 @"_mod_uint64_uint64"', urem_o0)

        rem_o3 = ir_function(ir_o3, "rem")
        urem_o3 = ir_function(ir_o3, "urem")
        self.assertIn("srem i64", rem_o3)
        self.assertIn("urem i64", urem_o3)
        self.assertNotIn("_mod_int64_int64", rem_o3)
        self.assertNotIn("_mod_uint64_uint64", urem_o3)

    def test_primitive_comparison_uses_inline_grounded_builtin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def less(x: int64, y: int64) -> bool:
                        return x < y

                    def unsigned_ge(x: uint64, y: uint64) -> bool:
                        return x >= y

                    def float_ne(x: float64, y: float64) -> bool:
                        return x != y

                    def main() -> int64:
                        if less(1, 2) and unsigned_ge(3, 2) and float_ne(1.0, 2.0):
                            return 0
                        return 1
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal i1 @"_lt_int64_int64"', ir_o0)
        self.assertIn('define internal i1 @"_ge_uint64_uint64"', ir_o0)
        self.assertIn('define internal i1 @"_ne_float64_float64"', ir_o0)

        less_o0 = ir_function(ir_o0, "less")
        unsigned_ge_o0 = ir_function(ir_o0, "unsigned_ge")
        float_ne_o0 = ir_function(ir_o0, "float_ne")
        self.assertIn('call i1 @"_lt_int64_int64"', less_o0)
        self.assertIn('call i1 @"_ge_uint64_uint64"', unsigned_ge_o0)
        self.assertIn('call i1 @"_ne_float64_float64"', float_ne_o0)

        less_o3 = ir_function(ir_o3, "less")
        unsigned_ge_o3 = ir_function(ir_o3, "unsigned_ge")
        float_ne_o3 = ir_function(ir_o3, "float_ne")
        self.assertIn("icmp slt i64", less_o3)
        self.assertIn("icmp uge i64", unsigned_ge_o3)
        self.assertIn("fcmp one double", float_ne_o3)
        self.assertNotIn("_lt_int64_int64", less_o3)
        self.assertNotIn("_ge_uint64_uint64", unsigned_ge_o3)
        self.assertNotIn("_ne_float64_float64", float_ne_o3)

    def test_primitive_bitwise_and_shift_use_inline_grounded_builtins(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def bit_and(x: int64, y: int64) -> int64:
                        return x & y

                    def bit_or(x: int64, y: int64) -> int64:
                        return x | y

                    def bit_xor(x: int64, y: int64) -> int64:
                        return x ^ y

                    def shift_left(x: int64, n: int64) -> int64:
                        return x << n

                    def shift_right(x: int64, n: int64) -> int64:
                        return x >> n

                    def unsigned_shift_right(x: uint64, n: uint64) -> uint64:
                        return x >> n

                    def main() -> int64:
                        if bit_or(bit_and(6, 3), bit_xor(6, 3)) == 7:
                            return 0
                        return 1
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertIn('define internal i64 @"_and_int64_int64"', ir_o0)
        self.assertIn('define internal i64 @"_or_int64_int64"', ir_o0)
        self.assertIn('define internal i64 @"_xor_int64_int64"', ir_o0)
        self.assertIn('define internal i64 @"_shl_int64_int64"', ir_o0)
        self.assertIn('define internal i64 @"_shr_int64_int64"', ir_o0)
        self.assertIn('define internal i64 @"_shr_uint64_uint64"', ir_o0)

        self.assertIn('call i64 @"_and_int64_int64"', ir_function(ir_o0, "bit_and"))
        self.assertIn('call i64 @"_or_int64_int64"', ir_function(ir_o0, "bit_or"))
        self.assertIn('call i64 @"_xor_int64_int64"', ir_function(ir_o0, "bit_xor"))
        self.assertIn('call i64 @"_shl_int64_int64"', ir_function(ir_o0, "shift_left"))
        self.assertIn('call i64 @"_shr_int64_int64"', ir_function(ir_o0, "shift_right"))
        self.assertIn('call i64 @"_shr_uint64_uint64"', ir_function(ir_o0, "unsigned_shift_right"))

        self.assertIn("and i64", ir_function(ir_o3, "bit_and"))
        self.assertIn("or i64", ir_function(ir_o3, "bit_or"))
        self.assertIn("xor i64", ir_function(ir_o3, "bit_xor"))
        self.assertIn("shl i64", ir_function(ir_o3, "shift_left"))
        self.assertIn("ashr i64", ir_function(ir_o3, "shift_right"))
        self.assertIn("lshr i64", ir_function(ir_o3, "unsigned_shift_right"))
        assert_no_inline_primitive_calls(ir_o3, 3)

    def test_primitive_conversions_emit_signedness_correct_llvm_ops(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def widen_signed(x: int8) -> int64:
                        y: int64 = x
                        return y

                    def widen_unsigned(x: uint8) -> uint64:
                        y: uint64 = x
                        return y

                    def narrow_integer(x: int64) -> int8:
                        y: int8 = x
                        return y

                    def signed_to_float(x: int32) -> float64:
                        y: float64 = x
                        return y

                    def unsigned_to_float(x: uint32) -> float64:
                        y: float64 = x
                        return y

                    def float_to_signed(x: float64) -> int32:
                        y: int32 = x
                        return y

                    def float_to_unsigned(x: float64) -> uint32:
                        y: uint32 = x
                        return y

                    def return_float_to_signed(x: float64) -> int32:
                        return x

                    def call_runtime_float_to_unsigned(f: callable[[uint32], int64], x: float64) -> int64:
                        return f(x)

                    def take_unsigned(x: uint32) -> int64:
                        return x

                    def call_direct_float_to_unsigned(x: float64) -> int64:
                        return take_unsigned(x)

                    class ConversionBox:
                        def __init__(self, value: uint32):
                            self.value = value

                    def construct_float_to_unsigned(x: float64) -> int64:
                        box = ConversionBox(x)
                        return box.value

                    class ConversionRunner:
                        def take(self, value: uint32) -> int64:
                            return value

                    def call_method_float_to_unsigned(x: float64) -> int64:
                        runner = ConversionRunner()
                        return runner.take(x)

                    def select_numeric(x: int32) -> int64:
                        return 10

                    @overload
                    def select_numeric(x: float64) -> int64:
                        return 20

                    def overload_exact_float_wins(x: float64) -> int64:
                        return select_numeric(x)

                    def widen_float(x: float32) -> float64:
                        y: float64 = x
                        return y

                    def narrow_float(x: float64) -> float32:
                        y: float32 = x
                        return y

                    def main() -> int64:
                        return widen_signed(-1)
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        widen_signed_o0 = ir_function(ir_o0, "widen_signed")
        widen_unsigned_o0 = ir_function(ir_o0, "widen_unsigned")
        narrow_integer_o0 = ir_function(ir_o0, "narrow_integer")
        signed_to_float_o0 = ir_function(ir_o0, "signed_to_float")
        unsigned_to_float_o0 = ir_function(ir_o0, "unsigned_to_float")
        float_to_signed_o0 = ir_function(ir_o0, "float_to_signed")
        float_to_unsigned_o0 = ir_function(ir_o0, "float_to_unsigned")
        return_float_to_signed_o0 = ir_function(ir_o0, "return_float_to_signed")
        call_runtime_float_to_unsigned_o0 = ir_function(ir_o0, "call_runtime_float_to_unsigned")
        call_direct_float_to_unsigned_o0 = ir_function(ir_o0, "call_direct_float_to_unsigned")
        construct_float_to_unsigned_o0 = ir_function(ir_o0, "construct_float_to_unsigned")
        call_method_float_to_unsigned_o0 = ir_function(ir_o0, "call_method_float_to_unsigned")
        overload_exact_float_wins_o0 = ir_function(ir_o0, "overload_exact_float_wins")
        widen_float_o0 = ir_function(ir_o0, "widen_float")
        narrow_float_o0 = ir_function(ir_o0, "narrow_float")

        self.assertIn("sext i8", widen_signed_o0)
        self.assertIn("zext i8", widen_unsigned_o0)
        self.assertIn("trunc i64", narrow_integer_o0)
        self.assertIn("sitofp i32", signed_to_float_o0)
        self.assertNotIn("uitofp i32", signed_to_float_o0)
        self.assertIn("uitofp i32", unsigned_to_float_o0)
        self.assertNotIn("sitofp i32", unsigned_to_float_o0)
        self.assertIn("llvm.fptosi.sat.i32.f64", float_to_signed_o0)
        self.assertNotIn("llvm.fptoui.sat.i32.f64", float_to_signed_o0)
        self.assertIn("llvm.fptoui.sat.i32.f64", float_to_unsigned_o0)
        self.assertNotIn("llvm.fptosi.sat.i32.f64", float_to_unsigned_o0)
        self.assertIn("llvm.fptosi.sat.i32.f64", return_float_to_signed_o0)
        self.assertIn("llvm.fptoui.sat.i32.f64", call_runtime_float_to_unsigned_o0)
        self.assertIn("llvm.fptoui.sat.i32.f64", call_direct_float_to_unsigned_o0)
        self.assertIn("llvm.fptoui.sat.i32.f64", construct_float_to_unsigned_o0)
        self.assertIn("llvm.fptoui.sat.i32.f64", call_method_float_to_unsigned_o0)
        self.assertIn('call i64 @"select_numeric', overload_exact_float_wins_o0)
        self.assertNotIn('call i64 @"select_numeric.1', overload_exact_float_wins_o0)
        self.assertIn("fpext float", widen_float_o0)
        self.assertIn("fptrunc double", narrow_float_o0)
        assert_no_inline_primitive_calls(ir_o3, 3)

    def test_float_to_integer_conversions_are_saturating(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def to_i32(x: float64) -> int64:
                        y: int32 = x
                        return y

                    def to_u32(x: float64) -> int64:
                        y: uint32 = x
                        return y

                    def main() -> int64:
                        zero = 0.0
                        nan = zero / zero
                        if to_i32(1.0e20) != 2147483647:
                            return 1
                        if to_i32(-1.0e20) != -2147483648:
                            return 2
                        if to_i32(nan) != 0:
                            return 3
                        if to_u32(1.0e20) != 4294967295:
                            return 4
                        if to_u32(-1.0) != 0:
                            return 5
                        if to_u32(nan) != 0:
                            return 6
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=1)

        self.assertIn("llvm.fptosi.sat.i32.f64", ir)
        self.assertIn("llvm.fptoui.sat.i32.f64", ir)
        linked = link_support_into_module(ir, opt_level=1)
        self.assertEqual(jit_execute(linked, "main"), 0)

    def test_conversion_unsigned_tracking_is_function_local(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def widen_unsigned(x: uint8) -> uint64:
                        y: uint64 = x
                        return y

                    def widen_signed(x: int8) -> int64:
                        y: int64 = x
                        return y

                    def main() -> int64:
                        return widen_signed(-1)
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        unsigned_ir = ir_function(ir_o0, "widen_unsigned")
        signed_ir = ir_function(ir_o0, "widen_signed")
        self.assertIn("zext i8", unsigned_ir)
        self.assertNotIn("sext i8", unsigned_ir)
        self.assertIn("sext i8", signed_ir)
        self.assertNotIn("zext i8", signed_ir)
        assert_no_inline_primitive_calls(ir_o3, 3)

    def test_non_numeric_primitive_conversions_remain_type_errors(self):
        cases = {
            "str_to_int": """
                def main() -> int64:
                    x: str = "1"
                    y: int32 = x
                    return 0
            """,
            "float_to_bool": """
                def main() -> int64:
                    x: float64 = 1.0
                    y: bool = x
                    return 0
            """,
        }

        for name, source in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmpdir:
                path = os.path.join(tmpdir, "case.cy")
                with open(path, "w") as f:
                    f.write(textwrap.dedent(source).lstrip())

                with self.assertRaisesRegex(CompileError, "Cannot assign"):
                    compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)

    def test_no_handler_builtin_raise_uses_cold_noreturn_helper(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def checked(n: int64) -> int64:
                        if n < 0:
                            raise ValueError("negative")
                        return n + 1

                    def main() -> int64:
                        return checked(41)
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        checked_o0 = ir_function(ir_o0, "checked")
        self.assertIn('call void @"__cy_throw_ValueError_0"', checked_o0)
        self.assertNotIn('call void @"cy_throw"', checked_o0)
        self.assertNotIn("%throw_exc_obj", checked_o0)

        helper_o0 = ir_function(ir_o0, "__cy_throw_ValueError_0")
        self.assertIn("cold", helper_o0)
        self.assertIn("noreturn", helper_o0)
        self.assertIn('call void @"cy_throw"', helper_o0)
        self.assertIn("throw_exc_obj", helper_o0)

        checked_o3 = ir_function(ir_o3, "checked")
        self.assertIn("tail call void @__cy_throw_ValueError_0", checked_o3)
        self.assertNotIn("%throw_exc_obj", checked_o3)
        self.assertNotIn('call void @"cy_throw"', checked_o3)

    def test_dynamic_builtin_raise_message_stays_on_direct_throw_path(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def message() -> str:
                        return "dynamic"

                    def fail():
                        raise ValueError(message())

                    def main() -> int64:
                        return 0
                """).lstrip())

            ir_o0 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)

        fail_o0 = ir_function(ir_o0, "fail")
        self.assertIn('call {i8*, i64} @"message"', fail_o0)
        self.assertIn('call void @"cy_throw"', fail_o0)
        self.assertNotIn("__cy_throw_ValueError_", fail_o0)

    def test_cli_accepts_optimization_for_run_ir_and_build(self):
        source = textwrap.dedent("""
            def main() -> int64:
                print(42)
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)

            run_result = subprocess.run(
                [CY, "run", "-O3", path],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )
            ir_result = subprocess.run(
                [CY, "ir", "-O3", path],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )
            build_result = subprocess.run(
                [CY, "build", "-O3", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )
            exe_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertIn("42", run_result.stdout)
        self.assertIn("define", ir_result.stdout)
        self.assertIn("Built:", build_result.stdout)
        self.assertIn("42", exe_result.stdout)

    def test_cli_runs_protocol_constraint_and_vref_example_at_optimization_levels(self):
        source = textwrap.dedent("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> str: ...

            class Dog(Speaker):
                def __init__(self, name: str):
                    self.name = name

                def speak(self) -> str:
                    return "woof " + self.name

            def say(speaker: Speaker) -> int64:
                text = speaker.speak()
                print(text)
                return len(text)

            def say_dyn(speaker: vref[Speaker]) -> int64:
                text = speaker.speak()
                print(text)
                return len(text)

            def main() -> int64:
                dog = Dog("cy")
                print(say(dog) + say_dyn(vref[Speaker](dog)))
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(source)

            for opt in ("-O0", "-O3"):
                with self.subTest(opt=opt):
                    result = subprocess.run(
                        [CY, "run", opt, path],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=True,
                    )
                    self.assertEqual(result.stdout, "woof cy\nwoof cy\n14\n")
                    self.assertIn("exit code: 0", result.stderr)

    def test_cli_interface_abi_ir_input_is_validated(self):
        source = textwrap.dedent("""
            def main() -> int64:
                return 0
        """).lstrip()
        bad_abi_ir = textwrap.dedent("""
            @"__cy_module_bad_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 77, i64 1, i8* bitcast ([1 x {i64, i64, i64, i8**, i8**}*]* @"__cy_module_bad_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
            @"__cy_module_bad_vref_witness_descriptors" = constant [1 x {i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i8**, i8**}* @"__cy_vtable_A_as_I_descriptor"]
            @"__cy_vtable_A_as_I_descriptor" = internal constant {i64, i64, i64, i8**, i8**} {i64 99, i64 1, i64 1, i8** null, i8** null}
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            abi_path = os.path.join(tmpdir, "bad.ll")
            with open(path, "w") as f:
                f.write(source)
            with open(abi_path, "w") as f:
                f.write(bad_abi_ir)

            result = subprocess.run(
                [CY, "ir", "-O3", "--interface-abi-ir", abi_path, path],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsupported vref witness descriptor version", result.stderr)

    def test_cli_dependency_ir_materializes_static_type_object_entry(self):
        source = textwrap.dedent("""
            class Versioned:
                @staticmethod
                @interface
                def version(x: int64) -> int64: ...

            class A:
                @staticmethod
                def version(x: int64) -> int64:
                    return x + 1

            def call(t: type[Versioned]) -> int64:
                return t.version(5)

            def main() -> int64:
                t: type[Versioned] = A
                return call(t)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(source)
            base_ir = compile_file(path, search_paths=[tmpdir, ROOT])
            collection = collect_interface_abi_manifests([base_ir])
            header = collection.static_table_headers[0]
            dep_ir = textwrap.dedent(f"""
                define i64 @"B__version"(i64 %".1") {{
                entry:
                  %"result" = add i64 %".1", 7
                  ret i64 %"result"
                }}

                @"__cy_module_dep_interface_abi_manifest" = constant {{ i64, i64, i64, ptr, i64, ptr, i64, ptr }} {{ i64 1, i64 2, i64 0, ptr null, i64 1, ptr @"__cy_module_dep_type_object_static_witness_tables", i64 0, ptr null }}
                @"__cy_module_dep_type_object_static_witness_tables" = constant [1 x ptr] [ptr @"__cy_type_object_static_witness_Dep_version_0"]
                @"__cy_type_object_static_witness_Dep_version_0" = internal constant {{ i64, i64, i64, i64, ptr }} {{ i64 1, i64 {header.target_key_hash}, i64 {header.member_key_hash}, i64 1, ptr @"__cy_type_object_static_witness_Dep_version_0_entries" }}
                @"__cy_type_object_static_witness_Dep_version_0_entries" = internal constant [1 x {{ i64, ptr }}] [{{ i64, ptr }} {{ i64 202, ptr @"B__version" }}]
            """).lstrip()
            dep_path = os.path.join(tmpdir, "dep.ll")
            with open(dep_path, "w") as f:
                f.write(dep_ir)

            result = subprocess.run(
                [CY, "ir", "-O0", "--dependency-ir", dep_path, path],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ptr @B__version", result.stdout)
        self.assertRegex(result.stdout, r'@"?__cy_type_object_static_witness_Versioned_version_0_entries"? = internal constant \[2 x')
        self.assertIn("{ i64, ptr } { i64 202, ptr @B__version }", result.stdout)

    def test_cli_dependency_object_sidecar_materializes_static_type_object_entry(self):
        source = textwrap.dedent("""
            class Versioned:
                @staticmethod
                @interface
                def version(x: int64) -> int64: ...

            class A:
                @staticmethod
                def version(x: int64) -> int64:
                    return x + 1

            def call(t: type[Versioned]) -> int64:
                return t.version(5)

            def main() -> int64:
                t: type[Versioned] = A
                return call(t)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(source)
            base_ir = compile_file(path, search_paths=[tmpdir, ROOT])
            collection = collect_interface_abi_manifests([base_ir])
            header = collection.static_table_headers[0]
            obj_path = os.path.join(tmpdir, "dep.o")
            with open(obj_path, "wb") as f:
                f.write(b"")
            sidecar_path = obj_path + ".interface.ll"
            sidecar_ir = textwrap.dedent(f"""
                declare i64 @"B__version"(i64)

                @"__cy_module_dep_interface_abi_manifest" = constant {{ i64, i64, i64, ptr, i64, ptr, i64, ptr }} {{ i64 1, i64 2, i64 0, ptr null, i64 1, ptr @"__cy_module_dep_type_object_static_witness_tables", i64 0, ptr null }}
                @"__cy_module_dep_type_object_static_witness_tables" = constant [1 x ptr] [ptr @"__cy_type_object_static_witness_Dep_version_0"]
                @"__cy_type_object_static_witness_Dep_version_0" = internal constant {{ i64, i64, i64, i64, ptr }} {{ i64 1, i64 {header.target_key_hash}, i64 {header.member_key_hash}, i64 1, ptr @"__cy_type_object_static_witness_Dep_version_0_entries" }}
                @"__cy_type_object_static_witness_Dep_version_0_entries" = internal constant [1 x {{ i64, ptr }}] [{{ i64, ptr }} {{ i64 202, ptr @"B__version" }}]
            """).lstrip()
            with open(sidecar_path, "w") as f:
                f.write(sidecar_ir)

            result = subprocess.run(
                [CY, "ir", "-O0", "--dependency-object", obj_path, path],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ptr @B__version", result.stdout)
        self.assertRegex(result.stdout, r'@"?__cy_type_object_static_witness_Versioned_version_0_entries"? = internal constant \[2 x')
        self.assertIn("{ i64, ptr } { i64 202, ptr @B__version }", result.stdout)

    def test_cli_dependency_object_sidecar_materializes_owned_vref_witness_inputs(self):
        source = textwrap.dedent("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class A:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            def call(t: type[Speaker]) -> int64:
                speaker = vref[Speaker](t())
                return speaker.speak()

            def main() -> int64:
                t: type[Speaker] = A
                return call(t)
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 7

            def choose() -> type[Speaker]:
                t: type[Speaker] = Dog
                return t

            def dep_call(t: type[Speaker]) -> int64:
                speaker = vref[Speaker](t())
                return speaker.speak()
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            obj_path = os.path.join(tmpdir, "dep.o")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)
            with open(obj_path, "wb") as f:
                f.write(b"")
            sidecar_ir = compile_file(
                dep_path,
                search_paths=[tmpdir, ROOT],
                include_entry_declarations=False,
            )
            with open(obj_path + ".interface.ll", "w") as f:
                f.write(sidecar_ir)

            result = subprocess.run(
                [CY, "ir", "-O0", "--dependency-object", obj_path, path],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        _assert_linked_result_layout_drop_is_declared(self, result.stdout, sidecar_ir)
        self.assertIn("__cy_vref_witness_vtable_dep_", result.stdout)
        self.assertIn("__cy_vref_witness_lookup_entries_data", result.stdout)
        self.assertIn("__cy_type_object_constructor_witness_Speaker_0_entries", result.stdout)

    def test_cli_dependency_object_requires_interface_abi_sidecar(self):
        source = textwrap.dedent("""
            def main() -> int64:
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            obj_path = os.path.join(tmpdir, "dep.o")
            with open(path, "w") as f:
                f.write(source)
            with open(obj_path, "wb") as f:
                f.write(b"")

            result = subprocess.run(
                [CY, "ir", "-O0", "--dependency-object", obj_path, path],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires an interface ABI sidecar", result.stderr)

    def test_cli_run_rejects_native_dependency_artifact_inputs(self):
        source = textwrap.dedent("""
            def main() -> int64:
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            def helper() -> int64:
                return 1
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            obj_path = os.path.join(tmpdir, "dep.o")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)
            with open(obj_path, "wb") as f:
                f.write(b"")

            for args in (
                ["--dependency-object", obj_path],
                ["--dependency-source", dep_path],
            ):
                with self.subTest(args=args):
                    result = subprocess.run(
                        [CY, "run", "-O0", *args, path],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(
                        "--dependency-object and --dependency-source are only supported by `build` and `ir`",
                        result.stderr,
                    )

    def test_dependency_object_sidecar_discovery_accepts_supported_names(self):
        from cyc._main_dependencies import _discover_dependency_object_abi_sidecars

        with tempfile.TemporaryDirectory() as tmpdir:
            cases = (
                ("dep0.o", lambda obj: obj + ".interface.ll"),
                ("dep1.o", lambda obj: obj + ".cyabi.ll"),
                ("dep2.o", lambda obj: os.path.splitext(obj)[0] + ".interface.ll"),
                ("dep3.o", lambda obj: os.path.splitext(obj)[0] + ".cyabi.ll"),
            )
            for obj_name, sidecar_for in cases:
                with self.subTest(obj_name=obj_name):
                    obj_path = os.path.join(tmpdir, obj_name)
                    sidecar_path = sidecar_for(obj_path)
                    with open(obj_path, "wb") as f:
                        f.write(b"")
                    with open(sidecar_path, "w") as f:
                        f.write("; interface ABI sidecar\n")

                    discovered = _discover_dependency_object_abi_sidecars((obj_path,))

                    self.assertEqual(discovered, (os.path.abspath(sidecar_path),))

    def test_cli_build_links_dependency_object_discovered_from_sidecar(self):
        source = textwrap.dedent("""
            class Versioned:
                @staticmethod
                @interface
                def version(x: int64) -> int64: ...

            class A:
                @staticmethod
                def version(x: int64) -> int64:
                    return x + 1

            def call(t: type[Versioned]) -> int64:
                return t.version(5)

            def main() -> int64:
                t: type[Versioned] = A
                print(call(t))
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            base_ir = compile_file(path, search_paths=[tmpdir, ROOT])
            collection = collect_interface_abi_manifests([base_ir])
            header = collection.static_table_headers[0]
            obj_path = os.path.join(tmpdir, "dep.o")
            emit_object(textwrap.dedent("""
                define i64 @"B__version"(i64 %".1") {
                entry:
                  %"result" = add i64 %".1", 7
                  ret i64 %"result"
                }
            """).lstrip(), obj_path)
            sidecar_path = obj_path + ".interface.ll"
            sidecar_ir = textwrap.dedent(f"""
                declare i64 @"B__version"(i64)

                @"__cy_module_dep_interface_abi_manifest" = constant {{ i64, i64, i64, ptr, i64, ptr, i64, ptr }} {{ i64 1, i64 2, i64 0, ptr null, i64 1, ptr @"__cy_module_dep_type_object_static_witness_tables", i64 0, ptr null }}
                @"__cy_module_dep_type_object_static_witness_tables" = constant [1 x ptr] [ptr @"__cy_type_object_static_witness_Dep_version_0"]
                @"__cy_type_object_static_witness_Dep_version_0" = internal constant {{ i64, i64, i64, i64, ptr }} {{ i64 1, i64 {header.target_key_hash}, i64 {header.member_key_hash}, i64 1, ptr @"__cy_type_object_static_witness_Dep_version_0_entries" }}
                @"__cy_type_object_static_witness_Dep_version_0_entries" = internal constant [1 x {{ i64, ptr }}] [{{ i64, ptr }} {{ i64 202, ptr @"B__version" }}]
            """).lstrip()
            with open(sidecar_path, "w") as f:
                f.write(sidecar_ir)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-object", obj_path, path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertIn("6", run_result.stdout)

    def test_cli_dependency_source_materializes_static_type_object_entry(self):
        source = textwrap.dedent("""
            class Versioned:
                @staticmethod
                @interface
                def version(x: int64) -> int64: ...

            class A:
                @staticmethod
                def version(x: int64) -> int64:
                    return x + 1

            def call(t: type[Versioned]) -> int64:
                return t.version(5)

            def main() -> int64:
                t: type[Versioned] = A
                return call(t)
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Versioned:
                @staticmethod
                @interface
                def version(x: int64) -> int64: ...

            class B:
                @staticmethod
                def version(x: int64) -> int64:
                    return x + 7

            def init_bonus() -> int64:
                print(99)
                return 99

            bonus: int64 = init_bonus()

            def dep_call(t: type[Versioned]) -> int64:
                return t.version(5)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)
            dep_ir = compile_file(
                dep_path,
                search_paths=[tmpdir, ROOT],
                include_entry_declarations=False,
            )
            dep_collection = collect_interface_abi_manifests([dep_ir])
            dep_entry = dep_collection.static_entries[0]

            result = subprocess.run(
                [CY, "ir", "-O0", "--dependency-source", dep_path, path],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("B__version", result.stdout)
        self.assertRegex(result.stdout, r'@"?__cy_type_object_static_witness_Versioned_version_0_entries"? = internal constant \[2 x')
        self.assertIn(f"{{ i64, ptr }} {{ i64 {dep_entry.actual_type_id}, ptr @{dep_entry.function_symbol} }}", result.stdout)

    def test_cli_build_links_dependency_source_object(self):
        source = textwrap.dedent("""
            class Versioned:
                @staticmethod
                @interface
                def version(x: int64) -> int64: ...

            class A:
                @staticmethod
                def version(x: int64) -> int64:
                    return x + 1

            def call(t: type[Versioned]) -> int64:
                return t.version(5)

            def main() -> int64:
                t: type[Versioned] = A
                print(call(t))
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Versioned:
                @staticmethod
                @interface
                def version(x: int64) -> int64: ...

            class B:
                @staticmethod
                def version(x: int64) -> int64:
                    return x + 7

            def init_bonus() -> int64:
                print(99)
                return 99

            bonus: int64 = init_bonus()

            def dep_call(t: type[Versioned]) -> int64:
                return t.version(5)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source", dep_path, path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertIn("99", run_result.stdout)
        self.assertIn("6", run_result.stdout)

    def test_dependency_source_imports_discovers_direct_import_sidecar(self):
        source = textwrap.dedent("""
            from dep import dep_call

            def main() -> int64:
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Versioned:
                @staticmethod
                @interface
                def version(x: int64) -> int64: ...

            class B:
                @staticmethod
                def version(x: int64) -> int64:
                    return x + 7

            def dep_call(t: type[Versioned]) -> int64:
                return t.version(5)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            from cyc.main import (
                LinkInputPaths,
                _dependency_source_import_abi_irs,
                _discover_direct_import_source_paths,
            )
            discovered = _discover_direct_import_source_paths(path)
            abi_irs = _dependency_source_import_abi_irs(
                path,
                LinkInputPaths(discover_dependency_source_imports=True),
                opt_level=0,
            )

        self.assertEqual(discovered, (os.path.abspath(dep_path),))
        self.assertEqual(len(abi_irs), 1)
        collection = collect_interface_abi_manifests(abi_irs)
        self.assertEqual(collection.static_count, 1)
        self.assertTrue(collection.static_entries)

    def test_dependency_source_imports_discovers_transitive_import_sidecars(self):
        source = textwrap.dedent("""
            import mid

            def main() -> int64:
                return 0
        """).lstrip()
        mid_source = textwrap.dedent("""
            from leaf import Versioned
            from leaf import dep_call

            def mid_call(t: type[Versioned]) -> int64:
                return dep_call(t)
        """).lstrip()
        leaf_source = textwrap.dedent("""
            class Versioned:
                @staticmethod
                @interface
                def version(x: int64) -> int64: ...

            class B:
                @staticmethod
                def version(x: int64) -> int64:
                    return x + 7

            def dep_call(t: type[Versioned]) -> int64:
                return t.version(5)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            mid_path = os.path.join(tmpdir, "mid.cy")
            leaf_path = os.path.join(tmpdir, "leaf.cy")
            with open(path, "w") as f:
                f.write(source)
            with open(mid_path, "w") as f:
                f.write(mid_source)
            with open(leaf_path, "w") as f:
                f.write(leaf_source)

            from cyc.main import (
                LinkInputPaths,
                _dependency_source_import_abi_irs,
                _discover_import_source_paths,
            )
            discovered = _discover_import_source_paths(path)
            abi_irs = _dependency_source_import_abi_irs(
                path,
                LinkInputPaths(discover_dependency_source_imports=True),
                opt_level=0,
            )

        self.assertEqual(discovered, (os.path.abspath(mid_path), os.path.abspath(leaf_path)))
        self.assertEqual(len(abi_irs), 2)
        collection = collect_interface_abi_manifests(abi_irs)
        self.assertEqual(collection.static_count, 2)
        self.assertTrue(collection.static_entries)
        self.assertEqual(len(collection.merged_static_tables), 1)
        self.assertEqual(len(collection.merged_static_tables[0].entries), 1)

    def test_namespace_import_static_type_object_witness_lowers_imported_class_method(self):
        source = textwrap.dedent("""
            import dep

            class Versioned:
                @staticmethod
                @interface
                def version(x: int64) -> int64: ...

            class A:
                @staticmethod
                def version(x: int64) -> int64:
                    return x + 1

            def call(t: type[Versioned]) -> int64:
                return t.version(5)

            def main() -> int64:
                t: type[Versioned] = A
                return call(t)
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class B:
                @staticmethod
                def version(x: int64) -> int64:
                    return x + 7
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            result = subprocess.run(
                [CY, "ir", "-O0", path],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r'@"?B__version')
        self.assertRegex(result.stdout, r'@"?__cy_type_object_static_witness_Versioned_version_0_entries"? = internal constant \[2 x')

    def test_cli_build_dependency_source_imports_does_not_duplicate_import_lifecycle(self):
        source = textwrap.dedent("""
            from dep import get

            def main() -> int64:
                print(get())
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            def init_bonus() -> int64:
                print(77)
                return 99

            bonus: int64 = init_bonus()

            def get() -> int64:
                return bonus
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(run_result.stdout.count("77"), 1)
        self.assertEqual(run_result.stdout.count("99"), 1)

    def test_externalized_import_dependency_is_declared_not_defined(self):
        source = textwrap.dedent("""
            from dep import get

            def main() -> int64:
                return get()
        """).lstrip()
        dependency_source = textwrap.dedent("""
            def get() -> int64:
                return 3
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        self.assertIn('declare i64 @"dep__get"()', ir)
        self.assertNotIn('define i64 @"dep__get"()', ir)

    def test_externalized_import_throwing_dependency_unwinds_to_main_handler(self):
        source = textwrap.dedent("""
            from dep import fail

            def main() -> int64:
                try:
                    fail()
                except RuntimeError:
                    return 42
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            def fail() -> int64:
                raise RuntimeError("dep")
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        self.assertEqual(run_result.returncode, 42, run_result.stderr)
        self.assertIn('declare i64 @"dep__fail"()', main_ir)
        self.assertNotIn('define i64 @"dep__fail"()', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_user_exception_payload_unwinds_to_main_handler(self):
        source = textwrap.dedent("""
            from dep import DepError, fail

            def main() -> int64:
                try:
                    fail()
                except DepError as e:
                    return e.code
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class DepError(Exception):
                code: int64

                def __init__(self, code: int64):
                    self.code = code

            def fail() -> int64:
                raise DepError(37)
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        self.assertEqual(run_result.returncode, 37, run_result.stderr)
        self.assertIn('declare i64 @"dep__fail"()', main_ir)
        self.assertIn('declare void @"dep__DepError____init__"', main_ir)
        self.assertNotIn('define i64 @"dep__fail"()', main_ir)
        self.assertNotIn('define void @"dep__DepError____init__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_dependency_source_import_module_global_init_runs_before_main(self):
        source = textwrap.dedent("""
            from dep import released

            def main() -> int64:
                return released
        """).lstrip()
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                def __init__(self):
                    global released
                    released = 17

                def __del__(self):
                    global released
                    released = released + 1

            global_box: Box = Box()
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )
            dep_ir = compile_file(
                dep_path,
                search_paths=[tmpdir, ROOT],
            )

        self.assertEqual(run_result.returncode, 17, run_result.stderr)
        dep_init_ir = ir_function(dep_ir, "__cy_module_init")
        dep_fini_ir = ir_function(dep_ir, "__cy_module_fini")
        self.assertIn('@"dep__released" = external global i64', main_ir)
        self.assertIn('define void @"__cy_module_init"() personality', dep_init_ir)
        self.assertIn('invoke void @"Box____init__"', dep_init_ir)
        self.assertIn("module_global_ctor_cleanup_landing", dep_init_ir)
        self.assertIn("resume {i8*, i32}", dep_init_ir)
        self.assertIn('define void @"__cy_module_fini"()', dep_fini_ir)
        self.assertIn('call void @"Box____del__"', dep_fini_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_exc_state", dep_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertNotIn("call_exc_flag", dep_ir)

    def test_dependency_source_import_module_global_fini_exception_uses_clean_abi(self):
        source = textwrap.dedent("""
            from dep import Box

            def main() -> int64:
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Box:
                def __init__(self):
                    pass

                def __del__(self):
                    raise RuntimeError("module fini ran")

            global_box: Box = Box()
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )
            dep_ir = compile_file(
                dep_path,
                search_paths=[tmpdir, ROOT],
            )

        self.assertEqual(run_result.returncode, 0, run_result.stderr)
        self.assertEqual(
            run_result.stderr,
            "Exception ignored in: Box.__del__\nRuntimeError: module fini ran\n",
        )
        dep_fini_ir = ir_function(dep_ir, "__cy_module_fini")
        self.assertIn('define void @"__cy_module_fini"()', dep_fini_ir)
        self.assertIn('call void @"Box____del__"', dep_fini_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_exc_state", dep_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertNotIn("call_exc_flag", dep_ir)

    def test_dependency_source_import_module_global_init_rolls_back_constructed_globals(self):
        source = textwrap.dedent("""
            from dep import released

            def main() -> int64:
                return released
        """).lstrip()
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

            class Fails:
                def __init__(self):
                    raise RuntimeError("boom")

            first: Box = Box(41)
            second: Fails = Fails()
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )
            dep_ir = compile_file(
                dep_path,
                search_paths=[tmpdir, ROOT],
            )

        self.assertNotEqual(run_result.returncode, 0)
        dep_init_ir = ir_function(dep_ir, "__cy_module_init")
        self.assertIn('define void @"__cy_module_init"() personality', dep_init_ir)
        self.assertIn('invoke void @"Box____init__"', dep_init_ir)
        self.assertIn('invoke void @"Fails____init__"', dep_init_ir)
        self.assertIn("module_global_ctor_cleanup_landing", dep_init_ir)
        self.assertIn('call void @"Box____del__"', dep_init_ir)
        self.assertIn("resume {i8*, i32}", dep_init_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_exc_state", dep_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertNotIn("call_exc_flag", dep_ir)

    def test_externalized_import_class_return_runs_dependency_destructor_cleanup(self):
        source = textwrap.dedent("""
            from dep import Box, make, released

            def scope() -> int64:
                item = make(41)
                return item.value

            def main() -> int64:
                scope()
                return released
        """).lstrip()
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

            def make(value: int64) -> Box:
                return Box(value)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        self.assertEqual(run_result.returncode, 41, run_result.stderr)
        scope_ir = ir_function(main_ir, "scope")
        self.assertRegex(scope_ir, r'(?:call|invoke) void @"dep__Box____del__"')
        self.assertIn('declare {i64} @"dep__make"', main_ir)
        self.assertIn('declare void @"dep__Box____del__"', main_ir)
        self.assertIn('@"dep__released" = external global i64', main_ir)
        self.assertNotIn('define {i64} @"dep__make"', main_ir)
        self.assertNotIn('define void @"dep__Box____del__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_list_class_return_runs_dependency_element_destructor_cleanup(self):
        source = textwrap.dedent("""
            from dep import Box, make_list, released

            def scope() -> int64:
                values = make_list(41)
                return 0

            def main() -> int64:
                scope()
                return released
        """).lstrip()
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

            def make_list(value: int64) -> list[Box]:
                return [Box(value)]
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        self.assertEqual(run_result.returncode, 41, run_result.stderr)
        scope_ir = ir_function(main_ir, "scope")
        self.assertRegex(scope_ir, r'(?:call|invoke) void @"list__[^"]+____del__"')
        self.assertRegex(main_ir, r'(?:call|invoke) void @"dep__Box____del__"')
        self.assertRegex(main_ir, r'declare \{[^\n]+\} @"dep__make_list"')
        self.assertIn('declare void @"dep__Box____del__"', main_ir)
        self.assertNotRegex(main_ir, r'define \{[^\n]+\} @"dep__make_list"')
        self.assertNotIn('define void @"dep__Box____del__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_dict_class_return_runs_dependency_value_destructor_cleanup(self):
        source = textwrap.dedent("""
            from dep import Box, make_dict, released

            def scope() -> int64:
                values = make_dict(41)
                return 0

            def main() -> int64:
                scope()
                return released
        """).lstrip()
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

            def make_dict(value: int64) -> dict[int64, Box]:
                return {1: Box(value)}
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        self.assertEqual(run_result.returncode, 82, run_result.stderr)
        scope_ir = ir_function(main_ir, "scope")
        self.assertRegex(scope_ir, r'(?:call|invoke) void @"dict__[^"]+____del__"')
        self.assertRegex(main_ir, r'(?:call|invoke) void @"dep__Box____del__"')
        self.assertRegex(main_ir, r'declare \{[^}]+\} @"dep__make_dict"')
        self.assertIn('declare void @"dep__Box____del__"', main_ir)
        self.assertNotRegex(main_ir, r'define \{[^}]+\} @"dep__make_dict"')
        self.assertNotIn('define void @"dep__Box____del__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_set_class_return_runs_dependency_element_destructor_cleanup(self):
        source = textwrap.dedent("""
            from dep import Box, make_set, released

            def scope() -> int64:
                values = make_set(41)
                return 0

            def main() -> int64:
                scope()
                return released
        """).lstrip()
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

                def __hash__(self) -> int64:
                    return self.value

                def __eq__(self, other: cref[Box]) -> bool:
                    return self.value == other.value

            def make_set(value: int64) -> set[Box]:
                return {Box(value)}
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        self.assertEqual(run_result.returncode, 82, run_result.stderr)
        scope_ir = ir_function(main_ir, "scope")
        self.assertRegex(scope_ir, r'(?:call|invoke) void @"set__[^"]+____del__"')
        self.assertRegex(main_ir, r'declare \{[^}]+\} @"dep__make_set"')
        self.assertIn('declare void @"dep__Box____del__"', main_ir)
        self.assertNotRegex(main_ir, r'define \{[^}]+\} @"dep__make_set"')
        self.assertNotIn('define void @"dep__Box____del__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_nested_list_dict_class_return_runs_dependency_value_destructor_cleanup(self):
        source = textwrap.dedent("""
            from dep import Box, make_nested, released

            def scope() -> int64:
                values = make_nested(41)
                return 0

            def main() -> int64:
                scope()
                return released
        """).lstrip()
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

            def make_nested(value: int64) -> list[dict[int64, Box]]:
                return [{1: Box(value)}]
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        # Phase 4B rvalue move eliminates the redundant dict-literal argument copy/dtor
        # (3 * 41 = 123 instead of 4 * 41 = 164; inits + copies == released with 0 leaks).
        self.assertEqual(run_result.returncode, 123, run_result.stderr)
        scope_ir = ir_function(main_ir, "scope")
        self.assertRegex(scope_ir, r'(?:call|invoke) void @"list__[^"]+____del__"')
        self.assertRegex(main_ir, r'(?:call|invoke) void @"dict__[^"]+____del__"')
        self.assertRegex(main_ir, r'(?:call|invoke) void @"dep__Box____del__"')
        self.assertRegex(main_ir, r'declare \{[^}]+\} @"dep__make_nested"')
        self.assertIn('declare void @"dep__Box____del__"', main_ir)
        self.assertNotRegex(main_ir, r'define \{[^}]+\} @"dep__make_nested"')
        self.assertNotIn('define void @"dep__Box____del__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_list_tuple_class_return_runs_dependency_value_destructor_cleanup(self):
        source = textwrap.dedent("""
            from dep import Box, make_list, released

            def scope() -> int64:
                values = make_list(41)
                return 0

            def main() -> int64:
                scope()
                return released
        """).lstrip()
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

            def make_list(value: int64) -> list[tuple[Box]]:
                return [(Box(value),)]
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        self.assertEqual(run_result.returncode, 123, run_result.stderr)
        scope_ir = ir_function(main_ir, "scope")
        self.assertRegex(scope_ir, r'(?:call|invoke) void @"list__[^"]+____del__"')
        self.assertRegex(main_ir, r'(?:call|invoke) void @"dep__Box____del__"')
        self.assertRegex(main_ir, r'declare \{[^\n]+\} @"dep__make_list"')
        self.assertIn('declare void @"dep__Box____del__"', main_ir)
        self.assertNotRegex(main_ir, r'define \{[^\n]+\} @"dep__make_list"')
        self.assertNotIn('define void @"dep__Box____del__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_list_tuple_class_parameter_runs_dependency_value_destructor_cleanup(self):
        modes = [
            ("normal", "return 0", "consume(make_list(41))\nreturn released", False, 123),
            (
                "unwind",
                "fail()\nreturn 0",
                "try:\n    consume(make_list(41))\nexcept RuntimeError:\n    return released\nreturn 0",
                True,
                164,
            ),
        ]
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

            def make_list(value: int64) -> list[tuple[Box]]:
                return [(Box(value),)]
        """).lstrip()

        for mode_name, consume_body, main_body, expect_cleanup_landing, expected_exit in modes:
            with self.subTest(mode=mode_name):
                source = (
                    "from dep import Box, make_list, released\n\n"
                    "def fail() -> int64:\n"
                    "    raise RuntimeError(\"boom\")\n"
                    "    return 0\n\n"
                    "def consume(values: list[tuple[Box]]) -> int64:\n"
                    f"{textwrap.indent(consume_body, '    ')}\n\n"
                    "def main() -> int64:\n"
                    f"{textwrap.indent(main_body, '    ')}\n"
                )

                with tempfile.TemporaryDirectory() as tmpdir:
                    path = os.path.join(tmpdir, "case.cy")
                    dep_path = os.path.join(tmpdir, "dep.cy")
                    output = os.path.join(tmpdir, "case")
                    with open(path, "w") as f:
                        f.write(source)
                    with open(dep_path, "w") as f:
                        f.write(dependency_source)

                    build_result = subprocess.run(
                        [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(build_result.returncode, 0, build_result.stderr)
                    run_result = subprocess.run(
                        [output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    main_ir = compile_file(
                        path,
                        search_paths=[tmpdir, ROOT],
                        externalize_imported_dependencies=True,
                    )

                self.assertEqual(run_result.returncode, expected_exit, run_result.stderr)
                consume_ir = ir_function(main_ir, "consume")
                main_function_ir = ir_function(main_ir, "main")
                self.assertRegex(main_ir, r'declare \{[^\n]+\} @"dep__make_list"')
                self.assertIn('declare void @"dep__Box____del__"', main_ir)
                self.assertNotRegex(main_ir, r'define \{[^\n]+\} @"dep__make_list"')
                self.assertNotIn('define void @"dep__Box____del__"', main_ir)
                self.assertRegex(consume_ir, r'(?:call|invoke) void @"list__[^"]+____del__"')
                self.assertRegex(main_ir, r'(?:call|invoke) void @"dep__Box____del__"')
                if expect_cleanup_landing:
                    self.assertIn('invoke i64 @"fail"', consume_ir)
                    self.assertIn("function_cleanup_landing", consume_ir)
                self.assertNotIn("__cy_legacy_exc_state", main_ir)
                self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_array_list_class_return_runs_dependency_value_destructor_cleanup(self):
        modes = [
            (
                "normal",
                """
                    def scope() -> int64:
                        values = make_array(41)
                        return 0

                    def main() -> int64:
                        scope()
                        return released
                """,
                False,
            ),
            (
                "unwind",
                """
                    def fail() -> int64:
                        raise RuntimeError("boom")
                        return 0

                    def scope() -> int64:
                        values = make_array(41)
                        fail()
                        return 0

                    def main() -> int64:
                        try:
                            scope()
                        except RuntimeError:
                            return released
                        return 0
                """,
                True,
            ),
        ]
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

            def make_array(value: int64) -> array[list[Box], 1]:
                return array[list[Box], 1]([[Box(value)]])
        """).lstrip()

        for mode_name, mode_source, expects_unwind_cleanup in modes:
            with self.subTest(mode=mode_name):
                source = "from dep import Box, make_array, released\n\n" + textwrap.dedent(mode_source).lstrip()
                with tempfile.TemporaryDirectory() as tmpdir:
                    path = os.path.join(tmpdir, "case.cy")
                    dep_path = os.path.join(tmpdir, "dep.cy")
                    output = os.path.join(tmpdir, "case")
                    with open(path, "w") as f:
                        f.write(source)
                    with open(dep_path, "w") as f:
                        f.write(dependency_source)

                    build_result = subprocess.run(
                        [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(build_result.returncode, 0, build_result.stderr)
                    run_result = subprocess.run(
                        [output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    main_ir = compile_file(
                        path,
                        search_paths=[tmpdir, ROOT],
                        externalize_imported_dependencies=True,
                    )

                self.assertEqual(run_result.returncode, 82, run_result.stderr)
                scope_ir = ir_function(main_ir, "scope")
                self.assertRegex(main_ir, r'declare \[1 x \{[^}]+\}\] @"dep__make_array"')
                self.assertIn('declare void @"dep__Box____del__"', main_ir)
                self.assertNotRegex(main_ir, r'define \[1 x \{[^}]+\}\] @"dep__make_array"')
                self.assertNotIn('define void @"dep__Box____del__"', main_ir)
                self.assertRegex(scope_ir, r'(?:call|invoke) void @"list__[^"]+____del__"')
                self.assertRegex(main_ir, r'(?:call|invoke) void @"dep__Box____del__"')
                if expects_unwind_cleanup:
                    self.assertIn('invoke i64 @"fail"', scope_ir)
                    self.assertIn("function_cleanup_landing", scope_ir)
                self.assertNotIn("__cy_legacy_exc_state", main_ir)
                self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_array_list_class_parameter_runs_dependency_value_destructor_cleanup(self):
        modes = [
            ("normal", "return 0", "consume(make_array(41))\nreturn released", False),
            (
                "unwind",
                "fail()\nreturn 0",
                "try:\n    consume(make_array(41))\nexcept RuntimeError:\n    return released\nreturn 0",
                True,
            ),
        ]
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

            def make_array(value: int64) -> array[list[Box], 1]:
                return array[list[Box], 1]([[Box(value)]])
        """).lstrip()

        for mode_name, consume_body, main_body, expect_cleanup_landing in modes:
            with self.subTest(mode=mode_name):
                consume_body_src = textwrap.indent(consume_body, "    ")
                main_body_src = textwrap.indent(main_body, "    ")
                source = (
                    "from dep import Box, make_array, released\n\n"
                    "def fail() -> int64:\n"
                    "    raise RuntimeError(\"boom\")\n"
                    "    return 0\n\n"
                    "def consume(value: array[list[Box], 1]) -> int64:\n"
                    f"{consume_body_src}\n\n"
                    "def main() -> int64:\n"
                    f"{main_body_src}\n"
                )

                with tempfile.TemporaryDirectory() as tmpdir:
                    path = os.path.join(tmpdir, "case.cy")
                    dep_path = os.path.join(tmpdir, "dep.cy")
                    output = os.path.join(tmpdir, "case")
                    with open(path, "w") as f:
                        f.write(source)
                    with open(dep_path, "w") as f:
                        f.write(dependency_source)

                    build_result = subprocess.run(
                        [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(build_result.returncode, 0, build_result.stderr)
                    run_result = subprocess.run(
                        [output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    main_ir = compile_file(
                        path,
                        search_paths=[tmpdir, ROOT],
                        externalize_imported_dependencies=True,
                    )

                self.assertEqual(run_result.returncode, 82, run_result.stderr)
                consume_ir = ir_function(main_ir, "consume")
                main_function_ir = ir_function(main_ir, "main")
                self.assertRegex(main_ir, r'declare \[1 x \{[^}]+\}\] @"dep__make_array"')
                self.assertIn('declare void @"dep__Box____del__"', main_ir)
                self.assertNotRegex(main_ir, r'define \[1 x \{[^}]+\}\] @"dep__make_array"')
                self.assertNotIn('define void @"dep__Box____del__"', main_ir)
                self.assertRegex(consume_ir, r'(?:call|invoke) void @"list__[^"]+____del__"')
                self.assertRegex(main_ir, r'(?:call|invoke) void @"dep__Box____del__"')
                if expect_cleanup_landing:
                    self.assertIn('invoke i64 @"fail"', consume_ir)
                    self.assertIn("function_cleanup_landing", consume_ir)
                self.assertNotIn("__cy_legacy_exc_state", main_ir)
                self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_tuple_class_return_runs_dependency_value_destructor_cleanup(self):
        cases = [
            ("tuple_class", "tuple[Box]", "(Box(value),)", 82),
            ("tuple_dict", "tuple[dict[int64, Box]]", "({1: Box(value)},)", 123),
            ("tuple_tuple", "tuple[tuple[Box]]", "((Box(value),),)", 82),
        ]
        for case_name, return_type, return_expr, expected_exit in cases:
            with self.subTest(case=case_name):
                source = textwrap.dedent("""
                    from dep import Box, make_tuple, released

                    def scope() -> int64:
                        values = make_tuple(41)
                        return 0

                    def main() -> int64:
                        scope()
                        return released
                """).lstrip()
                dependency_source = textwrap.dedent(f"""
                    released: int64 = 0

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def __del__(self):
                            global released
                            released = released + self.value

                    def make_tuple(value: int64) -> {return_type}:
                        return {return_expr}
                """).lstrip()

                with tempfile.TemporaryDirectory() as tmpdir:
                    path = os.path.join(tmpdir, "case.cy")
                    dep_path = os.path.join(tmpdir, "dep.cy")
                    output = os.path.join(tmpdir, "case")
                    with open(path, "w") as f:
                        f.write(source)
                    with open(dep_path, "w") as f:
                        f.write(dependency_source)

                    build_result = subprocess.run(
                        [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(build_result.returncode, 0, build_result.stderr)
                    run_result = subprocess.run(
                        [output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    main_ir = compile_file(
                        path,
                        search_paths=[tmpdir, ROOT],
                        externalize_imported_dependencies=True,
                    )

                self.assertEqual(run_result.returncode, expected_exit, run_result.stderr)
                scope_ir = ir_function(main_ir, "scope")
                self.assertRegex(main_ir, r'(?:call|invoke) void @"dep__Box____del__"')
                self.assertIn('declare {', main_ir)
                self.assertIn('@"dep__make_tuple"', main_ir)
                self.assertIn('declare void @"dep__Box____del__"', main_ir)
                self.assertNotIn('define void @"dep__Box____del__"', main_ir)
                self.assertNotIn("__cy_legacy_exc_state", scope_ir)
                self.assertNotIn("call_exc_flag", scope_ir)

    def test_externalized_import_nested_set_class_return_runs_dependency_element_destructor_cleanup(self):
        cases = [
            ("list_set", "list[set[Box]]", "[{Box(value)}]", 164),
            ("dict_set", "dict[int64, set[Box]]", "{1: {Box(value)}}", 123),
            ("tuple_set", "tuple[set[Box]]", "({Box(value)},)", 123),
        ]
        for case_name, return_type, return_expr, expected_exit in cases:
            with self.subTest(case=case_name):
                source = textwrap.dedent("""
                    from dep import Box, make_value, released

                    def scope() -> int64:
                        values = make_value(41)
                        return 0

                    def main() -> int64:
                        scope()
                        return released
                """).lstrip()
                dependency_source = textwrap.dedent(f"""
                    released: int64 = 0

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def __del__(self):
                            global released
                            released = released + self.value

                        def __hash__(self) -> int64:
                            return self.value

                        def __eq__(self, other: cref[Box]) -> bool:
                            return self.value == other.value

                    def make_value(value: int64) -> {return_type}:
                        return {return_expr}
                """).lstrip()

                with tempfile.TemporaryDirectory() as tmpdir:
                    path = os.path.join(tmpdir, "case.cy")
                    dep_path = os.path.join(tmpdir, "dep.cy")
                    output = os.path.join(tmpdir, "case")
                    with open(path, "w") as f:
                        f.write(source)
                    with open(dep_path, "w") as f:
                        f.write(dependency_source)

                    build_result = subprocess.run(
                        [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(build_result.returncode, 0, build_result.stderr)
                    run_result = subprocess.run(
                        [output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    main_ir = compile_file(
                        path,
                        search_paths=[tmpdir, ROOT],
                        externalize_imported_dependencies=True,
                    )

                self.assertEqual(run_result.returncode, expected_exit, run_result.stderr)
                scope_ir = ir_function(main_ir, "scope")
                self.assertRegex(main_ir, r'(?:call|invoke) void @"set__[^"]+____del__"')
                self.assertIn('@"dep__make_value"', main_ir)
                self.assertIn('declare void @"dep__Box____del__"', main_ir)
                self.assertNotIn('define void @"dep__Box____del__"', main_ir)
                self.assertNotIn("__cy_legacy_exc_state", scope_ir)
                self.assertNotIn("call_exc_flag", scope_ir)

    def test_externalized_import_variant_class_return_runs_dependency_member_destructor_cleanup(self):
        cases = [
            ("variant_class", "variant[Box, int64]", "variant[Box, int64](Box(value))", 41),
            ("list_variant", "list[variant[Box, int64]]", "[variant[Box, int64](Box(value))]", 41),
            ("dict_variant", "dict[int64, variant[Box, int64]]", "{1: variant[Box, int64](Box(value))}", 41),
            ("set_variant", "set[variant[Box, int64]]", "{variant[Box, int64](Box(value))}", 41),
            ("tuple_variant", "tuple[variant[Box, int64]]", "(variant[Box, int64](Box(value)),)", 41),
            ("variant_list", "variant[list[Box], int64]", "variant[list[Box], int64]([Box(value)])", 41),
        ]
        for case_name, return_type, return_expr, expected_exit_code in cases:
            with self.subTest(case=case_name):
                source = textwrap.dedent("""
                    from dep import Box, make_value, released

                    def scope() -> int64:
                        value = make_value(41)
                        return 0

                    def main() -> int64:
                        scope()
                        return released
                """).lstrip()
                dependency_source = textwrap.dedent(f"""
                    released: int64 = 0

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def __del__(self):
                            global released
                            released = released + self.value

                        def __hash__(self) -> int64:
                            return self.value

                        def __eq__(self, other: cref[Box]) -> bool:
                            return self.value == other.value

                    def make_value(value: int64) -> {return_type}:
                        return {return_expr}
                """).lstrip()

                with tempfile.TemporaryDirectory() as tmpdir:
                    path = os.path.join(tmpdir, "case.cy")
                    dep_path = os.path.join(tmpdir, "dep.cy")
                    output = os.path.join(tmpdir, "case")
                    with open(path, "w") as f:
                        f.write(source)
                    with open(dep_path, "w") as f:
                        f.write(dependency_source)

                    build_result = subprocess.run(
                        [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(build_result.returncode, 0, build_result.stderr)
                    run_result = subprocess.run(
                        [output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    main_ir = compile_file(
                        path,
                        search_paths=[tmpdir, ROOT],
                        externalize_imported_dependencies=True,
                    )

                self.assertEqual(run_result.returncode, expected_exit_code, run_result.stderr)
                self.assertIn('@"dep__make_value"', main_ir)
                if case_name == "set_variant":
                    self.assertRegex(main_ir, r'(?:call|invoke) void @"set__[^"]+____del__"')
                else:
                    self.assertRegex(main_ir, r'(?:call|invoke) void @"dep__Box____del__"')
                self.assertIn('declare void @"dep__Box____del__"', main_ir)
                self.assertNotIn('define void @"dep__Box____del__"', main_ir)
                self.assertNotIn("__cy_legacy_exc_state", main_ir)
                self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_variant_class_return_runs_dependency_member_destructor_on_unwind(self):
        cases = [
            ("variant_class", "variant[Box, int64]", "variant[Box, int64](Box(value))", 41),
            ("list_variant", "list[variant[Box, int64]]", "[variant[Box, int64](Box(value))]", 41),
            ("dict_variant", "dict[int64, variant[Box, int64]]", "{1: variant[Box, int64](Box(value))}", 41),
            ("set_variant", "set[variant[Box, int64]]", "{variant[Box, int64](Box(value))}", 41),
            ("tuple_variant", "tuple[variant[Box, int64]]", "(variant[Box, int64](Box(value)),)", 41),
            ("variant_list", "variant[list[Box], int64]", "variant[list[Box], int64]([Box(value)])", 41),
        ]
        for case_name, return_type, return_expr, expected_exit_code in cases:
            with self.subTest(case=case_name):
                source = textwrap.dedent("""
                    from dep import Box, make_value, released

                    def fail() -> int64:
                        raise RuntimeError("boom")
                        return 0

                    def scope() -> int64:
                        value = make_value(41)
                        fail()
                        return 0

                    def main() -> int64:
                        try:
                            scope()
                        except RuntimeError:
                            return released
                        return 0
                """).lstrip()
                dependency_source = textwrap.dedent(f"""
                    released: int64 = 0

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def __del__(self):
                            global released
                            released = released + self.value

                        def __hash__(self) -> int64:
                            return self.value

                        def __eq__(self, other: cref[Box]) -> bool:
                            return self.value == other.value

                    def make_value(value: int64) -> {return_type}:
                        return {return_expr}
                """).lstrip()

                with tempfile.TemporaryDirectory() as tmpdir:
                    path = os.path.join(tmpdir, "case.cy")
                    dep_path = os.path.join(tmpdir, "dep.cy")
                    output = os.path.join(tmpdir, "case")
                    with open(path, "w") as f:
                        f.write(source)
                    with open(dep_path, "w") as f:
                        f.write(dependency_source)

                    build_result = subprocess.run(
                        [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(build_result.returncode, 0, build_result.stderr)
                    run_result = subprocess.run(
                        [output],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    main_ir = compile_file(
                        path,
                        search_paths=[tmpdir, ROOT],
                        externalize_imported_dependencies=True,
                    )

                self.assertEqual(run_result.returncode, expected_exit_code, run_result.stderr)
                scope_ir = ir_function(main_ir, "scope")
                self.assertIn('invoke i64 @"fail"', scope_ir)
                self.assertIn("function_cleanup_landing", scope_ir)
                if case_name == "set_variant":
                    self.assertRegex(scope_ir, r'(?:call|invoke) void @"set__[^"]+____del__"')
                else:
                    self.assertRegex(main_ir, r'(?:call|invoke) void @"dep__Box____del__"')
                self.assertIn('declare void @"dep__Box____del__"', main_ir)
                self.assertNotIn('define void @"dep__Box____del__"', main_ir)
                self.assertNotIn("__cy_legacy_exc_state", main_ir)
                self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_variant_class_parameter_runs_dependency_member_destructor_cleanup(self):
        cases = [
            ("variant_class", "variant[Box, int64]", "variant[Box, int64](Box(value))", 41),
            ("list_variant", "list[variant[Box, int64]]", "[variant[Box, int64](Box(value))]", 41),
            ("dict_variant", "dict[int64, variant[Box, int64]]", "{1: variant[Box, int64](Box(value))}", 41),
            ("set_variant", "set[variant[Box, int64]]", "{variant[Box, int64](Box(value))}", 41),
            ("tuple_variant", "tuple[variant[Box, int64]]", "(variant[Box, int64](Box(value)),)", 41),
            ("variant_list", "variant[list[Box], int64]", "variant[list[Box], int64]([Box(value)])", 41),
        ]
        modes = [
            ("normal", "return 0", "consume(make_value(41))\nreturn released", False),
            (
                "unwind",
                "fail()\nreturn 0",
                "try:\n    consume(make_value(41))\nexcept RuntimeError:\n    return released\nreturn 0",
                True,
            ),
        ]
        for mode_name, consume_body, main_body, expect_cleanup_landing in modes:
            for case_name, value_type, return_expr, expected_exit_code in cases:
                with self.subTest(mode=mode_name, case=case_name):
                    consume_body_src = textwrap.indent(consume_body, "    ")
                    main_body_src = textwrap.indent(main_body, "    ")
                    source = (
                        "from dep import Box, make_value, released\n\n"
                        "def fail() -> int64:\n"
                        "    raise RuntimeError(\"boom\")\n"
                        "    return 0\n\n"
                        f"def consume(value: {value_type}) -> int64:\n"
                        f"{consume_body_src}\n\n"
                        "def main() -> int64:\n"
                        f"{main_body_src}\n"
                    )
                    dependency_source = textwrap.dedent(f"""
                        released: int64 = 0

                        class Box:
                            value: int64

                            def __init__(self, value: int64):
                                self.value = value

                            def __del__(self):
                                global released
                                released = released + self.value

                            def __hash__(self) -> int64:
                                return self.value

                            def __eq__(self, other: cref[Box]) -> bool:
                                return self.value == other.value

                        def make_value(value: int64) -> {value_type}:
                            return {return_expr}
                    """).lstrip()

                    with tempfile.TemporaryDirectory() as tmpdir:
                        path = os.path.join(tmpdir, "case.cy")
                        dep_path = os.path.join(tmpdir, "dep.cy")
                        output = os.path.join(tmpdir, "case")
                        with open(path, "w") as f:
                            f.write(source)
                        with open(dep_path, "w") as f:
                            f.write(dependency_source)

                        build_result = subprocess.run(
                            [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                            cwd=ROOT,
                            capture_output=True,
                            text=True,
                        )
                        self.assertEqual(build_result.returncode, 0, build_result.stderr)
                        run_result = subprocess.run(
                            [output],
                            cwd=ROOT,
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        main_ir = compile_file(
                            path,
                            search_paths=[tmpdir, ROOT],
                            externalize_imported_dependencies=True,
                        )

                    effective_expected = (
                        82
                        if expect_cleanup_landing
                        and case_name in {"list_variant", "dict_variant", "set_variant"}
                        else expected_exit_code
                    )
                    self.assertEqual(run_result.returncode, effective_expected, run_result.stderr)
                    consume_ir = ir_function(main_ir, "consume")
                    if expect_cleanup_landing:
                        self.assertIn("function_cleanup_landing", consume_ir)
                        if case_name not in {"list_variant", "dict_variant", "set_variant"}:
                            main_function_ir = ir_function(main_ir, "main")
                            self.assertNotIn("call_exception_cleanup", main_function_ir)
                    if case_name == "list_variant":
                        self.assertRegex(consume_ir, r'(?:call|invoke) void @"list__[^"]+____del__"')
                    elif case_name == "dict_variant":
                        self.assertRegex(consume_ir, r'(?:call|invoke) void @"dict__[^"]+____del__"')
                    elif case_name == "set_variant":
                        self.assertRegex(consume_ir, r'(?:call|invoke) void @"set__[^"]+____del__"')
                    else:
                        self.assertRegex(main_ir, r'(?:call|invoke) void @"dep__Box____del__"')
                    self.assertIn('declare void @"dep__Box____del__"', main_ir)
                    self.assertIn('declare i64 @"dep__Box____hash__"', main_ir)
                    self.assertIn('declare i1 @"dep__Box____eq__"', main_ir)
                    self.assertNotIn('define void @"dep__Box____del__"', main_ir)
                    self.assertNotIn("__cy_legacy_exc_state", main_ir)
                    self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_class_return_runs_dependency_destructor_on_unwind(self):
        source = textwrap.dedent("""
            from dep import Box, make, released

            def fail() -> int64:
                raise RuntimeError("boom")
                return 0

            def scope() -> int64:
                item = make(41)
                fail()
                return item.value

            def main() -> int64:
                try:
                    scope()
                except RuntimeError:
                    return released
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

            def make(value: int64) -> Box:
                return Box(value)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        self.assertEqual(run_result.returncode, 41, run_result.stderr)
        scope_ir = ir_function(main_ir, "scope")
        self.assertIn('invoke i64 @"fail"', scope_ir)
        self.assertIn("function_cleanup_landing", scope_ir)
        self.assertRegex(scope_ir, r'(?:call|invoke) void @"dep__Box____del__"')
        self.assertIn('declare {i64} @"dep__make"', main_ir)
        self.assertIn('declare void @"dep__Box____del__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_class_value_parameter_runs_dependency_destructor_cleanup(self):
        source = textwrap.dedent("""
            from dep import Box, make, released

            def consume(item: Box) -> int64:
                return item.value

            def main() -> int64:
                consume(make(41))
                return released
        """).lstrip()
        dependency_source = textwrap.dedent("""
            released: int64 = 0

            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global released
                    released = released + self.value

            def make(value: int64) -> Box:
                return Box(value)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            main_ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        self.assertEqual(run_result.returncode, 41, run_result.stderr)
        consume_ir = ir_function(main_ir, "consume__class_item_Box")
        self.assertRegex(consume_ir, r'(?:call|invoke) void @"dep__Box____del__"')
        self.assertIn('declare {i64} @"dep__make"', main_ir)
        self.assertIn('declare void @"dep__Box____del__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_externalized_import_global_is_declared_not_defined(self):
        source = textwrap.dedent("""
            from dep import bonus

            def main() -> int64:
                return bonus
        """).lstrip()
        dependency_source = textwrap.dedent("""
            bonus: int64 = 3
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                externalize_imported_dependencies=True,
            )

        self.assertIn('@"dep__bonus" = external global i64', ir)
        self.assertNotIn('@"dep__bonus" = internal global i64', ir)

    def test_cli_build_dependency_source_imports_links_transitive_objects(self):
        source = textwrap.dedent("""
            from mid import mid_get

            def main() -> int64:
                print(mid_get())
                return 0
        """).lstrip()
        mid_source = textwrap.dedent("""
            from leaf import get

            def mid_get() -> int64:
                return get()
        """).lstrip()
        leaf_source = textwrap.dedent("""
            def init_bonus() -> int64:
                print(71)
                return 99

            bonus: int64 = init_bonus()

            def get() -> int64:
                return bonus
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            mid_path = os.path.join(tmpdir, "mid.cy")
            leaf_path = os.path.join(tmpdir, "leaf.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(mid_path, "w") as f:
                f.write(mid_source)
            with open(leaf_path, "w") as f:
                f.write(leaf_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(run_result.stdout.count("71"), 1)
        self.assertEqual(run_result.stdout.count("99"), 1)

    def test_cli_build_dependency_source_imports_links_imported_global_once(self):
        source = textwrap.dedent("""
            from dep import bonus

            def main() -> int64:
                print(bonus)
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            def init_bonus() -> int64:
                print(71)
                return 99

            bonus: int64 = init_bonus()
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(run_result.stdout.count("71"), 1)
        self.assertEqual(run_result.stdout.count("99"), 1)

    def test_cli_build_dependency_source_imports_links_imported_class_methods(self):
        source = textwrap.dedent("""
            from dep import Box

            def main() -> int64:
                box = Box(4)
                print(box.value())
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Box:
                def __init__(self, x: int64):
                    self.x = x

                def value(self) -> int64:
                    return self.x
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(run_result.stdout.count("4"), 1)

    def test_cli_build_dependency_source_imports_links_imported_staticmethods(self):
        source = textwrap.dedent("""
            from dep import Box

            def main() -> int64:
                print(Box.value(5))
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Box:
                @staticmethod
                def value(x: int64) -> int64:
                    return x + 8
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(run_result.stdout.count("13"), 1)

    def test_cli_build_dependency_source_imports_links_imported_overloaded_function(self):
        source = textwrap.dedent("""
            from dep import choose

            def main() -> int64:
                print(choose(5))
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            @overload
            def choose(x: int64) -> int64:
                return x + 2

            @overload
            def choose(x: str) -> int64:
                return len(x)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(run_result.stdout.count("7"), 1)

    def test_cli_build_dependency_source_imports_links_imported_overloaded_class_methods(self):
        source = textwrap.dedent("""
            from dep import Box

            def main() -> int64:
                box = Box()
                print(box.read(5))
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Box:
                def __init__(self):
                    pass

                @overload
                def read(self, x: int64) -> int64:
                    return x + 1

                @overload
                def read(self, x: str) -> int64:
                    return len(x)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(run_result.stdout.count("6"), 1)

    def test_cli_build_dependency_source_imports_constructs_known_imported_type_object_actual(self):
        source = textwrap.dedent("""
            from dep import B

            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class A:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            def make(t: type[Speaker]) -> variant[A, B]:
                return t()

            def main() -> int64:
                t: type[Speaker] = B
                value = make(t)
                if isinstance(value, B):
                    print(value.speak())
                    return 0
                return 1
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class B:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 2
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(run_result.stdout.count("2"), 1)

    def test_cli_build_dependency_source_imports_constructs_imported_type_object_owned_vref(self):
        source = textwrap.dedent("""
            from dep import Dog

            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            def call(t: type[Speaker]) -> int64:
                speaker = vref[Speaker](t(41))
                return speaker.speak()

            def main() -> int64:
                t: type[Speaker] = Dog
                print(call(t))
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Dog:
                def __init__(self, n: int64):
                    self.n = n

                def speak(self) -> int64:
                    return self.n
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(run_result.stdout.strip(), "41")

    def test_cli_build_dependency_source_imports_constructs_hidden_type_object_owned_vref(self):
        source = textwrap.dedent("""
            from dep import Speaker, choose

            def call(t: type[Speaker]) -> int64:
                speaker = vref[Speaker](t(41))
                return speaker.speak()

            def main() -> int64:
                print(call(choose()))
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self, n: int64):
                    self.n = n

                def speak(self) -> int64:
                    return self.n

            def choose() -> type[Speaker]:
                t: type[Speaker] = Dog
                return t
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            build_result = subprocess.run(
                [CY, "build", "-O0", "--dependency-source-imports", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build_result.returncode, 0, build_result.stderr)
            run_result = subprocess.run(
                [output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(run_result.stdout.strip(), "41")

    def test_cli_ir_dependency_source_imports_keeps_imported_vref_witness_handle(self):
        source = textwrap.dedent("""
            from dep import make

            def main() -> int64:
                return make()
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def speak(self) -> int64:
                    return 7

            def make() -> int64:
                return vref[Speaker](Dog()).speak()
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            result = subprocess.run(
                [CY, "ir", "-O0", "--dependency-source-imports", path],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("define i64 @dep__make", result.stdout)
        self.assertIn("__cy_vref_witness_lookup_entries_data", result.stdout)
        self.assertIn("__cy_vref_witness_vtable_case_", result.stdout)
        self.assertRegex(
            result.stdout,
            r"@__cy_vtable_Dog_as_Speaker_descriptor = internal constant "
            r"\{ i64, i64, i64, i64, ptr, ptr, ptr \} "
            r"\{ i64 3, i64 [0-9]+, i64 1, i64 [0-9]+, ptr @__cy_vtable_Dog_as_Speaker_slots",
        )

    def test_cli_ir_dependency_source_materializes_owned_vref_witness_inputs(self):
        source = textwrap.dedent("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class A:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            def call(t: type[Speaker]) -> int64:
                speaker = vref[Speaker](t())
                return speaker.speak()

            def main() -> int64:
                t: type[Speaker] = A
                return call(t)
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 7

            def choose() -> type[Speaker]:
                t: type[Speaker] = Dog
                return t

            def dep_call(t: type[Speaker]) -> int64:
                speaker = vref[Speaker](t())
                return speaker.speak()
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)

            sidecar_ir = compile_file(
                dep_path, search_paths=[tmpdir, ROOT], include_entry_declarations=False
            )
            result = subprocess.run(
                [CY, "ir", "-O0", "--dependency-source", dep_path, path],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        _assert_linked_result_layout_drop_is_declared(self, result.stdout, sidecar_ir)
        self.assertIn("__cy_vref_witness_vtable_dep_", result.stdout)
        self.assertIn("__cy_vref_witness_lookup_entries_data", result.stdout)
        self.assertIn("__cy_type_object_constructor_witness_Speaker_0_entries", result.stdout)

    def test_cli_dependency_ir_ignores_unrepresentable_constructor_actual(self):
        source = textwrap.dedent("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class A:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            def make(t: type[Speaker]) -> variant[A]:
                return t()

            def main() -> int64:
                t: type[Speaker] = A
                value = make(t)
                if isinstance(value, A):
                    return value.speak()
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(source)
            base_ir = compile_file(path, search_paths=[tmpdir, ROOT])
            collection = collect_interface_abi_manifests([base_ir])
            header = collection.constructor_table_headers[0]
            dep_ir = textwrap.dedent(f"""
                @"__cy_module_dep_interface_abi_manifest" = constant {{i64, i64, i64, i8*, i64, i8*, i64, i8*}} {{i64 1, i64 2, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {{i64, i64, i64, i64, i8*}}*]* @"__cy_module_dep_type_object_constructor_tables" to i8*)}}
                @"__cy_module_dep_type_object_constructor_tables" = constant [1 x {{i64, i64, i64, i64, i8*}}*] [{{i64, i64, i64, i64, i8*}}* @"__cy_type_object_constructor_witness_Dep_0"]
                @"__cy_type_object_constructor_witness_Dep_0" = internal constant {{i64, i64, i64, i64, i8*}} {{i64 1, i64 {header.target_key_hash}, i64 0, i64 1, i8* bitcast ([1 x {{i64, i64, i8*}}]* @"__cy_type_object_constructor_witness_Dep_0_entries" to i8*)}}
                @"__cy_type_object_constructor_witness_Dep_0_entries" = internal constant [1 x {{i64, i64, i8*}}] [{{i64, i64, i8*}} {{i64 302, i64 1, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_dep_B_noargs" to i8*)}}]
                declare void @"__cy_type_object_constructor_box_dep_B_noargs"(i64*, i8*, i64)
            """).lstrip()
            dep_path = os.path.join(tmpdir, "dep.ll")
            with open(dep_path, "w") as f:
                f.write(dep_ir)

            result = subprocess.run(
                [CY, "ir", "-O0", "--dependency-ir", dep_path, path],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        main_entries = re.search(
            r'@__cy_type_object_constructor_witness_Speaker_0_entries = internal constant \[1 x [^\n]+',
            result.stdout,
        )
        self.assertIsNotNone(main_entries)
        self.assertNotIn("i64 302, i64", main_entries.group(0))

    def test_cli_ir_profile_reports_skipped_constructor_actual_with_result_layout(self):
        source = textwrap.dedent("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class A:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            def make(t: type[Speaker]) -> variant[A]:
                return t()

            def main() -> int64:
                t: type[Speaker] = A
                value = make(t)
                if isinstance(value, A):
                    return value.speak()
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(source)
            base_ir = compile_file(path, search_paths=[tmpdir, ROOT])
            collection = collect_interface_abi_manifests([base_ir])
            header = collection.constructor_table_headers[0]
            dep_ir = textwrap.dedent(f"""
                @"__cy_module_dep_interface_abi_manifest" = constant {{i64, i64, i64, i8*, i64, i8*, i64, i8*}} {{i64 1, i64 2, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {{i64, i64, i64, i64, i8*}}*]* @"__cy_module_dep_type_object_constructor_tables" to i8*)}}
                @"__cy_module_dep_type_object_constructor_tables" = constant [1 x {{i64, i64, i64, i64, i8*}}*] [{{i64, i64, i64, i64, i8*}}* @"__cy_type_object_constructor_witness_Dep_0"]
                @"__cy_type_object_constructor_witness_Dep_0" = internal constant {{i64, i64, i64, i64, i8*}} {{i64 1, i64 {header.target_key_hash}, i64 0, i64 1, i8* bitcast ([1 x {{i64, i64, i8*}}]* @"__cy_type_object_constructor_witness_Dep_0_entries" to i8*)}}
                @"__cy_type_object_constructor_witness_Dep_0_entries" = internal constant [1 x {{i64, i64, i8*}}] [{{i64, i64, i8*}} {{i64 302, i64 1, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_dep_B_noargs" to i8*)}}]
                @"__cy_module_dep_type_object_result_layout_count" = constant i64 1
                @"__cy_module_dep_type_object_result_layouts" = constant [1 x {{i64, i64, i64, i64, i8*}}*] [{{i64, i64, i64, i64, i8*}}* @"__cy_type_object_result_layout_dep_B"]
                @"__cy_type_object_result_layout_dep_B" = internal constant {{i64, i64, i64, i64, i8*}} {{i64 1, i64 302, i64 32, i64 8, i8* bitcast (void (i8*)* @"__cy_type_object_result_drop_dep_B" to i8*)}}
                declare void @"__cy_type_object_constructor_box_dep_B_noargs"(i64*, i8*, i64)
                declare void @"__cy_type_object_result_drop_dep_B"(i8*)
            """).lstrip()
            dep_path = os.path.join(tmpdir, "dep.ll")
            profile_dir = os.path.join(tmpdir, "profile")
            with open(dep_path, "w") as f:
                f.write(dep_ir)

            result = subprocess.run(
                [
                    CY,
                    "ir",
                    "-O0",
                    "--profile",
                    "--profile-dir",
                    profile_dir,
                    "--profile-snapshots",
                    "off",
                    "--dependency-ir",
                    dep_path,
                    path,
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            profile = self._load_latest_profile(profile_dir)

        self.assertEqual(result.returncode, 0, result.stderr)
        manifest_events = [
            event
            for event in profile["events"]
            if event["name"] == "support.interface_abi.manifests"
        ]
        skipped_events = [
            event
            for event in profile["events"]
            if event["name"] == "support.interface_abi.skipped_constructor_entries"
        ]
        self.assertEqual(len(manifest_events), 1)
        self.assertEqual(manifest_events[0]["meta"]["result_layout_count"], 2)
        self.assertEqual(manifest_events[0]["meta"]["merged_result_layout_count"], 2)
        self.assertEqual(len(skipped_events), 1)
        self.assertEqual(skipped_events[0]["meta"]["skipped_count"], 1)
        skipped = skipped_events[0]["meta"]["entries"][0]
        self.assertEqual(skipped["actual_type_id"], 302)
        self.assertEqual(skipped["boxed_constructor_helper_symbol"], "__cy_type_object_constructor_box_dep_B_noargs")
        self.assertEqual(skipped["result_layout_size"], 32)
        self.assertEqual(skipped["result_layout_align"], 8)
        self.assertEqual(skipped["result_layout_drop_helper_symbol"], "__cy_type_object_result_drop_dep_B")
        self.assertEqual(skipped["reason"], "missing_main_result_index")

    def test_cli_dependency_source_ignores_unrepresentable_constructor_actual(self):
        source = textwrap.dedent("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class A:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            def make(t: type[Speaker]) -> variant[A]:
                return t()

            def main() -> int64:
                t: type[Speaker] = A
                value = make(t)
                if isinstance(value, A):
                    return value.speak()
                return 0
        """).lstrip()
        dependency_source = textwrap.dedent("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class B:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 2

            def dep_make(t: type[Speaker]) -> variant[B]:
                return t()
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            dep_path = os.path.join(tmpdir, "dep.cy")
            with open(path, "w") as f:
                f.write(source)
            with open(dep_path, "w") as f:
                f.write(dependency_source)
            result = subprocess.run(
                [CY, "ir", "-O0", "--dependency-source", dep_path, path],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("__cy_type_object_constructor_witness_Speaker_0_entries", result.stdout)
        self.assertNotIn("__cy_type_object_constructor_box_dep_B_noargs", result.stdout)

    @unittest.skipUnless(platform.system() == "Darwin", "Mach-O assembly shape is Darwin-specific")
    def test_build_uses_direct_calls_for_same_module_recursion_on_darwin(self):
        source = textwrap.dedent("""
            def fib(n: int64) -> int64:
                if n == 0:
                    return 0
                if n == 1:
                    return 1
                return fib(n - 1) + fib(n - 2)

            def main() -> int64:
                return fib(10)
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            output = os.path.join(tmpdir, "case")
            with open(path, "w") as f:
                f.write(source)

            subprocess.run(
                [CY, "build", "-O3", path, "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )
            asm_result = subprocess.run(
                ["otool", "-tvV", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        start = asm_result.stdout.index("_fib:")
        end = asm_result.stdout.index("_main:", start)
        fib_asm = asm_result.stdout[start:end]
        self.assertIn("bl\t_fib", fib_asm)
        self.assertNotIn("blr", fib_asm)

    @unittest.skipUnless(platform.system() == "Darwin", "Mach-O assembly shape is Darwin-specific")
    def test_repository_fibonacci_build_uses_direct_native_recursion_on_darwin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output = os.path.join(tmpdir, "fibonacci")
            subprocess.run(
                [CY, "build", "-O3", os.path.join(ROOT, "benchmarks", "fibonacci", "fibonacci.cy"), "-o", output],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

            assert_direct_native_fibonacci_call(Path(output))

    def test_zero_cost_eh_execution_detection_requires_active_personality(self):
        support_only = textwrap.dedent("""
            define i32 @"__cy_personality_v0"() {
            entry:
              ret i32 0
            }
        """)
        active_eh = textwrap.dedent("""
            declare i32 @"__cy_personality_v0"(i32, i32, i64, i8*, i8*)

            define i64 @"main"() personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0" {
            entry:
              ret i64 0
            }
        """)

        self.assertFalse(ir_needs_zero_cost_eh_execution(support_only))
        self.assertTrue(ir_needs_zero_cost_eh_execution(active_eh))

    def test_native_executable_runner_helpers_are_removed(self):
        self.assertFalse(hasattr(support_module, "rename_main_for_native_runner"))
        self.assertFalse(hasattr(support_module, "native_eh_cache_exe_path"))

    def test_run_uses_native_execution_for_zero_cost_exception_handling(self):
        source = textwrap.dedent("""
            def checked_div(a: int64, b: int64) -> int64:
                if b == 0:
                    raise ValueError("divide by zero")
                return a // b

            def main() -> int64:
                try:
                    return checked_div(42, 0)
                except ValueError as err:
                    print(err.message)
                    return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(source)

            result = subprocess.run(
                [CY, "run", "-O0", path],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertIn("divide by zero", result.stdout)
        self.assertIn("exit code: 0", result.stderr)

    def test_run_lljit_eh_path_reports_full_int64_return_value(self):
        source = textwrap.dedent("""
            def main() -> int64:
                try:
                    raise ValueError
                except ValueError:
                    return 300
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(source)

            result = subprocess.run(
                [CY, "run", "-O0", path],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(result.stdout, "")
        self.assertIn("exit code: 300", result.stderr)

    def test_run_lljit_eh_path_keeps_user_stdout_marker_text(self):
        source = textwrap.dedent("""
            def main() -> int64:
                try:
                    raise ValueError
                except ValueError:
                    print("__CY_EXIT_CODE__999")
                    return 7
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(source)

            result = subprocess.run(
                [CY, "run", "-O0", path],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertIn("__CY_EXIT_CODE__999", result.stdout)
        self.assertIn("exit code: 7", result.stderr)
        self.assertNotIn("exit code: 999", result.stderr)

    def test_run_eh_profile_reports_lljit_execution(self):
        source = textwrap.dedent("""
            def main() -> int64:
                try:
                    raise ValueError
                except ValueError:
                    return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            cache_dir = os.path.join(tmpdir, "cy-cache")
            profile_dir = os.path.join(tmpdir, "profile")
            with open(path, "w") as f:
                f.write(source)
            env = dict(os.environ, CY_CACHE_DIR=cache_dir)
            command = [
                CY,
                "run",
                "-O0",
                "--profile",
                "--profile-dir",
                profile_dir,
                "--profile-snapshots",
                "off",
                path,
            ]

            subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=True)
            second = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=True)

            profile = self._load_latest_profile(profile_dir)
            event_names = {event["name"] for event in profile["events"]}

            self.assertIn("exit code: 0", second.stderr)
            self.assertIn("support.execution.lljit", event_names)
            self.assertIn("support.lljit.capabilities", event_names)
            self.assertNotIn("support.execution.native_eh", event_names)
            self.assertNotIn("support.native_eh.cache_hit", event_names)

    def test_build_profile_reports_in_process_linker_capability_when_available(self):
        source = textwrap.dedent("""
            def main() -> int64:
                print("built")
                return 0
        """).lstrip()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            output = os.path.join(tmpdir, "case")
            cache_dir = os.path.join(tmpdir, "cy-cache")
            profile_dir = os.path.join(tmpdir, "profile")
            with open(path, "w") as f:
                f.write(source)
            env = dict(os.environ, CY_CACHE_DIR=cache_dir)
            # The build runs twice and the latest profile is inspected, so the second run must
            # link again instead of being skipped as an unchanged target by the build cache.
            command = [
                CY,
                "build",
                "-O0",
                "--force-build",
                "--profile",
                "--profile-dir",
                profile_dir,
                "--profile-snapshots",
                "off",
                path,
                "-o",
                output,
            ]

            subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=True)
            subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=True)
            exe_result = subprocess.run([output], cwd=ROOT, capture_output=True, text=True, check=True)

            profile = self._load_latest_profile(profile_dir)
            event_names = {event["name"] for event in profile["events"]}

            self.assertTrue(os.path.exists(output))
            self.assertIn("built", exe_result.stdout)
            self.assertIn("build.linker.capabilities", event_names)
            self.assertNotIn("build.cache_hit", event_names)


if __name__ == "__main__":
    unittest.main()
