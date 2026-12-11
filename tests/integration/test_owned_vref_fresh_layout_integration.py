"""Use target-platform true size and alignment for fresh owned results."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

_PADDED = "class Speaker:\n    @interface\n    def speak(self) -> int64: ...\nclass Dog:\n    flag: bool\n    n: int64\n    me: ref[Dog]\n    def __init__(self):\n        self.flag = True\n        self.n = 42\n        self.me = ref(self)\n    def speak(self) -> int64:\n        if self.flag and self.me == ref(self):\n            return self.n\n        return 7\ndef main() -> int64:\n    t: type[Speaker] = Dog\n    item = vref[Speaker](t())\n    return item.speak()\n"
_BOOL_ONLY = "class Speaker:\n    @interface\n    def speak(self) -> int64: ...\nclass Dog:\n    flag: bool\n    def __init__(self):\n        self.flag = True\n    def speak(self) -> int64:\n        if self.flag:\n            return 42\n        return 7\ndef main() -> int64:\n    t: type[Speaker] = Dog\n    return vref[Speaker](t()).speak()\n"


class OwnedVrefFreshLayoutTests(unittest.TestCase):
    """Compare concrete target layout against generated descriptors."""

    def test_target_size_and_alignment(self) -> None:
        for name, source, expected_size, expected_align in (
            ("padded", _PADDED, 24, 8),
            ("bool", _BOOL_ONLY, 1, 1),
        ):
            with self.subTest(case=name):
                _, ir = compile_source(source)
                match = re.search(
                    r"(?m)^@(?P<name>__cy_type_object_result_layout_\w+_fresh_v1) =", ir
                )
                self.assertIsNotNone(match)
                assert match is not None
                layout = match.group("name")
                ir = re.sub(
                    r"(?m)^define i64 @main\(", "define i64 @old_main(", ir, count=1
                )
                ir += f"""
define i64 @main() {{
 %s = getelementptr {{i64,i64,i64,i64,ptr}}, ptr @{layout}, i32 0, i32 2
 %a = getelementptr {{i64,i64,i64,i64,ptr}}, ptr @{layout}, i32 0, i32 3
 %size = load i64, ptr %s
 %align = load i64, ptr %a
 %ok_size = icmp eq i64 %size, {expected_size}
 %ok_align = icmp eq i64 %align, {expected_align}
 %ok = and i1 %ok_size, %ok_align
 %answer = select i1 %ok, i64 42, i64 0
 ret i64 %answer
}}
"""
                result = run_linked_main_result_isolated(
                    ir, module_name=f"layout_{name}"
                )
                self.assertEqual(result.returncode, 42, result.stderr)
                if not check_in_process_linker_capabilities().available:
                    self.skipTest("需要 native object linker")
                with tempfile.TemporaryDirectory() as tmp:
                    directory = Path(tmp)
                    obj, executable = directory / "main.o", directory / "program"
                    script = (
                        "import sys; from cyc.support import link_support_into_module, "
                        "emit_object, link_exe; "
                        "emit_object(link_support_into_module(sys.stdin.read()),sys.argv[1]); "
                        "link_exe(sys.argv[1],sys.argv[2])"
                    )
                    build = subprocess.run(
                        [sys.executable, "-c", script, str(obj), str(executable)],
                        input=ir,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(build.returncode, 0, build.stderr)
                    result = subprocess.run(
                        [str(executable)], capture_output=True, text=True, check=False
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
