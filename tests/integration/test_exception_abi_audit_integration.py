import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.compiler import compile_file
from cyc.optimization import assert_no_inline_primitive_calls
from tools.audit_exception_abi_residuals import (
    audit_cy_file_exception_abi,
    format_cy_file_exception_abi_batch_summary,
)
from tools.compiler_runtime_optimization_gate import DEFAULT_CY_GLOBS


ROOT = Path(__file__).resolve().parents[2]


class ExceptionAbiAuditIntegrationTests(unittest.TestCase):
    SAMPLE_PATTERNS = DEFAULT_CY_GLOBS

    def _paths_for_pattern(self, pattern: str) -> list[Path]:
        return sorted(path for path in ROOT.glob(pattern) if path.is_file())

    def _assert_cy_glob_is_clean(self, pattern: str) -> None:
        paths = self._paths_for_pattern(pattern)
        self.assertGreater(len(paths), 0, pattern)

        audits = []
        failures = []
        for path in paths:
            try:
                audit = audit_cy_file_exception_abi(path, root=ROOT)
            except Exception as exc:
                failures.append(f"{path.relative_to(ROOT).as_posix()}: {str(exc).splitlines()[0]}")
                continue
            audits.append(audit)
            if audit.explicit_functions or audit.marker_functions:
                failures.append(format_cy_file_exception_abi_batch_summary([audit], root=ROOT))

        if failures:
            summary = format_cy_file_exception_abi_batch_summary(audits, root=ROOT) if audits else ""
            self.fail("\n".join(failures + ([summary] if summary else [])))

    def _assert_cy_glob_has_no_optimized_inline_primitive_residuals(self, pattern: str) -> None:
        paths = self._paths_for_pattern(pattern)
        self.assertGreater(len(paths), 0, pattern)

        compiled = {}
        failures = []
        for path in paths:
            try:
                compile_file(
                    str(path),
                    search_paths=[str(path.parent), str(ROOT)],
                    compiled=compiled,
                    opt_level=3,
                )
            except Exception as exc:
                failures.append(f"{path.relative_to(ROOT).as_posix()}: {str(exc).splitlines()[0]}")

        if failures:
            self.fail("\n".join(failures))

    def test_examples_compile_with_clean_exception_abi(self):
        self._assert_cy_glob_is_clean("examples/**/*.cy")

    def test_web_examples_compile_with_clean_exception_abi(self):
        self._assert_cy_glob_is_clean("web/examples/**/*.cy")

    def test_builtins_compile_with_clean_exception_abi(self):
        self._assert_cy_glob_is_clean("builtins/*.cy")

    def test_repository_root_cy_files_compile_with_clean_exception_abi(self):
        self._assert_cy_glob_is_clean("*.cy")

    def test_real_samples_have_no_optimized_inline_primitive_residuals(self):
        for pattern in self.SAMPLE_PATTERNS:
            with self.subTest(pattern=pattern):
                self._assert_cy_glob_has_no_optimized_inline_primitive_residuals(pattern)

    def test_imported_program_keeps_clean_exception_abi_and_inline_primitives(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            dep_path = tmp / "dep.cy"
            dep_path.write_text(
                textwrap.dedent(
                    """
                    def scale(x: int64) -> int64:
                        return (x + 1) * (x - 2)
                    """
                ).lstrip(),
                encoding="utf-8",
            )
            main_path = tmp / "case.cy"
            main_path.write_text(
                textwrap.dedent(
                    """
                    from dep import scale

                    def local(y: int64) -> int64:
                        return scale(y) + (y % 5)

                    def main() -> int64:
                        return local(8)
                    """
                ).lstrip(),
                encoding="utf-8",
            )
            search_paths = [tmpdir, str(ROOT)]

            audit = audit_cy_file_exception_abi(main_path, root=ROOT, search_paths=search_paths)
            ir_o3 = compile_file(str(main_path), search_paths=search_paths, compiled={}, opt_level=3)

        self.assertEqual(audit.explicit_functions, ())
        self.assertEqual(audit.marker_functions, ())
        assert_no_inline_primitive_calls(ir_o3, 3)


if __name__ == "__main__":
    unittest.main()
