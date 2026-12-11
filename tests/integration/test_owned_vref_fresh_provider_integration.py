"""Verify fresh capability binding across IR/object boundaries and backward compatibility with legacy callers."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from cyc.main_dependencies import dependency_source_artifacts
from cyc.main_models import LinkInputPaths
from cyc.support import emit_object, link_support_into_module
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_SOURCE = """
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Dog:
    me: ref[Dog]
    def __init__(self):
        self.me = ref(self)
    def speak(self) -> int64:
        if self.me == ref(self):
            return 42
        return 7
def main() -> int64:
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    return item.speak()
"""


def _caller_without_own_capability(ir: str) -> tuple[str, str]:
    """Simulate a caller that only knows the provider's legacy constructor symbol."""
    match = re.search(
        r"(?m)^define\s+[^@\n]*void\s+@(?P<name>__cy_type_object_constructor_box_\w+_fresh_v1)\(",
        ir,
    )
    if match is None:
        raise ValueError("missing fresh constructor")
    old = match.group("name").removesuffix("_fresh_v1")
    out = ir.replace("__cy_module_impl_", "__cy_module_caller_")
    for line in out.splitlines():
        if re.match(r'^@"?__cy_module_caller_owned_fresh_lookup_data"? =', line):
            out = out.replace(
                line,
                "@__cy_module_caller_owned_fresh_lookup_data = global [0 x ptr] zeroinitializer",
            )
        elif re.match(r'^@"?__cy_module_caller_owned_fresh_lookup"? =', line):
            out = out.replace(
                line, "@__cy_module_caller_owned_fresh_lookup = global ptr null"
            )
        elif re.match(r'^@"?__cy_module_caller_owned_fresh_count"? =', line):
            out = out.replace(
                line, "@__cy_module_caller_owned_fresh_count = global i64 0"
            )
        elif re.match(r'^@"?__cy_module_caller_owned_fresh_ctor_v1"? =', line):
            out = out.replace(
                line,
                "@__cy_module_caller_owned_fresh_ctor_v1 = constant [0 x {ptr,ptr,ptr,ptr}] zeroinitializer",
            )
        elif re.match(r'^@"?__cy_module_caller_owned_fresh_ctor_v1_count"? =', line):
            out = out.replace(
                line, "@__cy_module_caller_owned_fresh_ctor_v1_count = constant i64 0"
            )
    baseline = out
    pattern = rf"(?ms)^define\s+void\s+@{re.escape(old)}\([^\n]*\)\s*[^\n]*\{{.*?^\}}\n"
    out, count = re.subn(pattern, f"declare void @{old}(ptr, ptr, i64)\n", out)
    if count != 1:
        raise ValueError(f"cannot externalize {old}")
    out = re.sub(r'(?m)^@"?__cy_fresh_local_ctor_[^\n]+\n', "", out)
    lines: list[str] = []
    for line in out.splitlines():
        if line.startswith("@") and " = " in line and "__cy_module_caller_" not in line:
            line = re.sub(
                r" = (?:constant|global) ",
                lambda match: " = internal " + match.group(0).split(" = ")[1],
                line,
            )
        lines.append(line)
    return baseline, "\n".join(lines) + "\n"


