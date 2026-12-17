import os
import tempfile
import types
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest import mock

from cyc import jit_backend, legacy_llvm_backend, support
from cyc import main as cy_main
from cyc.compilation_inputs import CompilationInputs, source_text_sha256

MINIMAL_MAIN_IR = """
define i64 @main() {
entry:
  ret i64 42
}
"""


def _compile_recording_entry(filepath: str, **kwargs: object) -> str:
    """Stand in for ``compile_file`` while still reporting the entry as a consumed input."""

    input_sink = kwargs.get("input_sink")
    if isinstance(input_sink, CompilationInputs):
        digest = source_text_sha256(filepath)
        if digest is not None:
            input_sink.record_file(filepath, digest, is_source_text=True)
    return MINIMAL_MAIN_IR


def _fake_lljit_module():
    calls = []

    return types.SimpleNamespace(
        calls=calls,
        link_ir_modules=mock.Mock(),
        cy_support_runtime_symbols=mock.Mock(return_value={"cy_alloc": 1}),
        cy_support_runtime_info=mock.Mock(
            return_value=types.SimpleNamespace(
                available=True,
                sources=tuple(source for source in jit_backend._expected_cy_support_runtime_sources()),
                source_count=len(jit_backend._expected_cy_support_runtime_sources()),
                source_hash=jit_backend._expected_cy_support_runtime_source_hash(),
                symbol_count=1,
            )
        ),
        run_ir=mock.Mock(side_effect=lambda ir, **kwargs: calls.append((ir, kwargs)) or 42),
        probe_cy_eh_support=mock.Mock(
            return_value=types.SimpleNamespace(
                supported=True,
                jitlink=True,
                eh_frame_registration=True,
                platform_unwind=True,
                safe_entry=True,
                message="ok",
                runtime_symbols=True,
                cy_runtime_eh=True,
            )
        ),
    )


def _fake_interface_abi():
    return types.SimpleNamespace(
        manifests=[],
        vref_count=0,
        static_count=0,
        constructor_count=0,
        result_layouts=[],
        result_layout_headers=[],
        merged_vref_descriptors=[],
        merged_result_layouts=[],
        merged_static_tables=[],
        merged_constructor_tables=[],
    )


