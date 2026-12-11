"""Verify destructor exports and same-name isolation for separate object result layouts."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_MAIN = "from dep import Speaker, choose\nfrom other import mark\ndef call(t: type[Speaker]) -> int64:\n    speaker = vref[Speaker](t(41))\n    return speaker.speak()\ndef main() -> int64:\n    return call(choose()) + mark()\n"
_DEP = "class Speaker(Protocol):\n    @interface\n    def speak(self) -> int64: ...\nclass Dog:\n    me: ref[Dog]\n    n: int64\n    def __init__(self, n: int64):\n        self.me = ref(self)\n        self.n = n\n    def speak(self) -> int64:\n        return self.n + 1\ndef choose() -> type[Speaker]:\n    t: type[Speaker] = Dog\n    return t\n"
_OTHER = "drops: int64 = 0\nclass Tool(Protocol):\n    @interface\n    def read(self) -> int64: ...\nclass Cat:\n    value: int64\n    def __init__(self):\n        self.value = 5\n    def __del__(self):\n        global drops\n        drops = drops + 1\n    def read(self) -> int64:\n        return self.value\ndef prepare() -> int64:\n    t: type[Tool] = Cat\n    item = vref[Tool](t())\n    return item.read()\ndef mark() -> int64:\n    value = prepare()\n    if value == 5 and drops == 1:\n        return 0\n    return 1\n"


class DependencyResultDropExportTests(unittest.TestCase):
    """Descriptors for independent multi-dependency objects must each have their own drop."""

    def test_result_layout_in_separate_dependency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for name, text in (("main", _MAIN), ("dep", _DEP), ("other", _OTHER)):
                _ = (directory / f"{name}.cy").write_text(text, encoding="utf-8")
            entry = directory / "main.cy"
            ir = compile_file(str(entry), search_paths=[str(directory), str(_ROOT)])
            result = run_linked_main_result_isolated(ir, module_name="dependency_drop")
            self.assertEqual(result.returncode, 42, result.stderr)
            if not check_in_process_linker_capabilities().available:
                self.skipTest("需要 native object linker")
            executable = directory / "program"
            build = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "build",
                    "--dependency-source-imports",
                    str(entry),
                    "-o",
                    str(executable),
                ],
                cwd=_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            result = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(result.returncode, 42, result.stderr)

    def test_materialized_drop_preserves_provider_identity(self) -> None:
        from cyc.support import emit_object, link_exe, link_support_into_module

        symbol = "__cy_type_object_result_drop_dep_Dog"
        dependency = f"""
@value = external global i64
@__cy_module_dep_interface_abi_manifest = constant {{i64, i64, i64, ptr, i64, ptr, i64, ptr}} {{i64 1, i64 1, i64 0, ptr null, i64 0, ptr null, i64 0, ptr null}}
@__cy_module_dep_type_object_result_layout_count = constant i64 1
@__cy_module_dep_type_object_result_layouts = constant [1 x ptr] [ptr @layout]
@layout = internal constant {{i64, i64, i64, i64, ptr}} {{i64 1, i64 123, i64 8, i64 8, ptr @{symbol}}}
define internal void @{symbol}(ptr %p) {{ store i64 1, ptr @value
 ret void }}
define void @__cy_dependency_drop_{"a" * 64}_000000000000007b(ptr %p) {{
 call void @{symbol}(ptr %p)
 ret void }}
"""
        main = f"""
@value = global i64 0
define void @{symbol}(ptr %p) {{ store i64 42, ptr @value
 ret void }}
define i64 @main() {{
 %desc_ptr = getelementptr [1 x ptr], ptr @__cy_type_object_result_layouts, i32 0, i32 0
 %desc = load ptr, ptr %desc_ptr
 %drop_ptr = getelementptr {{i64,i64,i64,i64,ptr}}, ptr %desc, i32 0, i32 4
 %drop = load ptr, ptr %drop_ptr
 call void %drop(ptr null)
 %n = load i64, ptr @value
 ret i64 %n
}}
"""
        for with_sidecar in (False, True):
            with self.subTest(with_sidecar=with_sidecar):
                linked = link_support_into_module(
                    main,
                    dependency_ir_modules=[dependency],
                    interface_abi_materialization_ir_modules=[dependency]
                    if with_sidecar
                    else [],
                )
                result = run_linked_main_result_isolated(
                    linked, module_name="drop_collision"
                )
                self.assertEqual(result.returncode, 1, result.stderr)
        if not check_in_process_linker_capabilities().available:
            self.skipTest("需要 native object linker")
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            main_object = directory / "main.o"
            dependency_object = directory / "dependency.o"
            executable = directory / "program"
            materialized = link_support_into_module(
                main, interface_abi_materialization_ir_modules=[dependency]
            )
            emit_object(materialized, str(main_object), opt_level=0)
            emit_object(dependency, str(dependency_object), opt_level=0)
            link_exe(
                str(main_object),
                str(executable),
                extra_objects=[str(dependency_object)],
            )
            result = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(result.returncode, 1, result.stderr)

    def test_optimized_sidecar_retains_provider_export(self) -> None:
        from cyc.support import link_support_into_module

        original = _sidecar_fixture("optimized", 7, legacy=False)
        optimizer = (
            "import sys,llvmlite.binding as b; "
            "b.initialize_native_target(); b.initialize_native_asmprinter(); "
            "m=b.parse_assembly(sys.stdin.read()); "
            "t=b.Target.from_default_triple().create_target_machine(); "
            "pb=b.create_pass_builder(t,b.PipelineTuningOptions(speed_level=2)); "
            "pm=pb.getModulePassManager(); pm.run(m,pb); print(m)"
        )
        optimized = subprocess.run(
            [sys.executable, "-c", optimizer],
            input=original,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(optimized.returncode, 0, optimized.stderr)
        main = """
