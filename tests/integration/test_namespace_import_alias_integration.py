"""Verify execution and compilation paths for namespace import aliases."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]


class NamespaceImportAliasIntegrationTests(unittest.TestCase):
    """Verify compatibility of aliased, unaliased, and cyclic imports with TypeFlow."""

    def test_alias_dotted_two_aliases_and_unaliased_in_lljit_and_typeflow(self) -> None:
        cases = (
            ("import dep as local\n", "local.value() * 2"),
            (
                "import dep as first\nimport dep as second\n",
                "first.value() + second.value()",
            ),
            ("import dep\n", "dep.value() * 2"),
            ("import pkg.math as local\n", "local.value() * 2"),
        )
        for imports, expression in cases:
            for gate in ("off", "audit"):
                with (
                    self.subTest(imports=imports, gate=gate),
                    tempfile.TemporaryDirectory() as tmp,
                ):
                    entry = _write_program(Path(tmp), imports, expression)
                    ir = compile_file(
                        str(entry),
                        search_paths=[tmp, str(_ROOT)],
                        compiled={},
                        typeflow_return_gate=gate,
                    )
                    result = run_linked_main_result_isolated(ir, module_name="alias")
                    self.assertEqual(result.returncode, 42, result.stderr)
                    self.assertFalse(result.stderr)

    def test_cyclic_alias_imports_in_lljit_and_typeflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _ = (directory / "a.cy").write_text(
                "import b as other\ndef value() -> int64:\n    return 21\n",
                encoding="utf-8",
            )
            _ = (directory / "b.cy").write_text(
                "import a as other\ndef value() -> int64:\n    return 0\n",
                encoding="utf-8",
            )
            entry = directory / "main.cy"
            _ = entry.write_text(
                "import a as root\ndef main() -> int64:\n    return root.value() * 2\n",
                encoding="utf-8",
            )
            for gate in ("off", "audit"):
                with self.subTest(gate=gate):
                    ir = compile_file(
                        str(entry),
                        search_paths=[tmp, str(_ROOT)],
                        compiled={},
                        typeflow_return_gate=gate,
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name="alias_cycle"
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
                    self.assertFalse(result.stderr)

    def test_cyclic_aliases_call_across_both_modules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _ = (directory / "a.cy").write_text(
                "import b as peer\n"
                + "def get() -> int64:\n    return 20\n"
                + "def value() -> int64:\n    return get() + peer.other()\n",
                encoding="utf-8",
            )
            _ = (directory / "b.cy").write_text(
                "import a as peer\ndef other() -> int64:\n    return peer.get() + 2\n",
                encoding="utf-8",
            )
            entry = directory / "main.cy"
            _ = entry.write_text(
                "import a as root\ndef main() -> int64:\n    return root.value()\n",
                encoding="utf-8",
            )
            ir = compile_file(str(entry), search_paths=[tmp, str(_ROOT)], compiled={})
            result = run_linked_main_result_isolated(
                ir, module_name="alias_cycle_calls"
            )
            self.assertEqual(result.returncode, 42, result.stderr)
            self.assertFalse(result.stderr)
            if not check_in_process_linker_capabilities().available:
                return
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
            native = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(native.returncode, 42, native.stderr)

    def test_same_module_aliases_link_separate_objects(self) -> None:
        if not check_in_process_linker_capabilities().available:
            self.skipTest("缺少项目支持的进程内链接能力")
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            entry = _write_program(
                directory,
                "import dep as first\nimport dep as second\n",
                "first.value() + second.value()",
            )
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

    def test_decorated_namespace_import_is_still_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            entry = _write_program(
                directory,
                "@overload\nimport dep as local\n",
                "0",
            )
            with self.assertRaises(ModuleLoadError) as error:
                _ = load_semantic_hir(
                    str(entry), search_paths=[tmp, str(_ROOT)], compiled={}
                )
            self.assertIn(
                "@overload import module does not import any functions",
                str(error.exception),
            )


def _write_program(directory: Path, imports: str, expression: str) -> Path:
    _ = (directory / "dep.cy").write_text(
        "def value() -> int64:\n    return 21\n", encoding="utf-8"
    )
    package = directory / "pkg"
    package.mkdir()
    _ = (package / "math.cy").write_text(
        "def value() -> int64:\n    return 21\n", encoding="utf-8"
    )
    entry = directory / "main.cy"
    _ = entry.write_text(
        imports + f"def main() -> int64:\n    return {expression}\n", encoding="utf-8"
    )
    return entry
