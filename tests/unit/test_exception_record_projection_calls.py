"""Unit tests for zero-cost ExceptionRecord projection call use-kind analysis."""

from __future__ import annotations

import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.compiler import CompileError, compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_value

_REPO_ROOT = str(Path(__file__).resolve().parents[2])


def _compile_source(source: str) -> str:
    with tempfile.TemporaryDirectory() as tmpdir:
        source_path = Path(tmpdir) / "case.cy"
        _ = source_path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        return compile_file(
            str(source_path),
            search_paths=[tmpdir, _REPO_ROOT],
            compiled={},
            opt_level=0,
        )


class ExceptionRecordProjectionCallsUnitTests(unittest.TestCase):
    """Verify stdlib projection calls on ExceptionRecord views preserve zero-cost EH."""

    def test_record_message_len_across_identity_and_container_helpers_uses_zero_cost(
        self,
    ) -> None:
        ir_text = _compile_source("""
            def identity(e: ExceptionRecord) -> ExceptionRecord:
                return e

            def read_record(e: ExceptionRecord) -> int64:
                return len(e.message)

            def read_container(records: list[ExceptionRecord]) -> int64:
                return len(records[0].message)

            def handle() -> int64:
                try:
                    raise ValueError("boom")
                except Exception as err:
                    e = identity(err)
                    records = [e]
                    return (
                        len(e.message)
                        + read_record(e)
                        + read_container(records)
                    )
                return 0

            def main() -> int64:
                return handle()
        """)
        self.assertNotIn("__cy_legacy_exc_state", ir_text)
        result = run_linked_main_value(
            ir_text,
            module_name="exception_record_projection_calls",
            opt_level=0,
        )
        self.assertEqual(result, 12)

    def test_type_guarded_payload_cast_with_message_len_uses_zero_cost(self) -> None:
        ir_text = _compile_source("""
            class ErrA(Exception):
                code: int64

                def __init__(self, code: int64):
                    self.code = code

            def read_guarded(e: ExceptionRecord) -> int64:
                return len(e.message) + ref[ErrA].unsafe_cast(e.payload).code

            def handle() -> int64:
                try:
                    raise ErrA(38)
                except Exception as e:
                    if isinstance(e, ErrA):
                        return read_guarded(e) + len("abcd")
                    return 0
                return 0

            def main() -> int64:
                return handle()
        """)
        self.assertNotIn("__cy_legacy_exc_state", ir_text)
        result = run_linked_main_value(
            ir_text,
            module_name="exception_record_guarded_projection",
            opt_level=0,
        )
        self.assertEqual(result, 42)

    def test_unguarded_payload_unsafe_cast_from_catch_all_is_still_rejected(
        self,
    ) -> None:
        with self.assertRaisesRegex(
            CompileError,
            "unsupported ExceptionRecord payload access",
        ):
            _ = _compile_source("""
                class ErrA(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                class ErrB(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                def fail_any(flag: bool) -> int64:
                    if flag:
                        raise ErrA(7)
                    raise ErrB(9)
                    return 0

                def read_unguarded(e: ExceptionRecord) -> int64:
                    p = ref[ErrA].unsafe_cast(e.payload)
                    return len(e.message) + p().code

                def run(flag: bool) -> int64:
                    try:
                        fail_any(flag)
                    except Exception as e:
                        copy = e
                        items = {1: copy}
                        return read_unguarded(items[1])
                    return 0

                def main() -> int64:
                    return run(True)
            """)


if __name__ == "__main__":
    _ = unittest.main()
