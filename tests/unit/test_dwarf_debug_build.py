"""验证 ``cy build -g`` 的 DWARF 元数据、侧车清单与真实 LLDB 断点栈帧还原。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import cast

from cyc.compiler import compile_file, compile_file_with_debug_manifest
from cyc.main_options import parse_common_args
from cyc.support import compile_to_exe

__all__: list[str] = ["DwarfDebugBuildTests"]

_DEMO_CY_SOURCE = """\
class Point:
    x: int64
    y: int64

    def __init__(self, x: int64, y: int64) -> None:
        self.x = x
        self.y = y

    def shifted(self, dx: int64) -> int64:
        nx: int64 = self.x + dx
        return nx


def inspect_values(seed: int64) -> int64:
    label: str = "hello-cy"
    nums: list[int64] = [seed, seed + 1]
    choice: int64 | str = seed + 10
    pt = Point(seed, seed * 2)
    moved = pt.shifted(5)
    return moved + len(nums) + len(label)


def main() -> int64:
    total = inspect_values(7)
    if total == 22:
        return 0
    return 1
"""


def _find_lldb() -> str | None:
    for candidate in ("/opt/homebrew/opt/llvm/bin/lldb", shutil.which("lldb")):
        if candidate and os.path.exists(candidate):
            return candidate
    return None


class DwarfDebugBuildTests(unittest.TestCase):
    """覆盖默认零开销门禁、DWARF IR、``.cy-debug.json`` 与 LLDB 实机断点验证。"""

    def test_parse_common_args_handles_debug_flag(self) -> None:
        """``-g`` 与 ``--debug`` 应打开 debug_info 并默认保持 ``-O0``。"""

        rest, opts = parse_common_args(["-g", "sample.cy"])
        self.assertEqual(rest, ["sample.cy"])
        self.assertTrue(opts.debug_info)
        self.assertEqual(opts.opt_level, 0)

        _, explicit_opts = parse_common_args(["--debug", "-O1", "sample.cy"])
        self.assertTrue(explicit_opts.debug_info)
        self.assertEqual(explicit_opts.opt_level, 1)

    def test_default_compile_emits_zero_debug_metadata(self) -> None:
        """非 ``-g`` 默认编译不得在 IR 中引入任何 ``!dbg`` 或 ``!DICompileUnit``。"""

        with tempfile.TemporaryDirectory() as tmpdir:
            source_file = Path(tmpdir) / "plain.cy"
            _ = source_file.write_text(_DEMO_CY_SOURCE, encoding="utf-8")
            plain_ir = compile_file(str(source_file), opt_level=0)

        self.assertNotIn("!llvm.dbg.cu", plain_ir)
        self.assertNotIn("!DICompileUnit", plain_ir)
        self.assertNotIn("!DISubprogram", plain_ir)

    def test_debug_compile_emits_dwarf_and_manifest_and_hits_lldb_breakpoint(
        self,
    ) -> None:
        """``-g`` 构建应生成有效 DWARF、持久 ``.o``、侧车清单，并在 LLDB 命中源码行断点。"""

        with tempfile.TemporaryDirectory() as tmpdir:
            source_file = Path(tmpdir) / "demo_debug.cy"
            exe_file = Path(tmpdir) / "demo_debug"
            _ = source_file.write_text(_DEMO_CY_SOURCE, encoding="utf-8")

            debug_ir, manifest = compile_file_with_debug_manifest(
                str(source_file),
                opt_level=0,
            )
            self.assertIn("!llvm.dbg.cu", debug_ir)
            self.assertIn("!DICompileUnit", debug_ir)
            self.assertIn("!DISubprogram", debug_ir)
            self.assertIn("!DILocalVariable", debug_ir)

            manifest_dict = manifest.to_json_dict()
            classes = cast(dict[str, object], manifest_dict["classes"])
            self.assertIn("Point", classes)
            variants = cast(dict[str, object], manifest_dict["variants"])
            self.assertIn("int64 | str", variants)
            exceptions = cast(dict[str, str], manifest_dict["exceptions"])
            self.assertIn("ValueError", exceptions.values())

            functions = cast(dict[str, dict[str, object]], manifest_dict["functions"])
            display_names = {
                cast(str, item["display_name"]): item for item in functions.values()
            }
            self.assertIn("Point.shifted", display_names)
            self.assertIn("inspect_values", display_names)
            shifted_locals = cast(
                dict[str, str], display_names["Point.shifted"]["locals"]
            )
            self.assertEqual(shifted_locals.get("self"), "Point")
            self.assertEqual(shifted_locals.get("dx"), "int64")
            self.assertEqual(shifted_locals.get("nx"), "int64")
            inspect_locals = cast(
                dict[str, str], display_names["inspect_values"]["locals"]
            )
            self.assertEqual(inspect_locals.get("label"), "str")
            self.assertEqual(inspect_locals.get("nums"), "list[int64]")
            self.assertEqual(inspect_locals.get("choice"), "variant[int64, str]")
            self.assertEqual(inspect_locals.get("pt"), "Point")

            built_exe = compile_to_exe(
                str(source_file),
                str(exe_file),
                main_ir=debug_ir,
                debug_info=True,
                debug_manifest=manifest,
            )
            self.assertTrue(os.path.exists(built_exe))
            persistent_obj = Path(tmpdir) / ".cy-debug" / "demo_debug.o"
            sidecar_json = Path(f"{built_exe}.cy-debug.json")
            self.assertTrue(persistent_obj.exists())
            self.assertTrue(sidecar_json.exists())

            loaded_sidecar = cast(
                dict[str, object],
                json.loads(sidecar_json.read_text(encoding="utf-8")),
            )
            self.assertIn(
                str(persistent_obj.resolve()),
                [str(Path(p).resolve()) for p in cast(list[str], loaded_sidecar["object_paths"])],
            )

            run_proc = subprocess.run(
                [built_exe],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(run_proc.returncode, 0)

            lldb_bin = _find_lldb()
            if lldb_bin is not None:
                # 第一阶段：无需 ptrace 附加，直接验证 Mach-O OSO 与 DWARF 行号表/变量表解析。
                static_proc = subprocess.run(
                    [
                        lldb_bin,
                        "--no-lldbinit",
                        "--batch",
                        "-o",
                        "breakpoint set --file demo_debug.cy --line 11",
                        "-o",
                        "breakpoint set --file demo_debug.cy --line 20",
                        "-o",
                        "image lookup -vn Point__shifted",
                        built_exe,
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                static_out = static_proc.stdout + "\n" + static_proc.stderr
                self.assertEqual(static_proc.returncode, 0, msg=static_out)
                self.assertIn("demo_debug.cy:11", static_out)
                self.assertIn("demo_debug.cy:20", static_out)
                self.assertIn('Variable: id = ', static_out)
                self.assertIn('name = "nx"', static_out)

                # 第二阶段：在允许 ptrace 的环境下实机拉起进程并读取栈帧局部变量。
                lldb_proc = subprocess.run(
                    [
                        lldb_bin,
                        "--no-lldbinit",
                        "--batch",
                        "-o",
                        "breakpoint set --file demo_debug.cy --line 11",
                        "-o",
                        "breakpoint set --file demo_debug.cy --line 20",
                        "-o",
                        "run",
                        "-o",
                        "frame variable",
                        "-o",
                        "continue",
                        "-o",
                        "frame variable",
                        "-o",
                        "continue",
                        built_exe,
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                combined = lldb_proc.stdout + "\n" + lldb_proc.stderr
                if "attach failed" not in combined and "lost connection" not in combined:
                    self.assertEqual(lldb_proc.returncode, 0, msg=combined)
                    self.assertIn("nx = 12", combined)
                    self.assertIn("dx = 5", combined)
                    self.assertIn("moved = 12", combined)
                    self.assertIn("hello-cy", combined)

    def test_builtin_print_specialization_does_not_leak_user_dwarf_subprogram(
        self,
    ) -> None:
        """内建 ``print`` 特化函数应标记为 internal，不得将内建模板行号发射到用户文件 DWARF 中。"""

        with tempfile.TemporaryDirectory() as tmpdir:
            source_file = Path(tmpdir) / "print_only.cy"
            _ = source_file.write_text(
                "def main() -> int64:\n    val: int64 = 55\n    print(val)\n    return 0\n",
                encoding="utf-8",
            )
            debug_ir, manifest = compile_file_with_debug_manifest(
                str(source_file),
                opt_level=0,
            )

        self.assertNotIn('name: "print"', debug_ir)
        functions = cast(
            dict[str, dict[str, object]],
            manifest.to_json_dict()["functions"],
        )
        print_entries = [
            item
            for key, item in functions.items()
            if key.startswith("print__va_")
        ]
        self.assertEqual(len(print_entries), 1)
        self.assertTrue(print_entries[0]["is_internal"])
        self.assertIsNone(print_entries[0]["source_path"])


if __name__ == "__main__":
    _ = unittest.main()