@value = global i64 0
define i64 @main() {
 %entry = getelementptr [1 x ptr], ptr @__cy_type_object_result_layouts, i32 0, i32 0
 %layout = load ptr, ptr %entry
 %drop_ptr = getelementptr {i64,i64,i64,i64,ptr}, ptr %layout, i32 0, i32 4
 %drop = load ptr, ptr %drop_ptr
 call void %drop(ptr null)
 %n = load i64, ptr @value
 ret i64 %n
}
"""
        linked = link_support_into_module(
            main,
            dependency_ir_modules=[original],
            interface_abi_materialization_ir_modules=[optimized.stdout],
        )
        result = run_linked_main_result_isolated(linked, module_name="optimized_drop")
        self.assertEqual(result.returncode, 7, result.stderr)

    def test_conflicting_provider_aliases_fail_before_link(self) -> None:
        from cyc.support import link_support_into_module

        first = _sidecar_fixture("first", 1, legacy=False)
        second = _sidecar_fixture("second", 2, legacy=False)
        main = "define i64 @main() { ret i64 0 }\n"
        with self.assertRaisesRegex(
            ValueError, "ambiguous dependency result-drop providers"
        ):
            _ = link_support_into_module(
                main, interface_abi_materialization_ir_modules=[first, second]
            )
        main_with_layout = (
            _sidecar_fixture("main", 42, legacy=True).replace(
                "@value = external global i64", "@value = global i64 0"
            )
            + main
        )
        _ = link_support_into_module(
            main_with_layout, interface_abi_materialization_ir_modules=[first, second]
        )

    def test_duplicate_actual_layout_with_different_drop_is_rejected(self) -> None:
        from cyc.support import link_support_into_module

        dependency = _sidecar_fixture("duplicate", 1, legacy=False)
        dependency = dependency.replace(
            "@__cy_module_duplicate_type_object_result_layout_count = constant i64 1",
            "@__cy_module_duplicate_type_object_result_layout_count = constant i64 2",
        ).replace(
            "constant [1 x ptr] [ptr @layout_duplicate]",
            "constant [2 x ptr] [ptr @layout_duplicate, ptr @other_layout]",
        )
        dependency += """
@other_layout = internal constant {i64, i64, i64, i64, ptr} {i64 1, i64 123, i64 8, i64 8, ptr @other_drop}
declare void @other_drop(ptr)
"""
        with self.assertRaisesRegex(ValueError, "conflicting type-object result layout"):
            _ = link_support_into_module(
                "define i64 @main() { ret i64 0 }",
                interface_abi_materialization_ir_modules=[dependency],
            )

    def test_duplicate_signed_type_id_cannot_choose_wrong_provider(self) -> None:
        from cyc.support import link_support_into_module

        dependency = _sidecar_fixture("signed", 1, legacy=False).replace(
            "i64 123", "i64 -1"
        ).replace("000000000000007b", "ffffffffffffffff")
        dependency = dependency.replace(
            "@__cy_module_signed_type_object_result_layout_count = constant i64 1",
            "@__cy_module_signed_type_object_result_layout_count = constant i64 2",
        ).replace(
            "constant [1 x ptr] [ptr @layout_signed]",
            "constant [2 x ptr] [ptr @layout_signed, ptr @other_layout]",
        )
        dependency += """
@other_layout = internal constant {i64, i64, i64, i64, ptr} {i64 1, i64 18446744073709551615, i64 8, i64 8, ptr @__cy_type_object_result_drop_dep_Dog}
"""
        with self.assertRaisesRegex(ValueError, "conflicting signed representations"):
            _ = link_support_into_module(
                "define i64 @main() { ret i64 0 }",
                interface_abi_materialization_ir_modules=[dependency],
            )

    def test_internalized_provider_wrapper_is_not_externally_resolvable(self) -> None:
        from cyc.support import link_support_into_module

        main = """
@value = global i64 0
define void @__cy_type_object_result_drop_dep_Dog(ptr %p) {
 store i64 42, ptr @value
 ret void }
