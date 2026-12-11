"""Verify that closure environments and their copies are sized according to the target ABI."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


def test_closure_environment_creation_and_copy_use_target_layout() -> None:
    _, ir = compile_source("""
        def make() -> callable[[], int64]:
            flag = True
            number = 42
            def read() -> int64:
                if flag:
                    return number
                return 9
            return read
        def main() -> int64:
            first = make()
            second = first
            if first() != 42 or second() != 42:
                return 9
            return 42
    """)
    assert "getelementptr { ptr, ptr, i1, i64 }" in ir
    definition = "define i64 @main()"
    allocation = "call ptr @cy_alloc("
    assert ir.count(definition) == 1
    assert ir.count(allocation) == 2
    ir = ir.replace(definition, "define i64 @cy_original_main()", 1)
    ir = ir.replace(allocation, "call ptr @cy_test_alloc(")
    ir += """
@cy_test_layout_ok = internal global i1 true
@cy_test_alloc_count = internal global i64 0
define internal ptr @cy_test_alloc(i64 %size, i64 %count) {
  %expected = ptrtoint ptr getelementptr ({ ptr, ptr, i1, i64 }, ptr null, i64 1) to i64
  %size_ok = icmp eq i64 %size, %expected
  %count_ok = icmp eq i64 %count, 8
  %ok = and i1 %size_ok, %count_ok
  %old_ok = load i1, ptr @cy_test_layout_ok
  %all_ok = and i1 %old_ok, %ok
  store i1 %all_ok, ptr @cy_test_layout_ok
  %old_count = load i64, ptr @cy_test_alloc_count
  %new_count = add i64 %old_count, 1
  store i64 %new_count, ptr @cy_test_alloc_count
  %large_enough = icmp uge i64 %size, %expected
  %safe_size = select i1 %large_enough, i64 %size, i64 %expected
  %allocation = call ptr @cy_alloc(i64 %safe_size, i64 %count)
  ret ptr %allocation
}
define i64 @main() {
  %result = call i64 @cy_original_main()
  %layout_ok = load i1, ptr @cy_test_layout_ok
  %count = load i64, ptr @cy_test_alloc_count
  %copied = icmp uge i64 %count, 2
  %value_ok = icmp eq i64 %result, 42
  %layout_and_copy_ok = and i1 %layout_ok, %copied
  %ok = and i1 %layout_and_copy_ok, %value_ok
  %answer = select i1 %ok, i64 42, i64 9
  ret i64 %answer
}
"""
    for level in (0, 2):
        result = run_linked_main_result_isolated(
            ir, module_name=f"closure_target_layout_o{level}", opt_level=level
        )
        assert result.returncode == 42, result.stderr
        if not check_in_process_linker_capabilities().available:
            continue
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            ir_path = directory / "program.ll"
            object_path = directory / "program.o"
            executable = directory / "program"
            _ = ir_path.write_text(ir, encoding="utf-8")
            script = """
import sys
from pathlib import Path
from cyc.support import emit_object, link_exe, link_support_into_module
level = int(sys.argv[4])
linked = link_support_into_module(Path(sys.argv[1]).read_text(encoding='utf-8'), opt_level=level)
emit_object(linked, sys.argv[2], opt_level=level)
link_exe(sys.argv[2], sys.argv[3])
"""
            build = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    script,
                    str(ir_path),
                    str(object_path),
                    str(executable),
                    str(level),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            assert build.returncode == 0, build.stderr
            native = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            assert native.returncode == 42, native.stderr
