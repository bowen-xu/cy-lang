"""Unit tests for the compiler-side input report consumed by the build driver."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from cyc.compilation_inputs import (
    CompilationInputs,
    FileDigest,
    file_sha256,
    source_text_sha256,
)
from cyc.compiler import compile_file
from cyc.hir.modules import load_semantic_hir


class CompilationInputsRecordingTests(unittest.TestCase):
    def test_record_file_dedupes_by_absolute_path(self) -> None:
        inputs = CompilationInputs()
        digest = "a" * 64

        inputs.record_file("src/main.cy", digest, is_source_text=True)
        inputs.record_file(os.path.abspath("src/main.cy"), digest, is_source_text=True)

        self.assertEqual(list(inputs.files), [os.path.abspath("src/main.cy")])
        self.assertEqual(
            inputs.files[os.path.abspath("src/main.cy")],
            FileDigest(sha256=digest, is_source_text=True),
        )
        self.assertTrue(inputs.is_complete)

    def test_record_file_with_conflicting_digest_marks_report_incomplete(self) -> None:
        inputs = CompilationInputs()

        inputs.record_file("main.cy", "1" * 64)
        inputs.record_file("main.cy", "2" * 64)

        self.assertFalse(inputs.is_complete)
        self.assertEqual(inputs.files[os.path.abspath("main.cy")].sha256, "1" * 64)
        self.assertEqual(len(inputs.incomplete_reasons), 1)

    def test_record_import_dedupes_identical_resolutions(self) -> None:
        inputs = CompilationInputs()

        inputs.record_import("helper", ["lib", "."], "lib/helper.cy")
        inputs.record_import(
            "helper", [os.path.abspath("lib"), os.path.abspath(".")], "lib/helper.cy"
        )
        inputs.record_import("other", ["lib"], "lib/other.cy")

        self.assertEqual(
            [resolution.module for resolution in inputs.imports], ["helper", "other"]
        )
        helper = inputs.imports[0]
        self.assertEqual(
            helper.search_paths,
            (os.path.abspath("lib"), os.path.abspath(".")),
        )
        self.assertEqual(helper.resolved_path, os.path.abspath("lib/helper.cy"))

    def test_merge_absorbs_files_imports_and_incomplete_reasons(self) -> None:
        first = CompilationInputs()
        first.record_file("main.cy", "1" * 64, is_source_text=True)
        second = CompilationInputs()
        second.record_file("helper.cy", "2" * 64, is_source_text=True)
        second.record_import("helper", ["lib"], "lib/helper.cy")
        second.mark_incomplete("reason")

        first.merge(second)

        self.assertEqual(
            sorted(os.path.basename(path) for path in first.files),
            ["helper.cy", "main.cy"],
        )
        self.assertEqual(len(first.imports), 1)
        self.assertEqual(first.incomplete_reasons, ["reason"])

    def test_json_round_trip_preserves_every_record(self) -> None:
        inputs = CompilationInputs()
        inputs.record_file("main.cy", "1" * 64, is_source_text=True)
        inputs.record_file("lib.a", "2" * 64)
        inputs.record_import("helper", ["lib", "."], "lib/helper.cy")
        inputs.mark_incomplete("reason")

        restored = CompilationInputs.from_json(inputs.to_json())

        self.assertEqual(restored.files, inputs.files)
        self.assertEqual(restored.imports, inputs.imports)
        self.assertEqual(restored.incomplete_reasons, inputs.incomplete_reasons)

    def test_from_json_rejects_malformed_payloads(self) -> None:
        malformed: list[object] = [
            "not an object",
            {"files": "x", "imports": [], "incomplete": []},
            {
                "files": [{"path": 1, "sha256": "x", "kind": "raw-bytes"}],
                "imports": [],
                "incomplete": [],
            },
            {
                "files": [{"path": "a", "sha256": "x", "kind": "unknown"}],
                "imports": [],
                "incomplete": [],
            },
            {
                "files": [],
                "imports": [{"module": "m", "search_paths": [1], "resolved": "p"}],
                "incomplete": [],
            },
        ]

        for payload in malformed:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                _ = CompilationInputs.from_json(payload)


class FileDigestTests(unittest.TestCase):
    def test_source_text_digest_ignores_line_ending_differences(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            unix_path = Path(tmp, "unix.cy")
            windows_path = Path(tmp, "windows.cy")
            _ = unix_path.write_bytes(b"def main() -> int64:\n    return 0\n")
            _ = windows_path.write_bytes(b"def main() -> int64:\r\n    return 0\r\n")

            self.assertEqual(
                source_text_sha256(str(unix_path)),
                source_text_sha256(str(windows_path)),
            )
            self.assertNotEqual(
                file_sha256(str(unix_path)),
                file_sha256(str(windows_path)),
            )

    def test_digests_of_missing_files_are_none(self) -> None:
        self.assertIsNone(file_sha256("/nonexistent/cy-input.cy"))
        self.assertIsNone(source_text_sha256("/nonexistent/cy-input.cy"))

    def test_source_text_digest_of_undecodable_file_is_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "broken.cy")
            _ = path.write_bytes(b"\xff\xfe\xfa")

            self.assertIsNotNone(file_sha256(str(path)))
            self.assertIsNone(source_text_sha256(str(path)))


class CompilationInputsCompileTests(unittest.TestCase):
    def test_compile_file_reports_entry_imported_module_and_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _ = Path(tmp, "helper.cy").write_text(
                "def double(x: int64) -> int64:\n    return x * 2\n", encoding="utf-8"
            )
            entry = Path(tmp, "main.cy")
            _ = entry.write_text(
                "import helper\n\n\ndef main() -> int64:\n    return helper.double(21)\n",
                encoding="utf-8",
            )
            inputs = CompilationInputs()

            _ = compile_file(str(entry), input_sink=inputs, load_std_prelude=False)

            self.assertTrue(inputs.is_complete)
            self.assertEqual(
                sorted(os.path.basename(path) for path in inputs.files),
                ["helper.cy", "main.cy"],
            )
            self.assertTrue(
                all(digest.is_source_text for digest in inputs.files.values())
            )
            self.assertEqual(
                inputs.files[str(entry)],
                FileDigest(
                    sha256=source_text_sha256(str(entry)) or "missing",
                    is_source_text=True,
                ),
            )
            self.assertEqual(
                [resolution.module for resolution in inputs.imports], ["helper"]
            )
            self.assertEqual(
                inputs.imports[0].resolved_path, str(Path(tmp, "helper.cy"))
            )

    def test_source_overrides_make_the_report_incomplete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp, "main.cy")
            _ = entry.write_text(
                "def main() -> int64:\n    return 0\n", encoding="utf-8"
            )
            inputs = CompilationInputs()

            _ = load_semantic_hir(
                str(entry),
                input_sink=inputs,
                load_std_prelude=False,
                source_overrides={str(entry): "def main() -> int64:\n    return 1\n"},
            )

            # An in-memory override is not a file on disk, so nothing is recorded and
            # the driver must treat the target as not cacheable.
            self.assertEqual(inputs.files, {})
            self.assertFalse(inputs.is_complete)


if __name__ == "__main__":
    unittest.main()