define i64 @main() {
 %entry = getelementptr [1 x ptr], ptr @__cy_type_object_result_layouts, i32 0, i32 0
 %layout = load ptr, ptr %entry
 %drop_ptr = getelementptr {i64,i64,i64,i64,ptr}, ptr %layout, i32 0, i32 4
 %drop = load ptr, ptr %drop_ptr
 call void %drop(ptr null)
 %n = load i64, ptr @value
 ret i64 %n
}
"""
        for linkage in ("internal", "private", "available_externally"):
            with self.subTest(linkage=linkage):
                dependency = _sidecar_fixture("hidden", 1, legacy=False).replace(
                    "define void @__cy_dependency_drop_",
                    f"define {linkage} void @__cy_dependency_drop_",
                )
                linked = link_support_into_module(main, dependency_ir_modules=[dependency])
                result = run_linked_main_result_isolated(linked, module_name="hidden_drop")
                self.assertEqual(result.returncode, 42, result.stderr)

    def test_third_party_legacy_provider_preserves_canonical_behavior(self) -> None:
        from cyc.support import link_support_into_module

        legacy = _sidecar_fixture("legacy", 42, legacy=True)
        additional = _sidecar_fixture("additional", 1, legacy=False)
        legacy_sidecar = legacy.replace(
            "define void @__cy_type_object_result_drop_dep_Dog(ptr %p) {\n"
            + " store i64 42, ptr @value\n ret void }",
            "declare void @__cy_type_object_result_drop_dep_Dog(ptr)",
        )
        self.assertNotEqual(legacy_sidecar, legacy)
        main = """
@value = global i64 0
define i64 @main() {
 %entry = getelementptr [1 x ptr], ptr @__cy_type_object_result_layouts, i32 0, i32 0
 %layout = load ptr, ptr %entry
 %drop_ptr = getelementptr {i64,i64,i64,i64,ptr}, ptr %layout, i32 0, i32 4
 %drop = load ptr, ptr %drop_ptr
 call void %drop(ptr null)
 %n = load i64, ptr @value
 ret i64 %n
}
"""
        linked = link_support_into_module(
            main,
            dependency_ir_modules=[legacy, additional],
            interface_abi_materialization_ir_modules=[legacy_sidecar, additional],
        )
        script = (
            "import sys; from cyc.lljit_loader import load_lljit; "
            "print(load_lljit().run_ir(sys.stdin.read(), "
            "module_name='legacy_drop', entry_symbol='main'))"
        )
        execution = subprocess.run(
            [sys.executable, "-c", script],
            input=linked,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(execution.returncode, 0, execution.stderr)
        self.assertEqual(execution.stdout.strip(), "42")
        if not check_in_process_linker_capabilities().available:
            self.skipTest("需要 native object linker")
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            paths = [
                directory / name for name in ("main.o", "legacy.o", "additional.o")
            ]
            materialized = link_support_into_module(
                main,
                interface_abi_materialization_ir_modules=[legacy_sidecar, additional],
            )
            executable = directory / "program"
            import json

            build_script = (
                "import json,sys; from cyc.support import emit_object,link_exe; "
                "v=json.load(sys.stdin); "
                "[emit_object(ir,path,opt_level=0) for ir,path in zip(v[0],v[1])]; "
                "link_exe(v[1][0],v[2],extra_objects=v[1][1:])"
            )
            build = subprocess.run(
                [sys.executable, "-c", build_script],
                input=json.dumps(
                    [
                        [materialized, legacy, additional],
                        [str(p) for p in paths],
                        str(executable),
                    ]
                ),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            result = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(result.returncode, 42, result.stderr)


def _sidecar_fixture(name: str, result: int, *, legacy: bool) -> str:
    import hashlib

    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()
    linkage = "" if legacy else "internal "
    alias = (
        ""
        if legacy
        else f"""
define void @__cy_dependency_drop_{digest}_000000000000007b(ptr %p) {{
 call void @__cy_type_object_result_drop_dep_Dog(ptr %p)
 ret void }}
"""
    )
    return f"""
@value = external global i64
@__cy_module_{name}_interface_abi_manifest = constant {{i64, i64, i64, ptr, i64, ptr, i64, ptr}} {{i64 1, i64 1, i64 0, ptr null, i64 0, ptr null, i64 0, ptr null}}
@__cy_module_{name}_type_object_result_layout_count = constant i64 1
@__cy_module_{name}_type_object_result_layouts = constant [1 x ptr] [ptr @layout_{name}]
@layout_{name} = internal constant {{i64, i64, i64, i64, ptr}} {{i64 1, i64 123, i64 8, i64 8, ptr @__cy_type_object_result_drop_dep_Dog}}
define {linkage}void @__cy_type_object_result_drop_dep_Dog(ptr %p) {{
 store i64 {result}, ptr @value
 ret void }}
{alias}
"""
