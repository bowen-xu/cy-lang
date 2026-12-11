"""Verify that exceptions thrown during dynamic owned result destruction are swallowed via Python unraisable semantics while outer scope cleanup completes."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class OwnedVrefCleanupUnwindIntegrationTests(unittest.TestCase):
    """Report unraisable to stderr on dynamic destructor failure, clean up prior owners in LIFO order, and preserve the normal return value."""

    def test_destructor_exception_cleans_previous_dynamic_owner(self) -> None:
        _, ir = compile_source("""
            destroyed: int64 = 0
            class Speaker:
                @interface
                def speak(self) -> int64: ...
            class First:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + 1
                def speak(self) -> int64:
                    return 1
            class Last:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + 2
                    raise ValueError("drop")
                def speak(self) -> int64:
                    return 2
            def exercise():
                first_type: type[Speaker] = First
                last_type: type[Speaker] = Last
                first = vref[Speaker](first_type())
                last = vref[Speaker](last_type())
            def main() -> int64:
                try:
                    exercise()
                except ValueError:
                    return 99
                return destroyed
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="owned_vref_multiple_cleanup"
        )
        self.assertEqual(
            result.stderr, "Exception ignored in: Last.__del__\nValueError: drop\n"
        )
        self.assertEqual(result.returncode, 21)

    def test_destructor_exception_does_not_enter_enclosing_local_handler(self) -> None:
        _, ir = compile_source("""
            destroyed: int64 = 0
            class Speaker:
                @interface
                def speak(self) -> int64: ...
            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
            class Dog:
                def __init__(self):
                    pass
                def __del__(self):
                    raise ValueError("drop")
                def speak(self) -> int64:
                    return 42
            def exercise() -> int64:
                try:
                    guard = Guard()
                    t: type[Speaker] = Dog
                    item = vref[Speaker](t())
                    result = item.speak()
                    return result
                except ValueError:
                    return 99
            def main() -> int64:
                value = exercise()
                if value == 42:
                    return 10 + destroyed
                return value
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="owned_vref_local_catch"
        )
        self.assertEqual(
            result.stderr, "Exception ignored in: Dog.__del__\nValueError: drop\n"
        )
        self.assertEqual(result.returncode, 11)

    def test_destructor_exception_unwinds_earlier_locals(self) -> None:
        source = """
            destroyed: int64 = 0
            class Speaker:
                @interface
                def speak(self) -> int64: ...
            class Guard:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + self.value
            class Dog:
                def __init__(self):
                    pass
                def __del__(self):
                    raise ValueError("drop")
                def speak(self) -> int64:
                    return 42
            def exercise() -> int64:
                first = Guard(1)
                second = Guard(2)
                t: type[Speaker] = Dog
                item = vref[Speaker](t())
                return item.speak()
            def main() -> int64:
                try:
                    value = exercise()
                    if value == 42:
                        return 100 + destroyed
                    return value
                except ValueError:
                    return 99
        """
        expected_stderr = "Exception ignored in: Dog.__del__\nValueError: drop\n"
        _, ir = compile_source(source)
        result = run_linked_main_result_isolated(ir, module_name="owned_vref_unwind")
        self.assertEqual(result.stderr, expected_stderr)
        self.assertEqual(result.returncode, 121)
        if not check_in_process_linker_capabilities().available:
            self.skipTest("需要进程内链接器构建原生可执行文件")
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            source_path = directory / "main.cy"
            _ = source_path.write_text(
                textwrap.dedent(source).lstrip(), encoding="utf-8"
            )
            executable = directory / "program"
            build = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "build",
                    str(source_path),
                    "-o",
                    str(executable),
                ],
                cwd=Path(__file__).resolve().parents[2],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            result = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(result.stderr, expected_stderr)
            self.assertEqual(result.returncode, 121, result.stderr)
