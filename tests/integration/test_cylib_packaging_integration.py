"""Integration tests for static & dynamic `.cylib` packaging, `.cyi` tamper immunity, and spans."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import override

from cyc.build_backend import (
    check_in_process_linker_capabilities,
    check_in_process_shared_library_linker_capabilities,
)
from cyc.cylib import (
    CyiStatus,
    CylibArchive,
    CylibBuilder,
    CylibBuildRequest,
    Linkage,
    cyi_path_for,
    verify_cyi,
)
from cyc.cylib.native_image import detect_native_image, extract_cymeta_section
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirClass, HirFunction
from cyc.lljit_loader import load_lljit

_ROOT = Path(__file__).resolve().parents[2]

_PROVIDER_V1 = """\
class Counter:
    \"\"\"Stateful integer accumulator.\"\"\"
    value: int64
    step_default: int64

    def __init__(self, start: int64):
        self.value = start
        self.step_default = 1

    def bump(self, delta: int64 = 1) -> int64:
        self.value = self.value + delta
        return self.value

class Box[T]:
    item: T

    def __init__(self, item: T):
        self.item = item

    def get(self) -> T:
        return self.item

def add(a: int64, b: int64) -> int64:
    \"\"\"Add two integers.\"\"\"
    return a + b

def twice[T](x: T) -> T:
    return x

@interface
def sealed_compute(x: int64) -> int64:
    if x < 0:
        raise ValueError("negative input")
    return x * 3 + 2

def _private_detail() -> int64:
    return 99

OFFSET: int64 = 10
"""

_PROVIDER_HOTSWAP_V2 = _PROVIDER_V1.replace("return x * 3 + 2", "return x * 10 + 7")

_IMPORTER_MAIN = """\
from mathlib import Counter, Box, add, twice, sealed_compute, OFFSET

def main() -> int64:
    c = Counter(20)
    bumped = c.bump(1)
    boxed = Box[int64](twice(1))
    caught = 0
    try:
        sealed_compute(-5)
    except ValueError:
        caught = 1
    if caught != 1:
        return 91
    return add(bumped, boxed.get()) + sealed_compute(3) + OFFSET - 1
