"""Verify DWARF metadata, sidecar manifest, and real LLDB breakpoint frame recovery for ``cy build -g``."""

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
    """Cover default zero-overhead gating, DWARF IR, ``.cy-debug.json``, and live LLDB breakpoint verification."""

    def test_parse_common_args_handles_debug_flag(self) -> None:
        """``-g`` and ``--debug`` should enable debug_info and default to ``-O0``."""

        rest, opts = parse_common_args(["-g", "sample.cy"])
        self.assertEqual(rest, ["sample.cy"])
        self.assertTrue(opts.debug_info)
        self.assertEqual(opts.opt_level, 0)

        _, explicit_opts = parse_common_args(["--debug", "-O1", "sample.cy"])
        self.assertTrue(explicit_opts.debug_info)
        self.assertEqual(explicit_opts.opt_level, 1)

    def test_default_compile_emits_zero_debug_metadata(self) -> None:
        """Default non-``-g`` compilation must not introduce any ``!dbg`` or ``!DICompileUnit`` into IR."""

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
        """``-g`` builds should emit valid DWARF, persistent ``.o`` files, and sidecar manifests, and hit source line breakpoints in LLDB."""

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
                # Phase 1: Directly verify Mach-O OSO and DWARF line/variable table parsing without ptrace attach.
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

                # Phase 2: Launch the process live and inspect frame local variables when ptrace is permitted.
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
        """Builtin ``print`` specializations should be marked internal and must not emit builtin template line numbers into user file DWARF."""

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

    def test_dwarf_emits_real_stdlib_classes_generic_names_and_ptr_cycles(
        self,
    ) -> None:
        """DWARF should emit real stdlib struct layouts, source generic names, and cycle-safe ``ptr[T]`` types."""

        source = """\
class Box[T]:
    val: T

    def __init__(self, v: T) -> None:
        self.val = v


class Node:
    val: int64
    next: ptr[Node]

    def __init__(self, v: int64) -> None:
        self.val = v
        self.next = ptr[Node].null()


def inspect(seed: int64) -> int64:
    s: str = "hello"
    nums: list[int64] = [seed, seed + 1]
    scores: dict[str, int64] = {"k": seed}
    tags: set[int64] = {seed}
    wrapped = Box[int64](seed)
    node = Node(seed)
    node_ptr: ptr[Node] = node.next
    return len(s) + len(nums) + len(scores) + len(tags) + wrapped.val + (1 if node_ptr.is_null() else 0)


def main() -> int64:
    return inspect(4)
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            source_file = Path(tmpdir) / "stdlib_dwarf.cy"
            _ = source_file.write_text(source, encoding="utf-8")
            debug_ir, _manifest = compile_file_with_debug_manifest(
                str(source_file),
                opt_level=0,
            )

        self.assertNotIn('name: "cy_str_t"', debug_ir)
        self.assertNotIn('name: "cy_list[', debug_ir)
        self.assertNotIn('name: "cy_dict[', debug_ir)
        self.assertNotIn('name: "cy_set[', debug_ir)
        self.assertIn('tag: DW_TAG_structure_type, name: "str"', debug_ir)
        self.assertIn('tag: DW_TAG_member, name: "data"', debug_ir)
        self.assertIn('tag: DW_TAG_structure_type, name: "list[int64]"', debug_ir)
        self.assertIn('tag: DW_TAG_member, name: "__data"', debug_ir)
        self.assertIn('tag: DW_TAG_structure_type, name: "dict[str, int64]"', debug_ir)
        self.assertIn('tag: DW_TAG_member, name: "__keys"', debug_ir)
        self.assertIn('tag: DW_TAG_member, name: "__values"', debug_ir)
        self.assertIn('tag: DW_TAG_structure_type, name: "set[int64]"', debug_ir)
        self.assertIn('tag: DW_TAG_member, name: "__elems"', debug_ir)
        self.assertIn('tag: DW_TAG_structure_type, name: "Box[int64]"', debug_ir)
        self.assertIn('tag: DW_TAG_pointer_type, name: "ptr[Node]", baseType: null', debug_ir)
        self.assertRegex(
            debug_ir,
            r'tag: DW_TAG_pointer_type, name: "ptr\[Node\]", baseType: ![0-9]+',
        )


if __name__ == "__main__":
    _ = unittest.main()