class CyJITBackendTests(unittest.TestCase):
    def test_lljit_available_requires_cy_backend_facade(self):
        with mock.patch("cyc.jit_backend.load_lljit", return_value=types.SimpleNamespace()):
            self.assertFalse(jit_backend.lljit_available())

        with mock.patch("cyc.jit_backend.load_lljit", return_value=_fake_lljit_module()):
            self.assertTrue(jit_backend.lljit_available())

    def test_check_lljit_backend_capabilities_reports_missing_facade(self):
        with mock.patch("cyc.jit_backend.load_lljit", return_value=types.SimpleNamespace(run_ir=object())):
            report = jit_backend.check_lljit_backend_capabilities()

        self.assertFalse(report.available)
        self.assertIn("link_ir_modules", report.missing)
        self.assertIn("cy_support_runtime_symbols", report.missing)
        self.assertIn("cy_support_runtime_info", report.missing)
        self.assertIn("missing Cy backend attribute", report.message)

    def test_check_lljit_backend_capabilities_requires_runtime_symbols(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.cy_support_runtime_symbols.return_value = {}
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            report = jit_backend.check_lljit_backend_capabilities()

        self.assertFalse(report.available)
        self.assertFalse(report.runtime_symbols)
        self.assertFalse(report.runtime_metadata)
        self.assertEqual(report.missing, ("cy_support_runtime_symbols",))

    def test_check_lljit_backend_capabilities_requires_runtime_metadata(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.cy_support_runtime_info.return_value = types.SimpleNamespace(
            available=False,
            sources=(),
            source_count=0,
            source_hash="",
            symbol_count=0,
        )
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            report = jit_backend.check_lljit_backend_capabilities()

        self.assertFalse(report.available)
        self.assertTrue(report.runtime_symbols)
        self.assertFalse(report.runtime_metadata)
        self.assertEqual(report.missing, ("cy_support_runtime_info",))
        self.assertIn("does not report embedded Cy support runtime metadata", report.message)

    def test_check_lljit_backend_capabilities_rejects_runtime_source_drift(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.cy_support_runtime_info.return_value = types.SimpleNamespace(
            available=True,
            sources=("support/memory.cpp",),
            source_count=1,
            source_hash=jit_backend._expected_cy_support_runtime_source_hash(),
            symbol_count=1,
        )
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            report = jit_backend.check_lljit_backend_capabilities()

        self.assertFalse(report.available)
        self.assertTrue(report.runtime_symbols)
        self.assertFalse(report.runtime_metadata)
        self.assertEqual(report.missing, ("cy_support_runtime_sources",))
        self.assertIn("source list is out of sync", report.message)

    def test_check_lljit_backend_capabilities_rejects_runtime_source_hash_drift(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.cy_support_runtime_info.return_value = types.SimpleNamespace(
            available=True,
            sources=tuple(source for source in jit_backend._expected_cy_support_runtime_sources()),
            source_count=len(jit_backend._expected_cy_support_runtime_sources()),
            source_hash="stale",
            symbol_count=1,
        )
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            report = jit_backend.check_lljit_backend_capabilities()

        self.assertFalse(report.available)
        self.assertTrue(report.runtime_symbols)
        self.assertFalse(report.runtime_metadata)
        self.assertEqual(report.missing, ("cy_support_runtime_source_hash",))
        self.assertIn("source hash is out of sync", report.message)

    def test_check_lljit_backend_capabilities_checks_eh_when_required(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.probe_cy_eh_support.return_value = types.SimpleNamespace(
            supported=False,
            jitlink=True,
            eh_frame_registration=False,
            platform_unwind=True,
            safe_entry=False,
            message="EH probe failed",
            runtime_symbols=True,
            cy_runtime_eh=False,
        )
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            report = jit_backend.check_lljit_backend_capabilities(require_eh=True)

        self.assertFalse(report.available)
        self.assertTrue(report.runtime_symbols)
        self.assertTrue(report.runtime_metadata)
        self.assertFalse(report.eh_supported)
        self.assertTrue(report.eh_runtime_symbols)
        self.assertFalse(report.cy_runtime_eh)
        self.assertEqual(report.missing, ("cy_eh_support",))
        self.assertEqual(report.message, "EH probe failed")

    def test_check_lljit_backend_capabilities_reports_runtime_eh_evidence(self):
        fake_lljit = _fake_lljit_module()
        profiler = types.SimpleNamespace(
            events=[],
            event=lambda name, **meta: profiler.events.append((name, meta)),
            stage=lambda *args, **kwargs: nullcontext(),
        )
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            report = jit_backend.check_lljit_backend_capabilities(require_eh=True, profiler=profiler)

        self.assertTrue(report.available)
        self.assertTrue(report.eh_supported)
        self.assertTrue(report.eh_runtime_symbols)
        self.assertTrue(report.cy_runtime_eh)
        self.assertEqual(profiler.events[-1][0], "support.lljit.capabilities")
        self.assertTrue(profiler.events[-1][1]["eh_runtime_symbols"])
        self.assertTrue(profiler.events[-1][1]["cy_runtime_eh"])

    def test_execute_linked_ir_with_lljit_calls_i64_main(self):
        fake_lljit = _fake_lljit_module()
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            result = jit_backend.execute_linked_ir_with_lljit(
                MINIMAL_MAIN_IR,
                options=jit_backend.CyJITOptions(opt_level=2, module_name="unit_module"),
            )

        self.assertEqual(result.exit_code, 42)
        self.assertEqual(result.backend, "lljit")
        self.assertTrue(result.optimized)
        self.assertFalse(result.used_eh)
        fake_lljit.run_ir.assert_called_once_with(
            MINIMAL_MAIN_IR,
            opt_level=2,
            module_name="unit_module",
            entry_symbol="main",
            require_eh=False,
            use_jitlink=True,
            profiler=mock.ANY,
        )
        fake_lljit.cy_support_runtime_symbols.assert_called_once_with()

    def test_execute_linked_ir_with_lljit_requires_eh_when_requested(self):
        fake_lljit = _fake_lljit_module()
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            result = jit_backend.execute_linked_ir_with_lljit(
                MINIMAL_MAIN_IR,
                options=jit_backend.CyJITOptions(require_eh=True),
            )

        self.assertTrue(result.used_eh)
        fake_lljit.run_ir.assert_called_once_with(
            MINIMAL_MAIN_IR,
            opt_level=0,
            module_name="<jit>",
            entry_symbol="main",
            require_eh=True,
            use_jitlink=True,
            profiler=mock.ANY,
        )
        fake_lljit.probe_cy_eh_support.assert_called_once_with()

    def test_probe_cy_eh_support_uses_cy_shaped_lljit_report(self):
        fake_lljit = _fake_lljit_module()
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            report = jit_backend.probe_cy_eh_support()

        self.assertTrue(report.supported)
        self.assertTrue(report.jitlink)
        self.assertTrue(report.eh_frame_registration)
        self.assertTrue(report.platform_unwind)
        self.assertTrue(report.safe_entry)
        self.assertTrue(report.runtime_symbols)
        self.assertTrue(report.cy_runtime_eh)
        self.assertEqual(report.message, "ok")
        fake_lljit.probe_cy_eh_support.assert_called_once_with()

    def test_execute_linked_ir_always_uses_lljit(self):
        cy_result = jit_backend.CyJITResult(
            exit_code=7,
            backend="lljit",
            used_eh=False,
            optimized=False,
        )
        with mock.patch("cyc.jit_backend.execute_linked_ir_with_lljit", return_value=cy_result) as execute:
            result = support.execute_linked_ir(MINIMAL_MAIN_IR, "default_module")

        self.assertEqual(result, 7)
        options = execute.call_args.kwargs["options"]
        self.assertEqual(options.module_name, "default_module")
        self.assertFalse(options.require_eh)

    def test_execute_linked_ir_profiles_backend_selection(self):
        cy_result = jit_backend.CyJITResult(
            exit_code=7,
            backend="lljit",
            used_eh=False,
            optimized=True,
        )
        profiler = types.SimpleNamespace(
            events=[],
            event=lambda name, **meta: profiler.events.append((name, meta)),
            stage=lambda *args, **kwargs: nullcontext(),
        )
        with mock.patch("cyc.jit_backend.execute_linked_ir_with_lljit", return_value=cy_result):
            result = support.execute_linked_ir(MINIMAL_MAIN_IR, "profiled_module", opt_level=2, profiler=profiler)

        self.assertEqual(result, 7)
        selected = next(meta for name, meta in profiler.events if name == "support.execution.selected")
        self.assertEqual(selected["backend"], "lljit")
        self.assertEqual(selected["module"], "profiled_module")
        self.assertEqual(selected["opt_level"], 2)
        self.assertFalse(selected["require_eh"])
        self.assertFalse(selected["legacy_fallback"])
        self.assertFalse(selected["external_tool_subprocess"])
        lljit_event = next(meta for name, meta in profiler.events if name == "support.execution.lljit")
        self.assertEqual(lljit_event["opt_level"], 2)
        self.assertTrue(lljit_event["use_jitlink"])
        self.assertFalse(lljit_event["legacy_fallback"])
        self.assertFalse(lljit_event["external_tool_subprocess"])

    def test_execute_linked_ir_profiles_eh_selection(self):
        cy_result = jit_backend.CyJITResult(
            exit_code=7,
            backend="lljit",
            used_eh=True,
            optimized=False,
        )
        eh_ir = """
declare i32 @"__cy_personality_v0"(i32, i32, i64, i8*, i8*)

define i64 @"main"() personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0" {
entry:
  ret i64 7
}
"""
        profiler = types.SimpleNamespace(
            events=[],
            event=lambda name, **meta: profiler.events.append((name, meta)),
            stage=lambda *args, **kwargs: nullcontext(),
        )
        with mock.patch("cyc.jit_backend.execute_linked_ir_with_lljit", return_value=cy_result):
            result = support.execute_linked_ir(eh_ir, "profiled_eh_module", profiler=profiler)

        self.assertEqual(result, 7)
        selected = next(meta for name, meta in profiler.events if name == "support.execution.selected")
        self.assertEqual(selected["backend"], "lljit")
        self.assertTrue(selected["require_eh"])
        self.assertFalse(selected["external_tool_subprocess"])
        lljit_event = next(meta for name, meta in profiler.events if name == "support.execution.lljit")
        self.assertTrue(lljit_event["require_eh"])
        self.assertFalse(lljit_event["external_tool_subprocess"])

    def test_execute_linked_ir_ignores_legacy_backend_selectors(self):
        cases = (
            {"CY_LLJIT_BACKEND": "1"},
            {"CY_JIT_BACKEND": "auto"},
            {"CY_JIT_BACKEND": "lljit"},
            {"CY_JIT_BACKEND": "strict-lljit"},
            {"CY_JIT_BACKEND": "legacy"},
        )
        for env in cases:
            with self.subTest(env=env):
                cy_result = jit_backend.CyJITResult(
                    exit_code=7,
                    backend="lljit",
                    used_eh=False,
                    optimized=False,
                )
                with mock.patch.dict("os.environ", env, clear=True):
                    with mock.patch("cyc.jit_backend.execute_linked_ir_with_lljit", return_value=cy_result) as execute:
                        result = support.execute_linked_ir(MINIMAL_MAIN_IR, "env_module")

                self.assertEqual(result, 7)
                options = execute.call_args.kwargs["options"]
                self.assertEqual(options.module_name, "env_module")
                self.assertFalse(options.require_eh)

    def test_execute_linked_ir_lljit_failure_has_no_legacy_fallback(self):
        with mock.patch("cyc.jit_backend.execute_linked_ir_with_lljit", side_effect=ValueError("boom")):
            with self.assertRaisesRegex(RuntimeError, "LLJIT backend failed"):
                support.execute_linked_ir(MINIMAL_MAIN_IR, "mandatory_module")

    def test_execute_linked_ir_failure_does_not_fall_back_to_mcjit_even_with_removed_env(self):
        with mock.patch.dict(
            "os.environ",
            {"CY_LLJIT_BACKEND": "1", "CY_LLJIT_ALLOW_LEGACY_FALLBACK": "1"},
            clear=False,
        ):
            with mock.patch("cyc.jit_backend.execute_linked_ir_with_lljit", side_effect=ValueError("boom")):
                with self.assertRaisesRegex(RuntimeError, "LLJIT backend failed"):
                    support.execute_linked_ir(MINIMAL_MAIN_IR, "fallback_module")

        self.assertFalse(hasattr(legacy_llvm_backend, "jit_execute"))

    def test_direct_jit_execute_routes_to_lljit(self):
        cy_result = jit_backend.CyJITResult(
            exit_code=11,
            backend="lljit",
            used_eh=False,
            optimized=False,
        )
        with mock.patch("cyc.jit_backend.execute_linked_ir_with_lljit", return_value=cy_result) as execute:
            result = support.jit_execute(MINIMAL_MAIN_IR, "direct_lljit")

        self.assertEqual(result, 11)
        options = execute.call_args.kwargs["options"]
        self.assertEqual(options.module_name, "direct_lljit")
        self.assertFalse(options.require_eh)

    def test_direct_jit_execute_failure_does_not_fall_back_to_mcjit_even_with_removed_env(self):
        with mock.patch.dict(
            "os.environ",
            {"CY_LLJIT_BACKEND": "1", "CY_LLJIT_ALLOW_LEGACY_FALLBACK": "1"},
            clear=False,
        ):
            with mock.patch("cyc.jit_backend.execute_linked_ir_with_lljit", side_effect=ValueError("boom")):
                with self.assertRaisesRegex(RuntimeError, "LLJIT backend failed"):
                    support.jit_execute(MINIMAL_MAIN_IR, "strict_direct_mcjit_fallback")

        self.assertFalse(hasattr(legacy_llvm_backend, "jit_execute"))

    def test_zero_cost_eh_detection_replaces_native_executable_naming(self):
        active_eh = """
declare i32 @"__cy_personality_v0"(i32, i32, i64, i8*, i8*)

define i64 @"main"() personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0" {
entry:
  ret i64 0
}
"""
        support_definition_only = """
define i32 @"__cy_personality_v0"() {
entry:
  ret i32 0
}
"""

        self.assertTrue(support.ir_needs_zero_cost_eh_execution(active_eh))
        self.assertFalse(support.ir_needs_zero_cost_eh_execution(support_definition_only))
        self.assertEqual(
            support.ir_needs_zero_cost_eh_execution(active_eh),
            support.ir_needs_native_eh_execution(active_eh),
        )

    def test_init_llvm_is_forbidden(self):
        with self.assertRaisesRegex(RuntimeError, "initialization has been removed"):
            support.init_llvm()

    def test_reset_jit_state_shutdown_is_removed(self):
        with self.assertRaisesRegex(RuntimeError, "shutdown has been removed"):
            support.reset_jit_state(shutdown_llvm=True)

    def test_reset_jit_state_without_shutdown_is_allowed(self):
        engine = mock.Mock()
        engine.closed = False
        legacy_llvm_backend.JIT_ENGINES.append(engine)
        support.reset_jit_state(shutdown_llvm=False)

        engine.close.assert_called_once()
        self.assertEqual(legacy_llvm_backend.JIT_ENGINES, [])

    def test_link_support_into_module_routes_to_native_ir_linker_without_support_ir(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.link_ir_modules.return_value = "linked ir"
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            with mock.patch("cyc.support.load_lljit", return_value=fake_lljit):
                with mock.patch("cyc.support.collect_interface_abi_manifests", return_value=_fake_interface_abi()):
                    with mock.patch("cyc.support.assert_no_inline_primitive_calls") as assert_no_residuals:
                        result = support.link_support_into_module(
                            MINIMAL_MAIN_IR,
                            opt_level=2,
                        )

        self.assertEqual(result, "linked ir")
        fake_lljit.link_ir_modules.assert_called_once_with(
            MINIMAL_MAIN_IR,
            [],
            opt_level=2,
            module_name="<cy-support>",
        )
        assert_no_residuals.assert_called_once_with("linked ir", 2)

    def test_run_file_does_not_regenerate_or_link_support_ir_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "main.cy"
            source.write_text("def main() -> int64:\n    return 42\n", encoding="utf-8")
            with mock.patch("cyc.compiler.compile_file", return_value=MINIMAL_MAIN_IR) as compile_file:
                with mock.patch("cyc.support.link_support_into_module", return_value="linked ir") as link_support:
                    with mock.patch("cyc.support.execute_linked_ir", return_value=42) as execute:
                        with mock.patch("builtins.print"):
                            cy_main.run_file(str(source), opt_level=2, target_cache=False)

        compile_file.assert_called_once_with(
            str(source),
            opt_level=2,
            typeflow_return_gate="off",
            profiler=mock.ANY,
            diagnostic_sink=mock.ANY,
        )
        link_support.assert_called_once_with(
            MINIMAL_MAIN_IR,
            dependency_ir_modules=[],
            interface_abi_materialization_ir_modules=[],
            interface_abi_ir_modules=[],
            opt_level=2,
            profiler=mock.ANY,
            include_std_provider_ir=True,
        )
        execute.assert_called_once_with("linked ir", "main.cy", opt_level=2, profiler=mock.ANY)

    def test_run_file_reuses_linked_image_of_unchanged_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "main.cy"
            source.write_text("def main() -> int64:\n    return 42\n", encoding="utf-8")
            with (
                mock.patch.dict(os.environ, {"CY_CACHE_DIR": str(Path(tmp) / "cache")}),
                mock.patch(
                    "cyc.compiler.compile_file", side_effect=_compile_recording_entry
                ) as compile_file,
                mock.patch("cyc.support.link_support_into_module", return_value="linked ir") as link,
                mock.patch("cyc.support.execute_linked_ir", return_value=42) as execute,
                mock.patch("builtins.print"),
            ):
                cy_main.run_file(str(source), opt_level=2)
                cy_main.run_file(str(source), opt_level=2)

        # The second run skips compilation and linking but still goes through the JIT.
        compile_file.assert_called_once()
        link.assert_called_once()
        self.assertEqual(execute.call_count, 2)
        self.assertEqual(execute.call_args_list[1].args[0], "linked ir")

    def test_run_file_recompiles_when_cached_source_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "main.cy"
            source.write_text("def main() -> int64:\n    return 42\n", encoding="utf-8")
            with (
                mock.patch.dict(os.environ, {"CY_CACHE_DIR": str(Path(tmp) / "cache")}),
                mock.patch(
                    "cyc.compiler.compile_file", side_effect=_compile_recording_entry
                ) as compile_file,
                mock.patch("cyc.support.link_support_into_module", return_value="linked ir"),
                mock.patch("cyc.support.execute_linked_ir", return_value=42),
                mock.patch("builtins.print"),
            ):
                cy_main.run_file(str(source), opt_level=2)
                source.write_text("def main() -> int64:\n    return 43\n", encoding="utf-8")
                cy_main.run_file(str(source), opt_level=2)

        self.assertEqual(compile_file.call_count, 2)

    def test_link_support_into_module_materializes_but_does_not_link_interface_abi_sidecars(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.link_ir_modules.return_value = "linked ir"
        dependency_ir = 'define i64 @dependency_answer() { ret i64 41 }\n'
        materialization_abi_ir = 'define i64 @materialization_abi_answer() { ret i64 42 }\n'
        abi_only_ir = 'declare i64 @abi_only_answer()\n'
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            with mock.patch("cyc.support.load_lljit", return_value=fake_lljit):
                with mock.patch("cyc.support.collect_interface_abi_manifests", return_value=_fake_interface_abi()):
                    with mock.patch("cyc.support.skipped_linked_type_object_constructor_entries", return_value=[]):
                        with mock.patch(
                            "cyc.support.materialize_linked_type_object_static_tables",
                            side_effect=lambda ir, **_kwargs: ir,
                        ):
                            with mock.patch(
                                "cyc.support.materialize_linked_vref_witness_lookup_index",
                                side_effect=lambda ir, **_kwargs: ir,
                            ):
                                with mock.patch(
                                    "cyc.support.materialize_linked_type_object_result_layout_index",
                                    side_effect=lambda ir, **_kwargs: ir,
                                ):
                                    with mock.patch(
                                        "cyc.support.materialize_linked_type_object_constructor_tables",
                                        side_effect=lambda ir, **_kwargs: ir,
                                    ):
                                        with mock.patch("cyc.support.assert_no_inline_primitive_calls"):
                                            result = support.link_support_into_module(
                                                MINIMAL_MAIN_IR,
                                                dependency_ir_modules=[dependency_ir],
                                                interface_abi_materialization_ir_modules=[materialization_abi_ir],
                                                interface_abi_ir_modules=[abi_only_ir],
                                                opt_level=2,
                                            )

        self.assertEqual(result, "linked ir")
        fake_lljit.link_ir_modules.assert_called_once_with(
            MINIMAL_MAIN_IR,
            [dependency_ir],
            opt_level=2,
            module_name="<cy-support>",
        )

    def test_link_support_into_module_rejects_both_interface_abi_materialization_names(self):
        with self.assertRaisesRegex(ValueError, "deprecated compatibility alias"):
            support.link_support_into_module(
                MINIMAL_MAIN_IR,
                interface_abi_materialization_ir_modules=["new"],
                linkable_interface_abi_ir_modules=["old"],
            )

    def test_link_support_into_module_keeps_deprecated_linkable_alias_compatible(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.link_ir_modules.return_value = "linked ir"
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            with mock.patch("cyc.support.load_lljit", return_value=fake_lljit):
                with mock.patch("cyc.support.collect_interface_abi_manifests", return_value=_fake_interface_abi()):
                    with mock.patch("cyc.support.skipped_linked_type_object_constructor_entries", return_value=[]):
                        with mock.patch(
                            "cyc.support.materialize_linked_type_object_static_tables",
                            side_effect=lambda ir, **_kwargs: ir,
                        ):
                            with mock.patch(
                                "cyc.support.materialize_linked_vref_witness_lookup_index",
                                side_effect=lambda ir, **_kwargs: ir,
                            ):
                                with mock.patch(
                                    "cyc.support.materialize_linked_type_object_result_layout_index",
                                    side_effect=lambda ir, **_kwargs: ir,
                                ):
                                    with mock.patch(
                                        "cyc.support.materialize_linked_type_object_constructor_tables",
                                        side_effect=lambda ir, **_kwargs: ir,
                                    ):
                                        with mock.patch("cyc.support.assert_no_inline_primitive_calls"):
                                            result = support.link_support_into_module(
                                                MINIMAL_MAIN_IR,
                                                linkable_interface_abi_ir_modules=["declare i64 @sidecar()\n"],
                                            )

        self.assertEqual(result, "linked ir")
        fake_lljit.link_ir_modules.assert_called_once_with(
            MINIMAL_MAIN_IR,
            [],
            opt_level=0,
            module_name="<cy-support>",
        )

    def test_link_support_into_module_skips_support_ir_when_native_runtime_symbols_exist(self):
        fake_lljit = types.SimpleNamespace(
            cy_support_runtime_symbols=mock.Mock(return_value={"cy_alloc": 1}),
            cy_support_runtime_info=mock.Mock(
                return_value=types.SimpleNamespace(
                    available=True,
                    sources=tuple(source for source in jit_backend._expected_cy_support_runtime_sources()),
                    source_count=len(jit_backend._expected_cy_support_runtime_sources()),
                    source_hash=jit_backend._expected_cy_support_runtime_source_hash(),
                    symbol_count=1,
                )
            ),
            link_ir_modules=mock.Mock(return_value="linked ir"),
            run_ir=mock.Mock(),
            probe_cy_eh_support=mock.Mock(),
        )
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            with mock.patch("cyc.support.load_lljit", return_value=fake_lljit):
                with mock.patch("cyc.support.collect_interface_abi_manifests", return_value=_fake_interface_abi()):
                    with mock.patch("cyc.support.assert_no_inline_primitive_calls"):
                        result = support.link_support_into_module(
                            MINIMAL_MAIN_IR,
                            opt_level=2,
                        )

        self.assertEqual(result, "linked ir")
        fake_lljit.link_ir_modules.assert_called_once_with(
            MINIMAL_MAIN_IR,
            [],
            opt_level=2,
            module_name="<cy-support>",
        )

    def test_link_support_into_module_requires_native_runtime_symbols_even_with_legacy_selector(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.cy_support_runtime_symbols.return_value = {}
        with mock.patch.dict("os.environ", {"CY_JIT_BACKEND": "legacy"}, clear=False):
            with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
                with mock.patch("cyc.support.load_lljit") as support_load_lljit:
                    with mock.patch("cyc.support.collect_interface_abi_manifests", return_value=_fake_interface_abi()):
                        with self.assertRaisesRegex(RuntimeError, "LLJIT backend unavailable during support linking"):
                            support.link_support_into_module(
                                MINIMAL_MAIN_IR,
                                opt_level=2,
                            )

        support_load_lljit.assert_not_called()
        fake_lljit.link_ir_modules.assert_not_called()

    def test_link_support_into_module_native_link_failure_has_no_support_ir_fallback(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.link_ir_modules.side_effect = RuntimeError("boom")
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            with mock.patch("cyc.support.load_lljit", return_value=fake_lljit):
                with mock.patch("cyc.support.collect_interface_abi_manifests", return_value=_fake_interface_abi()):
                    with self.assertRaisesRegex(RuntimeError, "native LLJIT IR linking failed"):
                        support.link_support_into_module(MINIMAL_MAIN_IR)

    def test_link_support_into_module_rejects_missing_native_runtime_symbol(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.cy_support_runtime_symbols.return_value = {"cy_alloc": 1}
        fake_lljit.link_ir_modules.return_value = """
declare i64 @cy_missing_runtime(i64)

define i64 @main() {
entry:
  %value = call i64 @cy_missing_runtime(i64 41)
  ret i64 %value
}
"""
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            with mock.patch("cyc.support.load_lljit", return_value=fake_lljit):
                with mock.patch("cyc.support.collect_interface_abi_manifests", return_value=_fake_interface_abi()):
                    with self.assertRaisesRegex(RuntimeError, "cy_missing_runtime"):
                        support.link_support_into_module(MINIMAL_MAIN_IR)

    def test_link_support_into_module_allows_non_cy_external_declaration(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.link_ir_modules.return_value = """
declare i64 @external_user_function(i64)

define i64 @main() {
entry:
  %value = call i64 @external_user_function(i64 41)
  ret i64 %value
}
"""
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            with mock.patch("cyc.support.load_lljit", return_value=fake_lljit):
                with mock.patch("cyc.support.collect_interface_abi_manifests", return_value=_fake_interface_abi()):
                    with mock.patch("cyc.support.assert_no_inline_primitive_calls"):
                        result = support.link_support_into_module(MINIMAL_MAIN_IR)

        self.assertIn("external_user_function", result)

    def test_link_support_into_module_allows_compiler_generated_cy_abi_declaration(self):
        fake_lljit = _fake_lljit_module()
        fake_lljit.cy_support_runtime_symbols.return_value = {
            "__cy_personality_v0": 1,
            "cy_alloc": 2,
        }
        fake_lljit.link_ir_modules.return_value = """
declare void @"__cy_type_object_constructor_box_A"(i64*, i8*, i64)
declare void @"__cy_type_object_result_drop_A"(i8*)
declare i32 @"__cy_personality_v0"(i32, i32, i64, i8*, i8*)

define i64 @main() personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0" {
entry:
  ret i64 0
}
"""
        with mock.patch("cyc.jit_backend.load_lljit", return_value=fake_lljit):
            with mock.patch("cyc.support.load_lljit", return_value=fake_lljit):
                with mock.patch("cyc.support.collect_interface_abi_manifests", return_value=_fake_interface_abi()):
                    with mock.patch("cyc.support.assert_no_inline_primitive_calls"):
                        result = support.link_support_into_module(MINIMAL_MAIN_IR)

        self.assertIn("__cy_type_object_constructor_box_A", result)

    def test_support_ir_cache_api_is_removed_from_runtime_module(self):
        self.assertFalse(hasattr(support, "ensure_support_ir"))

    def test_emit_object_can_route_to_native_backend(self):
        fake_lljit = types.SimpleNamespace(emit_object_file=mock.Mock())
        with tempfile.TemporaryDirectory() as tmp:
            object_path = Path(tmp) / "module.o"
            with mock.patch("cyc.support.load_lljit", return_value=fake_lljit):
                support.emit_object(MINIMAL_MAIN_IR, str(object_path), opt_level=2)

        fake_lljit.emit_object_file.assert_called_once_with(
            MINIMAL_MAIN_IR,
            str(object_path),
            opt_level=2,
            module_name="module.o",
        )

    def test_emit_object_native_failure_has_no_legacy_fallback(self):
        fake_lljit = types.SimpleNamespace(emit_object_file=mock.Mock(side_effect=RuntimeError("boom")))
        with tempfile.TemporaryDirectory() as tmp:
            object_path = Path(tmp) / "module.o"
            with mock.patch("cyc.support.load_lljit", return_value=fake_lljit):
                with self.assertRaisesRegex(RuntimeError, "native LLJIT object emission failed"):
                    support.emit_object(MINIMAL_MAIN_IR, str(object_path), opt_level=2)

    def test_removed_fallback_env_does_not_reenable_legacy_object_emission(self):
        fake_lljit = types.SimpleNamespace(emit_object_file=mock.Mock(side_effect=RuntimeError("boom")))
        with tempfile.TemporaryDirectory() as tmp:
            object_path = Path(tmp) / "module.o"
            with mock.patch.dict(
                "os.environ",
                {"CY_LLJIT_ALLOW_LEGACY_FALLBACK": "1"},
                clear=False,
            ):
                with mock.patch("cyc.support.load_lljit", return_value=fake_lljit):
                    with self.assertRaisesRegex(RuntimeError, "native LLJIT object emission failed"):
                        support.emit_object(MINIMAL_MAIN_IR, str(object_path), opt_level=2)

        self.assertFalse(object_path.exists())

    def test_link_exe_forbids_external_linker(self):
        profiler = types.SimpleNamespace(events=[], event=lambda name, **meta: profiler.events.append((name, meta)))
        with mock.patch("subprocess.run") as run:
            with mock.patch(
                "cyc.support.link_executable_in_process",
                side_effect=RuntimeError("requires in-process executable linking"),
            ) as link:
                with self.assertRaisesRegex(RuntimeError, "requires in-process executable linking"):
                    support.link_exe("module.o", "program", profiler=profiler)

        run.assert_not_called()
        link.assert_called_once_with(
            "module.o",
            "program",
            extra_sources=None,
            extra_objects=None,
            profiler=profiler,
        )

    def test_legacy_native_executable_cache_helpers_are_removed(self):
        self.assertFalse(hasattr(support, "native_eh_cache_exe_path"))
        self.assertFalse(hasattr(support, "native_build_cache_exe_path"))
        self.assertFalse(hasattr(support, "_build_cached_native_eh_executable"))

    def test_compile_to_exe_is_forbidden_until_in_process_linker_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = str(Path(tmp) / "main.cy")
            Path(source).write_text("def main() -> int64:\n    return 42\n", encoding="utf-8")
            with mock.patch(
                "cyc.support.require_in_process_linker",
                side_effect=RuntimeError("requires in-process executable linking"),
            ):
                with mock.patch("cyc.support.compile_file") as compile_file:
                    with mock.patch("cyc.support.link_support_into_module") as link_support:
                        with self.assertRaisesRegex(RuntimeError, "requires in-process executable linking"):
                            support.compile_to_exe(source, opt_level=2)

            compile_file.assert_not_called()
            link_support.assert_not_called()

    def test_compile_to_exe_propagates_native_object_failure_when_linker_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = str(Path(tmp) / "main.cy")
            Path(source).write_text("def main() -> int64:\n    return 42\n", encoding="utf-8")
            with mock.patch("cyc.support.compile_file", return_value=MINIMAL_MAIN_IR):
                with mock.patch("cyc.support.link_support_into_module", return_value=MINIMAL_MAIN_IR):
                    with mock.patch("cyc.support.emit_object", side_effect=RuntimeError("native LLJIT object emission failed")):
                        capability = types.SimpleNamespace(available=True)
                        with self.assertRaisesRegex(RuntimeError, "native LLJIT object emission failed"):
                            support.compile_to_exe(source, opt_level=2, linker_capability=capability)

    def test_removed_fallback_env_still_requires_in_process_linker(self):
        with mock.patch.dict(
            "os.environ",
            {"CY_LLJIT_BACKEND": "1", "CY_LLJIT_ALLOW_LEGACY_FALLBACK": "1"},
            clear=False,
        ):
            with mock.patch("platform.system", return_value="Darwin"):
                with mock.patch("subprocess.run") as run:
                    with self.assertRaisesRegex(RuntimeError, "in-process executable linking cannot compile C\\+\\+ source"):
                        support.link_exe("module.o", "program", extra_objects=["dep.o"], extra_sources=["runner.cpp"])

        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
