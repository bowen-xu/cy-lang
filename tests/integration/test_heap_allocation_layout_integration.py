"""Verify that heap class and array allocations use the true target-ABI allocation size."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


def _instrument_allocation(ir: str, llvm_type: str) -> str:
    """Replace the test program's allocator and inspect the byte count passed to the real allocator after execution."""
    definition = "define i64 @main()"
    call = "call ptr @cy_alloc("
    dealloc = "call void @cy_dealloc("
    assert ir.count(definition) == 1
    assert ir.count(call) == 1
    assert ir.count(dealloc) >= 1
    ir = ir.replace(definition, "define i64 @cy_original_main()", 1)
    ir = ir.replace(call, "call ptr @cy_record_alloc(", 1)
    ir = ir.replace(dealloc, "call void @cy_record_dealloc(")
    return (
        ir
        + f"""
@cy_test_alloc_size = internal global i64 0
@cy_test_dealloc_count = internal global i64 0

define internal ptr @cy_record_alloc(i64 %size, i64 %count) {{
  %bytes = mul i64 %size, %count
  store i64 %bytes, ptr @cy_test_alloc_size
  %expected = ptrtoint ptr getelementptr ({llvm_type}, ptr null, i64 1) to i64
  %enough = icmp uge i64 %bytes, %expected
  %safe_bytes = select i1 %enough, i64 %bytes, i64 %expected
  %result = call ptr @cy_alloc(i64 %safe_bytes, i64 1)
  ret ptr %result
}}

define internal void @cy_record_dealloc(ptr %pointer) {{
  %old_count = load i64, ptr @cy_test_dealloc_count
  %new_count = add i64 %old_count, 1
  store i64 %new_count, ptr @cy_test_dealloc_count
  call void @cy_dealloc(ptr %pointer)
  ret void
}}

define i64 @main() {{
  %result = call i64 @cy_original_main()
  %bytes = load i64, ptr @cy_test_alloc_size
  %ok_result = icmp eq i64 %result, 42
  %expected = ptrtoint ptr getelementptr ({llvm_type}, ptr null, i64 1) to i64
  %ok_size = icmp eq i64 %bytes, %expected
  %dealloc_count = load i64, ptr @cy_test_dealloc_count
  %ok_dealloc = icmp eq i64 %dealloc_count, 1
  %ok_value_and_size = and i1 %ok_result, %ok_size
  %ok = and i1 %ok_value_and_size, %ok_dealloc
  %answer = select i1 %ok, i64 42, i64 9
  ret i64 %answer
}}
"""
    )


def _assert_allocation(
    source: str, name: str, llvm_type: str, *, has_field_access: bool = True
) -> None:
    _, ir = compile_source(source)
    if has_field_access:
        # Use actual field or element GEP to confirm the oracle and source-generated storage types match.
        assert f"getelementptr {llvm_type}, ptr %" in ir
    instrumented = _instrument_allocation(ir, llvm_type)
    for opt_level in (0, 2):
        result = run_linked_main_result_isolated(
            instrumented, module_name=f"{name}_o{opt_level}", opt_level=opt_level
        )
        assert not result.stderr, result.stderr
        if not check_in_process_linker_capabilities().available:
            assert result.returncode == 42
            continue
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            executable = directory / "program"
            obj = directory / "program.o"
            ir_path = directory / "program.ll"
            _ = ir_path.write_text(instrumented, encoding="utf-8")
            script = """
import sys
from pathlib import Path
from cyc.support import emit_object, link_exe, link_support_into_module
opt_level = int(sys.argv[4])
linked = link_support_into_module(Path(sys.argv[1]).read_text(encoding="utf-8"), opt_level=opt_level)
emit_object(linked, sys.argv[2], opt_level=opt_level)
link_exe(sys.argv[2], sys.argv[3])
"""
            build = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    script,
                    str(ir_path),
                    str(obj),
                    str(executable),
                    str(opt_level),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            assert build.returncode == 0, build.stderr
            run = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            assert result.returncode == run.returncode == 42, (
                f"O{opt_level}: LLJIT={result.returncode}, native={run.returncode}: {run.stderr}"
            )


def test_padded_class_heap_allocation_uses_abi_size() -> None:
    _assert_allocation(
        """
        class Pair:
            flag: bool
            value: int64
            def __init__(self):
                self.flag = True
                self.value = 42
        def main() -> int64:
            pair: ref[Pair] = new Pair()
            result = pair().value
            del pair
            return result
        """,
        "padded_class_heap",
        "{ i1, i64 }",
    )


def test_padded_nested_array_heap_allocation_uses_abi_stride() -> None:
    _assert_allocation(
        """
        def main() -> int64:
            items: ref[array[tuple[bool, int64], 128]] = new array[tuple[bool, int64], 128]()
            i = 0
            while i < 128:
                items()[i] = (True, i + 1000)
                i = i + 1
            i = 0
            while i < 128:
                if items()[i][1] != i + 1000:
                    return 1
                i = i + 1
            del items
            return 42
        """,
        "padded_array_heap",
        "[128 x { i1, i64 }]",
    )


def test_raw_allocation_uses_target_element_stride() -> None:
    _assert_allocation(
        """
        class Pair:
            flag: bool
            value: int64
        def main() -> int64:
            values: ref[Pair] = alloc(Pair, 2)
            values[0].flag = True
            values[0].value = 42
            values[1].value = 21
            if values[1].value != 21:
                return 1
            result = values[0].value
            dealloc(values)
            return result
        """,
        "padded_raw_allocation",
        "[2 x { i1, i64 }]",
        has_field_access=False,
    )


def test_empty_class_heap_allocation_preserves_existing_representation() -> None:
    _assert_allocation(
        """
        class Empty:
            def __init__(self):
                pass
        def main() -> int64:
            item: ref[Empty] = new Empty()
            del item
            return 42
        """,
        "empty_class_heap",
        "{ i64 }",
        has_field_access=False,
    )


def test_heap_class_self_reference_uses_final_allocation() -> None:
    _assert_allocation(
        """
        class Pair:
            flag: bool
            value: int64
            address: ref[Pair]
            def __init__(self):
                self.flag = True
                self.value = 1
                self.address = ref(self)
        def main() -> int64:
            pair: ref[Pair] = new Pair()
            pair().value = 42
            result = pair().address().value
            del pair
            return result
        """,
        "padded_class_self_ref",
        "{ i1, i64, ptr }",
    )


def test_heap_constructor_exception_releases_allocation() -> None:
    _assert_allocation(
        """
        class Pair:
            flag: bool
            value: int64
            def __init__(self):
                self.flag = True
                self.value = 42
                raise ValueError("constructor")
        def main() -> int64:
            try:
                pair: ref[Pair] = new Pair()
            except ValueError:
                return 42
            return 9
        """,
        "padded_class_ctor_unwind",
        "{ i1, i64 }",
    )
