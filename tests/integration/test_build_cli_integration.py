import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from cyc import build_backend
from cyc.lljit_loader import load_lljit


ROOT = Path(__file__).resolve().parents[2]
CY = str(ROOT / "cy")


class BuildCLIIntegrationTests(unittest.TestCase):
    def _require_lljit(self):
        try:
            return load_lljit()
        except Exception as exc:
            self.skipTest(f"lljit native backend is unavailable: {exc}")

    def _write_source(self, tmp: str) -> Path:
        source = Path(tmp) / "main.cy"
        source.write_text(
            """
def main() -> int64:
    return 42
""".lstrip(),
            encoding="utf-8",
        )
        return source

    def _run_build(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        return subprocess.run(
            [CY, "build", *args],
            cwd=str(ROOT),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )

    def test_build_emit_object_writes_native_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self._write_source(tmp)
            output = Path(tmp) / "main.o"

            result = self._run_build("--emit", "object", str(source), "-o", str(output))

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Built:", result.stdout)
            self.assertTrue(output.exists())
            self.assertGreater(output.stat().st_size, 0)
            inspection = self._require_lljit().inspect_object_file(output)
            self.assertTrue(inspection.relocatable)
            self.assertTrue(any(symbol.name in {"main", "_main"} for symbol in inspection.symbols))

    def test_real_build_linker_capabilities_include_lld_probe_details(self):
        self._require_lljit()

        report = build_backend.check_in_process_linker_capabilities()

        self.assertIn("lld_config_found", report.details)
        self.assertIn("lld_headers_found", report.details)
        self.assertIn("lld_link_libraries_found", report.details)
        self.assertIn("lld_root", report.details)
        self.assertIsInstance(report.details["lld_headers_found"], bool)
        if report.available:
            self.assertEqual(report.missing, ())
        else:
            self.assertIn("in_process_lld", report.missing)

    def test_build_emit_static_archive_writes_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self._write_source(tmp)
            output = Path(tmp) / "libmain.a"

            result = self._run_build("--emit", "static-archive", str(source), "-o", str(output))

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Built:", result.stdout)
            self.assertTrue(output.exists())
            self.assertGreater(output.stat().st_size, 0)
            self.assertEqual(output.read_bytes()[:8], b"!<arch>\n")

    def test_build_emit_executable_uses_in_process_linker_or_fails_without_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self._write_source(tmp)
            output = Path(tmp) / "main"
            capability = build_backend.check_in_process_linker_capabilities()

            result = self._run_build("--emit", "executable", str(source), "-o", str(output))

            if capability.available:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Built:", result.stdout)
                self.assertTrue(output.exists())
            else:
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(output.exists())
                self.assertIn("requires in-process executable linking", result.stderr)
                self.assertIn("external clang++/c++ linking is disabled", result.stderr)
                self.assertIn("lld_config_found=false", result.stderr)
                self.assertIn("lld_link_libraries_found=false", result.stderr)

    def test_build_emit_shared_library_uses_in_process_linker_or_fails_without_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self._write_source(tmp)
            output = Path(tmp) / "libmain.dylib"
            capability = build_backend.check_in_process_shared_library_linker_capabilities()

            result = self._run_build("--emit", "shared-library", str(source), "-o", str(output))

            if capability.available:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Built:", result.stdout)
                self.assertTrue(output.exists())
            else:
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(output.exists())
                self.assertIn("requires in-process shared-library linking", result.stderr)
                self.assertIn("external clang++/c++ linking is disabled", result.stderr)
                self.assertIn("lld_config_found=false", result.stderr)
                self.assertIn("lld_link_libraries_found=false", result.stderr)


if __name__ == "__main__":
    unittest.main()