"""


def _uint(image: bytes, offset: int, width: int) -> int:
    """Read one little-endian unsigned integer of ``width`` bytes from a Mach-O image."""

    return int.from_bytes(image[offset : offset + width], "little")


def _unwind_info_offset(image: bytes) -> int | None:
    """Return the file offset of the ``__unwind_info`` section of a Mach-O 64 image."""

    if len(image) < 32 or _uint(image, 0, 4) != 0xFEEDFACF:
        return None
    command_count = _uint(image, 16, 4)
    command = 32
    for _ in range(command_count):
        kind, size = _uint(image, command, 4), _uint(image, command + 4, 4)
        if kind == 0x19 and image[command + 8 : command + 24].rstrip(b"\0") == b"__TEXT":
            for index in range(_uint(image, command + 64, 4)):
                header = command + 72 + 80 * index
                if image[header : header + 16].rstrip(b"\0") == b"__unwind_info":
                    return _uint(image, header + 48, 4)
        command += size
    return None


def _shared_unwind_function_starts(image: bytes) -> list[int]:
    """Return the function starts that two entries of the compact unwind table of an image name.

    The linker records an unwind entry where the ``__text`` of each object it links starts. A
    dynamic ``.cylib` embeds its ``cymeta`` container through an object that holds no other
    code, so an empty ``__text`` of that object puts its entry on the first function of the Cy
    support runtime. Which of two entries at one start the unwinder reads is not defined, and
    the one without unwind information makes a throw through that function terminate.

    Args:
        image: The bytes of a Mach-O 64 image. Any other image has no such table.

    Returns:
        The sorted function offsets that more than one entry of the table names.
    """

    base = _unwind_info_offset(image)
    if base is None:
        return []
    index_offset, index_count = _uint(image, base + 20, 4), _uint(image, base + 24, 4)
    shared: set[int] = set()
    for index in range(index_count):
        entry = base + index_offset + 12 * index
        first, page = _uint(image, entry, 4), _uint(image, entry + 4, 4)
        if page == 0 or _uint(image, base + page, 4) != 3:
            # No second-level page, or a regular one the Cy linker does not emit.
            continue
        second = _uint(image, base + page + 4, 4)
        if second & 0xFFFF == 12:
            # lld keeps the entry offset and the entry count in 16-bit fields.
            entries, count = 12, second >> 16
        else:
            # The layout of the classic linker has 32-bit fields after a 20-byte header.
            entries, count = second, _uint(image, base + page + 8, 4)
        starts = [
            # A compressed entry keeps the function offset in its low 24 bits.
            first + (_uint(image, base + page + entries + 4 * item, 4) & 0x00FFFFFF)
            for item in range(count)
        ]
        shared.update(start for start in starts if starts.count(start) > 1)
    return sorted(shared)


def _run_cli(args: list[str], *, cache_dir: Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Invoke `python -m cyc.main` with an isolated `CY_CACHE_DIR`."""

    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    parts = [str(_ROOT), *filter(None, existing.split(os.pathsep))]
    env["PYTHONPATH"] = os.pathsep.join(parts)
    env["CY_CACHE_DIR"] = str(cache_dir)
    return subprocess.run(
        [sys.executable, "-m", "cyc.main", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


class CylibPackagingIntegrationTests(unittest.TestCase):
    """End-to-end tests for static and dynamic `.cylib` artifacts and `.cyi` safety."""

    @override
    def setUp(self) -> None:
        try:
            _ = load_lljit()
        except Exception as exc:  # noqa: BLE001 - test environment capability guard
            self.skipTest(f"lljit backend unavailable: {exc}")

    def test_static_cylib_packages_executes_and_propagates_interface_exceptions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache"
            lib_dir = root / "lib"
            app_dir = root / "app"
            lib_dir.mkdir()
            app_dir.mkdir()
            provider_src = lib_dir / "mathlib.cy"
            _ = provider_src.write_text(_PROVIDER_V1, encoding="utf-8")
            cylib_out = app_dir / "mathlib.cylib"

            build_lib = _run_cli(
                ["build", "--emit", "cylib", str(provider_src), "-o", str(cylib_out)],
                cache_dir=cache,
                cwd=root,
            )
            self.assertEqual(build_lib.returncode, 0, build_lib.stderr)
            self.assertTrue(cylib_out.is_file())
            stub_path = Path(cyi_path_for(str(cylib_out)))
            self.assertTrue(stub_path.is_file())
            self.assertFalse(os.access(stub_path, os.W_OK))

            # Verify sealed @interface implementation details are stripped from the template.
            archive = CylibArchive.read(str(cylib_out))
            self.assertEqual(archive.manifest.linkage, Linkage.STATIC)
            self.assertNotIn("x * 3 + 2", archive.template_source)
            self.assertTrue(len(archive.manifest.interface_abi) >= 1)
            sealed_sig = archive.manifest.find_function("sealed_compute")
            assert sealed_sig is not None
            self.assertTrue(sealed_sig.is_interface)
            self.assertTrue(sealed_sig.exception_effect.may_unwind)

            main_src = app_dir / "main.cy"
            _ = main_src.write_text(_IMPORTER_MAIN, encoding="utf-8")

            # JIT execution: 21 + 1 + 11 + 10 - 1 = 42, plus caught ValueError across @interface.
            jit_res = _run_cli(["run", str(main_src)], cache_dir=cache, cwd=app_dir)
            self.assertEqual(jit_res.returncode, 0, jit_res.stderr)
            self.assertIn("exit code: 42", jit_res.stderr)

            if check_in_process_linker_capabilities().available:
                exe_path = app_dir / "app_static"
                build_exe = _run_cli(
                    ["build", str(main_src), "-o", str(exe_path)],
                    cache_dir=cache,
                    cwd=app_dir,
                )
                self.assertEqual(build_exe.returncode, 0, build_exe.stderr)
                exe_res = subprocess.run([str(exe_path)], check=False)
                self.assertEqual(exe_res.returncode, 42)

    def test_dynamic_cylib_is_valid_shared_library_and_supports_binary_hotswap(self) -> None:
        if not check_in_process_shared_library_linker_capabilities().available:
            self.skipTest("in-process shared-library linker unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache"
            lib_dir = root / "lib"
            app_dir = root / "app"
            lib_dir.mkdir()
            app_dir.mkdir()
            provider_src = lib_dir / "mathlib.cy"
            _ = provider_src.write_text(_PROVIDER_V1, encoding="utf-8")
            cylib_out = app_dir / "mathlib.cylib"

            build_lib = _run_cli(
                [
                    "build",
                    "--emit",
                    "cylib",
                    "--cylib-linkage",
                    "dynamic",
                    str(provider_src),
                    "-o",
                    str(cylib_out),
                ],
                cache_dir=cache,
                cwd=root,
            )
            self.assertEqual(build_lib.returncode, 0, build_lib.stderr)

            # 1. Native image carries embedded cymeta section AND loads via dlopen.
            raw = cylib_out.read_bytes()
            self.assertIsNotNone(detect_native_image(raw))
            self.assertIsNotNone(extract_cymeta_section(raw))
            archive = CylibArchive.read(str(cylib_out))
            self.assertEqual(_shared_unwind_function_starts(raw), [])
            self.assertEqual(archive.manifest.linkage, Linkage.DYNAMIC)

            native_lib = ctypes.CDLL(str(cylib_out))
            native_add = native_lib.mathlib__add
            native_add.argtypes = [ctypes.c_int64, ctypes.c_int64]
            native_add.restype = ctypes.c_int64
            self.assertEqual(native_add(19, 23), 42)

            # 2. Downstream importer executes against dynamic `.cylib` in JIT and native exe.
            main_src = app_dir / "main.cy"
            _ = main_src.write_text(_IMPORTER_MAIN, encoding="utf-8")
            jit_res = _run_cli(["run", str(main_src)], cache_dir=cache, cwd=app_dir)
            self.assertEqual(jit_res.returncode, 0, jit_res.stderr)
            self.assertIn("exit code: 42", jit_res.stderr)

            if check_in_process_linker_capabilities().available:
                exe_path = app_dir / "app_dyn"
                build_exe = _run_cli(
                    ["build", str(main_src), "-o", str(exe_path)],
                    cache_dir=cache,
                    cwd=app_dir,
                )
                self.assertEqual(build_exe.returncode, 0, build_exe.stderr)
                self.assertEqual(subprocess.run([str(exe_path)], check=False).returncode, 42)

                # 3. Hot-swap dynamic `.cylib` implementation without recompiling `app_dyn`!
                # sealed_compute(3) changes from 3*3+2=11 to 3*10+7=37 (+26 -> 42 + 26 = 68).
                _ = provider_src.write_text(_PROVIDER_HOTSWAP_V2, encoding="utf-8")
                rebuild_lib = _run_cli(
                    [
                        "build",
                        "--emit",
                        "cylib",
                        "--cylib-linkage",
                        "dynamic",
                        str(provider_src),
                        "-o",
                        str(cylib_out),
                    ],
                    cache_dir=cache,
                    cwd=root,
                )
                self.assertEqual(rebuild_lib.returncode, 0, rebuild_lib.stderr)
                self.assertEqual(subprocess.run([str(exe_path)], check=False).returncode, 68)

    def test_cyi_tamper_and_deletion_do_not_corrupt_compilation_and_spans_map_to_cyi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache"
            old_cache_env = os.environ.get("CY_CACHE_DIR")
            os.environ["CY_CACHE_DIR"] = str(cache)
            try:
                lib_dir = root / "lib"
                app_dir = root / "app"
                lib_dir.mkdir()
                app_dir.mkdir()
                provider_src = lib_dir / "mathlib.cy"
                _ = provider_src.write_text(_PROVIDER_V1, encoding="utf-8")
                cylib_path = app_dir / "mathlib.cylib"

                built = CylibBuilder().build(
                    CylibBuildRequest(source_path=str(provider_src), output_path=str(cylib_path))
                )
                assert built.cyi_path is not None
                cyi_file = Path(built.cyi_path)
                original_cyi = cyi_file.read_text(encoding="utf-8")
                cyi_lines = original_cyi.splitlines()

                # Step 1: Verify imported HIR nodes carry provenance & SourceSpan into `mathlib.cyi`.
                main_src = app_dir / "main.cy"
                _ = main_src.write_text(_IMPORTER_MAIN, encoding="utf-8")
                hir_mod = load_semantic_hir(str(main_src), search_paths=[str(app_dir)])
                imported_mod = next(
                    m
                    for m in hir_mod.module_metadata.resolved_import_modules
                    if m.name == "mathlib"
                )
                counter_cls = next(
                    d
                    for d in imported_mod.declarations
                    if isinstance(d, HirClass) and d.name == "Counter"
                )
                add_fn = next(
                    d
                    for d in imported_mod.declarations
                    if isinstance(d, HirFunction) and (d.source_name or d.name) == "add"
                )
                self.assertEqual(counter_cls.provenance.origin_source_path, str(cyi_file))
                assert counter_cls.name_span is not None and add_fn.name_span is not None
                self.assertEqual(
                    cyi_lines[counter_cls.name_span.start.line - 1][
                        counter_cls.name_span.start.column : counter_cls.name_span.end.column
                    ],
                    "Counter",
                )
                self.assertEqual(
                    cyi_lines[add_fn.name_span.start.line - 1][
                        add_fn.name_span.start.column : add_fn.name_span.end.column
                    ],
                    "add",
                )

                # Step 2: Corrupt `.cyi` with wrong field layouts and invalid syntax.
                os.chmod(cyi_file, 0o644)
                corrupted = (
                    original_cyi.replace(
                        "value: int64", "corrupted_a: float64\n    corrupted_b: str"
                    )
                    + "\n@@@ SYNTAX GARBAGE @@@\n"
                )
                _ = cyi_file.write_text(corrupted, encoding="utf-8")

                check = verify_cyi(
                    cyi_file.read_text(encoding="utf-8"),
                    built.archive.manifest,
                    built.archive.fingerprint,
                )
                self.assertEqual(check.status, CyiStatus.TAMPERED)

                # Step 3: Importer still compiles & executes safely because `.cyi` is never trusted.
                run_tampered = _run_cli(["run", str(main_src)], cache_dir=cache, cwd=app_dir)
                self.assertEqual(run_tampered.returncode, 0, run_tampered.stderr)
                self.assertIn("exit code: 42", run_tampered.stderr)

                # Step 4: Deleting `.cyi` completely also does not break compilation/execution.
                cyi_file.unlink()
                run_deleted = _run_cli(["run", str(main_src)], cache_dir=cache, cwd=app_dir)
                self.assertEqual(run_deleted.returncode, 0, run_deleted.stderr)
                self.assertIn("exit code: 42", run_deleted.stderr)

                # Step 5: `cy inspect --emit-cyi` regenerates the exact original `.cyi`.
                regen = _run_cli(
                    ["inspect", "--emit-cyi", str(cylib_path)], cache_dir=cache, cwd=app_dir
                )
                self.assertEqual(regen.returncode, 0, regen.stderr)
                self.assertEqual(cyi_file.read_text(encoding="utf-8"), original_cyi)
            finally:
                if old_cache_env is None:
                    _ = os.environ.pop("CY_CACHE_DIR", None)
                else:
                    os.environ["CY_CACHE_DIR"] = old_cache_env

    def test_unannotated_globals_fields_and_overload_cyi_spans_end_to_end(self) -> None:
        edge_lib = """\
OFFSET = 10

class Bag:
    base: int64

    def __init__(self, base: int64):
        self.base = base

    @overload
    def pick(self, x: int64) -> int64:
        return self.base + x

    @overload
    def pick(self, x: int64, y: int64) -> int64:
        return self.base + x + y

@overload
def combine(a: int64) -> int64:
    return a + OFFSET

@overload
def combine(a: int64, b: int64) -> int64:
    return a + b + OFFSET
"""
        caller = """\
from edgelib import Bag, combine, OFFSET

def main() -> int64:
    bag = Bag(2)
    return bag.pick(10) + bag.pick(5, 5) + combine(1) + combine(2, 3) - OFFSET
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache"
            old_cache_env = os.environ.get("CY_CACHE_DIR")
            os.environ["CY_CACHE_DIR"] = str(cache)
            try:
                lib_src = root / "edgelib.cy"
                _ = lib_src.write_text(edge_lib, encoding="utf-8")
                app_dir = root / "app"
                app_dir.mkdir()
                cylib_path = app_dir / "edgelib.cylib"

                built = CylibBuilder().build(
                    CylibBuildRequest(source_path=str(lib_src), output_path=str(cylib_path))
                )
                assert built.cyi_path is not None
                cyi_text = Path(built.cyi_path).read_text(encoding="utf-8")
                cyi_lines = cyi_text.splitlines()

                # Unannotated global and field must receive inferred HIR types in `.cyi`.
                self.assertIn("OFFSET: int64", cyi_text)
                self.assertIn("    base: int64", cyi_text)

                # Imported HIR `@overload` functions and methods must each remap to their own line.
                main_src = app_dir / "main.cy"
                _ = main_src.write_text(caller, encoding="utf-8")
                hir_mod = load_semantic_hir(str(main_src), search_paths=[str(app_dir)])
                imported_mod = next(
                    m
                    for m in hir_mod.module_metadata.resolved_import_modules
                    if m.name == "edgelib"
                )
                combine_fns = [
                    d
                    for d in imported_mod.declarations
                    if isinstance(d, HirFunction) and (d.source_name or d.name) == "combine"
                ]
                self.assertEqual(len(combine_fns), 2)
                combine_lines = [fn.name_span.start.line for fn in combine_fns if fn.name_span]
                self.assertEqual(len(combine_lines), 2)
                self.assertLess(combine_lines[0], combine_lines[1])
                self.assertIn("def combine(a: int64)", cyi_lines[combine_lines[0] - 1])
                self.assertIn("def combine(a: int64, b: int64)", cyi_lines[combine_lines[1] - 1])

                bag_cls = next(
                    d
                    for d in imported_mod.declarations
                    if isinstance(d, HirClass) and d.name == "Bag"
                )
                pick_methods = [
                    m
                    for m in bag_cls.members
                    if isinstance(m, HirFunction) and (m.source_name or m.name) == "pick"
                ]
                self.assertEqual(len(pick_methods), 2)
                pick_lines = [m.name_span.start.line for m in pick_methods if m.name_span]
                self.assertEqual(len(pick_lines), 2)
                self.assertLess(pick_lines[0], pick_lines[1])
                self.assertIn("def pick(self, x: int64)", cyi_lines[pick_lines[0] - 1])
                self.assertIn("def pick(self, x: int64, y: int64)", cyi_lines[pick_lines[1] - 1])
            finally:
                if old_cache_env is None:
                    _ = os.environ.pop("CY_CACHE_DIR", None)
                else:
                    os.environ["CY_CACHE_DIR"] = old_cache_env


if __name__ == "__main__":
    _ = unittest.main()
