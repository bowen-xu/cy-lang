"""Integration tests for `.cyd` incremental dynamic cache, witness generics, and convergence."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import final, override

from cyc.build_backend import (
    check_in_process_linker_capabilities,
    check_in_process_shared_library_linker_capabilities,
)
from cyc.cylib import (
    CydCache,
    CydCacheError,
    CylibArchive,
    CylibBuilder,
    CylibBuildRequest,
    DynamicEntryRequest,
    DynamicInterfaceKind,
    RuntimeTypeDescriptor,
    TypeDescriptor,
    open_cyd_for_cylib,
)
from cyc.lljit_loader import load_lljit

_ROOT = Path(__file__).resolve().parents[2]

_BASE_LIB_V1 = """\
class Acc:
    total: int64

    def __init__(self, start: int64):
        self.total = start

    def add(self, x: int64) -> int64:
        self.total = self.total + x
        return self.total

def scale(x: int64, factor: int64) -> int64:
    return x * factor

def identity[T](x: T) -> T:
    return x

def choose[T](take_first: bool, a: T, b: T) -> T:
    selected = a
    if not take_first:
        selected = b
    return selected

def duck_sum[T](a: T, b: T) -> T:
    return a + b
"""

_BASE_LIB_V2 = _BASE_LIB_V1.replace("return x * factor", "return x * factor + 100")


@final
class _Vec3(ctypes.Structure):
    """24-byte aggregate used to test witness-driven generic dynamic entrypoints."""

    _fields_ = [
        ("x", ctypes.c_int64),
        ("y", ctypes.c_int64),
        ("z", ctypes.c_int64),
    ]

    @property
    def triple(self) -> tuple[int, int, int]:
        """Return typed integer coordinates without untyped ctypes field access."""

        raw = ctypes.string_at(ctypes.addressof(self), 24)
        return (
            int.from_bytes(raw[0:8], sys.byteorder, signed=True),
            int.from_bytes(raw[8:16], sys.byteorder, signed=True),
            int.from_bytes(raw[16:24], sys.byteorder, signed=True),
        )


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


class CydCacheIntegrationTests(unittest.TestCase):
    """Verify `.cyd` incremental compilation, witness generics, invalidation, and convergence."""

    @override
    def setUp(self) -> None:
        try:
            _ = load_lljit()
        except Exception as exc:  # noqa: BLE001 - test environment capability guard
            self.skipTest(f"lljit backend unavailable: {exc}")
        if not check_in_process_shared_library_linker_capabilities().available:
            self.skipTest("in-process shared-library linker unavailable")

    def test_cyd_reuse_incremental_extension_and_universal_witness_generics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib_src = root / "baselib.cy"
            _ = lib_src.write_text(_BASE_LIB_V1, encoding="utf-8")
            cylib_path = root / "baselib.cylib"
            cyd_dir = root / "cyd"

            built = CylibBuilder().build(
                CylibBuildRequest(source_path=str(lib_src), output_path=str(cylib_path))
            )
            cache = CydCache(built.archive, cache_dir=str(cyd_dir))

            # Step 1: Caller A requests direct dynamic entrypoints -> initial link, 0 spec chunks.
            first = cache.ensure([DynamicEntryRequest("scale"), DynamicEntryRequest("Acc.add")])
            self.assertEqual(first.compiled_chunks, ())
            self.assertTrue(first.relinked)

            # Step 2: Caller B requests an already-present entry -> pure hit, 0 chunks, no relink.
            second = cache.ensure([DynamicEntryRequest("scale")])
            self.assertEqual(second.compiled_chunks, ())
            self.assertFalse(second.relinked)
            self.assertEqual(second.image_path, first.image_path)

            # Step 3: Caller C requests concrete TypeDescriptor specialization -> 1 incremental chunk.
            i64_desc = TypeDescriptor(name="int64", size=8, align=8)
            third = cache.ensure([DynamicEntryRequest("identity", (i64_desc,))])
            self.assertEqual(third.compiled_chunks, ("spec-0000",))
            self.assertTrue(third.relinked)

            # Step 4: Caller D requests universal witness-driven generic entrypoint for `choose[T]`.
            fourth = cache.ensure([DynamicEntryRequest.witness_generic("choose")])
            self.assertEqual(fourth.compiled_chunks, ("vw-0001",))
            self.assertEqual(fourth.entries[0].kind, DynamicInterfaceKind.WITNESS_GENERIC)

            # Subsequent callers asking for `choose[<witness>]` reuse the single compiled symbol.
            fifth = cache.ensure([DynamicEntryRequest.witness_generic("choose")])
            self.assertEqual(fifth.compiled_chunks, ())
            self.assertFalse(fifth.relinked)
            self.assertEqual(fifth.entries[0].symbol, fourth.entries[0].symbol)

            # Step 5: Invoke the SINGLE witness-generic native symbol across both int64 and _Vec3!
            dylib = ctypes.CDLL(fourth.image_path)
            scale_fn = dylib.baselib__scale
            scale_fn.argtypes = [ctypes.c_int64, ctypes.c_int64]
            scale_fn.restype = ctypes.c_int64
            self.assertEqual(scale_fn(6, 7), 42)

            id_sym = third.entries[0].symbol
            id_fn = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64)((id_sym, dylib))
            self.assertEqual(id_fn(42), 42)

            choose_sym = fourth.entries[0].symbol
            choose_fn = ctypes.CFUNCTYPE(
                None,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_bool,
                ctypes.c_void_p,
                ctypes.c_void_p,
            )((choose_sym, dylib))

            rt_i64 = RuntimeTypeDescriptor(8, 8, None, None, None)
            lhs_i64 = ctypes.c_int64(10)
            rhs_i64 = ctypes.c_int64(42)
            out_i64 = ctypes.c_int64(0)
            choose_fn(
                ctypes.byref(rt_i64),
                ctypes.byref(out_i64),
                False,
                ctypes.byref(lhs_i64),
                ctypes.byref(rhs_i64),
            )
            self.assertEqual(out_i64.value, 42)

            copies = 0
            drops = 0
            copy_cb_type = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)
            drop_cb_type = ctypes.CFUNCTYPE(None, ctypes.c_void_p)

            def on_copy(dst: int, src: int) -> None:
                nonlocal copies
                copies += 1
                _ = ctypes.memmove(dst, src, ctypes.sizeof(_Vec3))

            def on_drop(_slot: int) -> None:
                nonlocal drops
                drops += 1

            copy_cb = copy_cb_type(on_copy)
            drop_cb = drop_cb_type(on_drop)
            rt_vec = RuntimeTypeDescriptor(
                ctypes.sizeof(_Vec3),
                8,
                ctypes.cast(copy_cb, ctypes.c_void_p).value,
                ctypes.cast(drop_cb, ctypes.c_void_p).value,
                None,
            )
            va = _Vec3(4, 5, 6)
            vb = _Vec3(10, 20, 12)
            vout = _Vec3(0, 0, 0)
            choose_fn(
                ctypes.byref(rt_vec),
                ctypes.byref(vout),
                True,
                ctypes.byref(va),
                ctypes.byref(vb),
            )
            self.assertEqual(vout.triple, (4, 5, 6))
            self.assertEqual(copies, 3)
            self.assertEqual(drops, 2)

            # Step 6: Unconstrained duck-typed generic has no universal witness dynamic rail.
            with self.assertRaises(CydCacheError):
                _ = cache.ensure([DynamicEntryRequest.witness_generic("duck_sum")])

    def test_cyd_is_refused_without_matching_base_cylib_and_invalidates_on_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib_src = root / "baselib.cy"
            _ = lib_src.write_text(_BASE_LIB_V1, encoding="utf-8")
            cylib_path = root / "baselib.cylib"
            cyd_dir = root / "shared_cyd"

            v1 = CylibBuilder().build(
                CylibBuildRequest(source_path=str(lib_src), output_path=str(cylib_path))
            )
            cache_v1 = CydCache(v1.archive, cache_dir=str(cyd_dir))
            res_v1 = cache_v1.ensure([DynamicEntryRequest("scale")])
            cyd_path = res_v1.image_path

            # Valid while `baselib.cylib` matches `v1`.
            idx = open_cyd_for_cylib(cyd_path, str(cylib_path))
            self.assertEqual(idx.base_fingerprint, v1.archive.fingerprint)

            # Rebuilding `baselib.cylib` changes its fingerprint -> old `.cyd` is refused!
            _ = lib_src.write_text(_BASE_LIB_V2, encoding="utf-8")
            v2 = CylibBuilder().build(
                CylibBuildRequest(source_path=str(lib_src), output_path=str(cylib_path))
            )
            self.assertNotEqual(v1.archive.fingerprint, v2.archive.fingerprint)
            with self.assertRaises(CydCacheError):
                _ = open_cyd_for_cylib(cyd_path, str(cylib_path))
            with self.assertRaises(CydCacheError):
                _ = cache_v1.ensure([DynamicEntryRequest("scale")])

            # A cache bound to `v2` discards the stale `.cyd` (`invalidated=True`) and rebuilds.
            cache_v2 = CydCache(v2.archive, cache_dir=str(cyd_dir))
            res_v2 = cache_v2.ensure([DynamicEntryRequest("scale")])
            self.assertTrue(res_v2.invalidated)
            self.assertEqual(
                open_cyd_for_cylib(cyd_path, str(cylib_path)).base_fingerprint,
                v2.archive.fingerprint,
            )

            # Deleting `baselib.cylib` renders `baselib.cyd` immediately unusable!
            cylib_path.unlink()
            with self.assertRaises(CydCacheError):
                _ = open_cyd_for_cylib(cyd_path, str(cylib_path))
            with self.assertRaises(CydCacheError):
                _ = cache_v2.ensure([DynamicEntryRequest("scale")])

    def test_caller_forced_dynamic_and_outer_cylib_solidification_convergence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache_dir = root / "cache"
            src_dir = root / "src"
            pkg_dir = root / "pkg"
            src_dir.mkdir()
            pkg_dir.mkdir()

            base_src = src_dir / "baselib.cy"
            _ = base_src.write_text(_BASE_LIB_V1, encoding="utf-8")
            base_cylib = pkg_dir / "baselib.cylib"
            b1 = _run_cli(
                ["build", "--emit", "cylib", str(base_src), "-o", str(base_cylib)],
                cache_dir=cache_dir,
                cwd=root,
            )
            self.assertEqual(b1.returncode, 0, b1.stderr)

            # Step 1: Direct caller forcing `--cylib-dynamic baselib` runs via `.cyd` in JIT.
            direct_caller = pkg_dir / "caller.cy"
            _ = direct_caller.write_text(
                """\