class OwnedVrefFreshProviderTests(unittest.TestCase):
    """Provider table in a separate object supplies actual construction and destruction descriptors."""

    @unittest.skipUnless(sys.platform == "darwin", "需要 macOS 动态链接")
    def test_interposed_old_helper_does_not_select_provider_fresh_helper(self) -> None:
        clang = shutil.which("clang")
        if clang is None:
            self.skipTest("需要 clang 构造动态 interpose 测试库")
        if not check_in_process_linker_capabilities().available:
            self.skipTest("需要 native object linker")
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            source = directory / "impl.cy"
            _ = source.write_text(_SOURCE.lstrip(), encoding="utf-8")
            ir = compile_file(str(source), opt_level=2)
            _, caller = _caller_without_own_capability(ir)
            provider = dependency_source_artifacts(
                LinkInputPaths(dependency_source_paths=(str(source),)),
                opt_level=2,
                externalize_imports=True,
                qualify_public_functions=True,
            )
            main_ir = link_support_into_module(
                caller,
                interface_abi_materialization_ir_modules=list(
                    provider.interface_abi_irs
                ),
                opt_level=2,
            )
            old = re.search(
                r"(?m)^declare void @(?P<symbol>__cy_type_object_constructor_box_\w+_noargs)\(",
                caller,
            )
            self.assertIsNotNone(old)
            assert old is not None
            symbol = old.group("symbol")
            library = directory / "provider.dylib"
            build_provider = subprocess.run(
                [
                    clang,
                    "-dynamiclib",
                    provider.object_paths[0],
                    "-Wl,-undefined,dynamic_lookup",
                    f"-Wl,-install_name,{library}",
                    "-o",
                    str(library),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build_provider.returncode, 0, build_provider.stderr)
            interposer_source = directory / "interpose.c"
            _ = interposer_source.write_text(
                f"""#include <stdint.h>
extern void {symbol}(int64_t *, void *, int64_t);
static void replacement(int64_t *tag, void *data, int64_t index) {{
    *tag = index;
    *(void **)data = 0;
}}
__attribute__((used)) static const struct {{ const void *replacement; const void *original; }} entries[]
__attribute__((section("__DATA,__interpose"))) = {{ {{ (const void *)replacement, (const void *){symbol} }} }};
""",
                encoding="utf-8",
            )
            interposer = directory / "interpose.dylib"
            build_interposer = subprocess.run(
                [
                    clang,
                    "-dynamiclib",
                    str(interposer_source),
                    str(library),
                    "-o",
                    str(interposer),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build_interposer.returncode, 0, build_interposer.stderr)
            main_object = directory / "main.o"
            executable = directory / "program"
            emit_object(main_ir, str(main_object), opt_level=2)
            link_script = (
                "import sys; from cyc.support import link_exe; "
                "link_exe(sys.argv[1],sys.argv[2],extra_objects=[sys.argv[3]])"
            )
            link = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    link_script,
                    str(main_object),
                    str(executable),
                    str(library),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(link.returncode, 0, link.stderr)
            original = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(original.returncode, 42, original.stderr)
            env = os.environ.copy()
            env["DYLD_INSERT_LIBRARIES"] = str(interposer)
            interposed = subprocess.run(
                [str(executable)], env=env, capture_output=True, text=True, check=False
            )
            self.assertEqual(interposed.returncode, 7, interposed.stderr)

    def test_provider_entry_materializes_without_changing_old_caller(self) -> None:
        for level in (0, 2):
            with self.subTest(opt_level=level), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                source = directory / "impl.cy"
                _ = source.write_text(_SOURCE.lstrip(), encoding="utf-8")
                ir = compile_file(str(source), opt_level=level)
                baseline, caller = _caller_without_own_capability(ir)
                before = run_linked_main_result_isolated(
                    baseline, module_name=f"fallback_{level}"
                )
                self.assertEqual(before.returncode, 7, before.stderr)
                provider = dependency_source_artifacts(
                    LinkInputPaths(dependency_source_paths=(str(source),)),
                    opt_level=level,
                    externalize_imports=True,
                    qualify_public_functions=True,
                )
                sidecar = provider.interface_abi_irs[0]
                linked = link_support_into_module(
                    caller, dependency_ir_modules=[sidecar], opt_level=level
                )
                jit_script = (
                    "import sys; from cyc.lljit_loader import load_lljit; "
                    "print(load_lljit().run_ir(sys.stdin.read(), "
                    "module_name='provider', entry_symbol='main'))"
                )
                jit = subprocess.run(
                    [sys.executable, "-c", jit_script],
                    input=linked,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(jit.returncode, 0, jit.stderr)
                self.assertEqual(jit.stdout.strip(), "42")
                main_ir = link_support_into_module(
                    caller,
                    interface_abi_materialization_ir_modules=[sidecar],
                    opt_level=level,
                )
                if not check_in_process_linker_capabilities().available:
                    self.skipTest("需要 native object linker")
                main_object = directory / "main.o"
                executable = directory / "program"
                emit_object(main_ir, str(main_object), opt_level=level)
                script = (
                    "import sys; from cyc.support import link_exe; "
                    "link_exe(sys.argv[1],sys.argv[2],extra_objects=sys.argv[3:])"
                )
                build = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        script,
                        str(main_object),
                        str(executable),
                        *provider.object_paths,
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(build.returncode, 0, build.stderr)
                result = subprocess.run(
                    [str(executable)], capture_output=True, text=True, check=False
                )
                self.assertEqual(result.returncode, 42, result.stderr)
                legacy_sidecar = sidecar.replace(
                    "_owned_fresh_ctor_v1", "_disabled_fresh_ctor_v1"
                )
                self.assertNotEqual(legacy_sidecar, sidecar)
                legacy_linked = link_support_into_module(
                    caller, dependency_ir_modules=[legacy_sidecar], opt_level=level
                )
                legacy_jit = subprocess.run(
                    [sys.executable, "-c", jit_script],
                    input=legacy_linked,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(legacy_jit.returncode, 0, legacy_jit.stderr)
                self.assertEqual(legacy_jit.stdout.strip(), "7")
                legacy_main = link_support_into_module(
                    caller,
                    interface_abi_materialization_ir_modules=[legacy_sidecar],
                    opt_level=level,
                )
                legacy_object = directory / "legacy-main.o"
                legacy_executable = directory / "legacy-program"
                emit_object(legacy_main, str(legacy_object), opt_level=level)
                legacy_build = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        script,
                        str(legacy_object),
                        str(legacy_executable),
                        *provider.object_paths,
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(legacy_build.returncode, 0, legacy_build.stderr)
                legacy_result = subprocess.run(
                    [str(legacy_executable)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(legacy_result.returncode, 7, legacy_result.stderr)
