"""Verify reference difference uses the target ABI element stride."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


def test_padded_element_pointer_difference() -> None:
    _, ir = compile_source("""
        def main() -> int64:
            values: array[tuple[bool, int64], 3] = array[tuple[bool, int64], 3](
                [(True, 1), (False, 2), (True, 3)]
            )
            first: ref[tuple[bool, int64]] = ref(values[0])
            last: ref[tuple[bool, int64]] = ref(values[2])
            if last - first != 2 or first - last != -2 or first - first != 0:
                return 9
            return 42
    """)
    for level in (0, 2):
        result = run_linked_main_result_isolated(
            ir, module_name=f"padded_pointer_difference_o{level}", opt_level=level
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