from baselib import Acc, scale
def main() -> int64:
    a = Acc(20)
    return scale(a.add(1), 2)
""",
                encoding="utf-8",
            )
            jit_forced = _run_cli(
                ["run", "--cylib-dynamic", "baselib", str(direct_caller)],
                cache_dir=cache_dir,
                cwd=pkg_dir,
            )
            self.assertEqual(jit_forced.returncode, 0, jit_forced.stderr)
            self.assertIn("exit code: 42", jit_forced.stderr)
            self.assertTrue((cache_dir / "cyd").is_dir())

            # Step 2: Package outer library `midlib.cylib` with `--cylib-dynamic baselib` ->
            # converges `.cyd` objects & dynamic_interfaces into `midlib.cylib`!
            mid_src = pkg_dir / "midlib.cy"
            _ = mid_src.write_text(
                """\
from baselib import Acc, scale

def compute_answer(seed: int64) -> int64:
    acc = Acc(seed)
    return scale(acc.add(1), 2)
""",
                encoding="utf-8",
            )
            mid_cylib = pkg_dir / "midlib.cylib"
            b_mid = _run_cli(
                [
                    "build",
                    "--emit",
                    "cylib",
                    "--cylib-dynamic",
                    "baselib",
                    str(mid_src),
                    "-o",
                    str(mid_cylib),
                ],
                cache_dir=cache_dir,
                cwd=pkg_dir,
            )
            self.assertEqual(b_mid.returncode, 0, b_mid.stderr)
            mid_src.unlink()

            mid_archive = CylibArchive.read(str(mid_cylib))
            self.assertIn("baselib/base", mid_archive.solidified_objects())
            self.assertGreaterEqual(len(mid_archive.manifest.dynamic_interfaces), 2)

            # Step 3: Delete `.cyd` cache directory completely — `midlib.cylib` is self-contained!
            shutil.rmtree(cache_dir / "cyd")
            app_src = pkg_dir / "app.cy"
            _ = app_src.write_text(
                """\
from midlib import compute_answer
def main() -> int64:
    return compute_answer(20)
""",
                encoding="utf-8",
            )
            if check_in_process_linker_capabilities().available:
                exe_out = pkg_dir / "app_converged"
                b_app = _run_cli(
                    ["build", str(app_src), "-o", str(exe_out)],
                    cache_dir=cache_dir,
                    cwd=pkg_dir,
                )
                self.assertEqual(b_app.returncode, 0, b_app.stderr)
                self.assertFalse((cache_dir / "cyd").exists())
                self.assertEqual(subprocess.run([str(exe_out)], check=False).returncode, 42)


if __name__ == "__main__":
    _ = unittest.main()
