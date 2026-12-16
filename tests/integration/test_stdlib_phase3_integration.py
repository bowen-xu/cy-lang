"""Phase 3 stdlib integration tests for `slice` and `str` in `std.cylib`."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.compiler import compile_file, compile_file_with_debug_manifest
from cyc.cylib.archive import CylibArchive
from cyc.cylib.cyi_exporter import verify_cyi
from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.hir.nodes import HirClass, HirFunction
from cyc.hir.std_prelude import (
    clear_std_prelude_cache,
    load_std_prelude_declarations,
)
from cyc.support import jit_execute, link_support_into_module
from tests.integration.lljit_execution_helpers import run_linked_main_value
from tests.integration.ref_model_helpers import compile_source
from tools.build_stdlib import STD_CYI_PATH, STD_CYLIB_PATH, build_stdlib

REPO_ROOT = Path(__file__).resolve().parents[2]
STD_CYLIB = Path(STD_CYLIB_PATH)
STD_CYI = Path(STD_CYI_PATH)


def _execute_main_value(ir: str, module_name: str = "stdlib_phase3") -> int:
    return run_linked_main_value(ir, module_name=module_name)


def _python_env() -> dict[str, str]:
    env = dict(os.environ)
    lljit_src = str(REPO_ROOT / "lljit" / "src")
    if not os.path.isdir(lljit_src):
        fallback_lljit = "/Users/bowenxu/Codes/cy-lang/lljit/src"
        if os.path.isdir(fallback_lljit):
            lljit_src = fallback_lljit
    existing = env.get("PYTHONPATH", "")
    parts = [str(REPO_ROOT), lljit_src]
    if existing:
        parts.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env


class StdlibPhase3ArtifactTests(unittest.TestCase):
    """Verify `std.cylib` and `std.cyi` packaging, policy, tamper immunity, and provenance."""

    def test_std_cylib_and_cyi_exist_stateless_and_policy_clean(self) -> None:
        self.assertTrue(STD_CYLIB.is_file())
        self.assertTrue(STD_CYI.is_file())

        cyi_text = STD_CYI.read_text(encoding="utf-8")
        self.assertIn(
            "AUTO-GENERATED from std.cylib",
            cyi_text,
            "stdlib/std.cyi must carry the auto-generated read-only header",
        )

        archive = CylibArchive.read(str(STD_CYLIB))
        verification = verify_cyi(
            cyi_text,
            archive.manifest,
            archive.fingerprint,
        )
        self.assertTrue(verification.is_current, f"unexpected cyi status: {verification.status}")

        manifest = archive.manifest
        self.assertEqual(manifest.module_name, "std")
        self.assertEqual(manifest.globals, ())

        provider_ir = archive.provider_ir
        self.assertNotIn("llvm.global_ctors", provider_ir)
        self.assertNotIn("llvm.global_dtors", provider_ir)

        exported = set(manifest.exported_symbols())
        self.assertIn("std__str__codepoint_at", exported)
        self.assertIn("std__str__codepoint_len", exported)
        self.assertIn("std__str__grapheme_len", exported)
        for symbol in exported:
            self.assertFalse(symbol.startswith("cy_"), f"forbidden symbol: {symbol}")
            self.assertFalse(symbol.startswith("__cy_typeinfo_"), f"forbidden symbol: {symbol}")

        for method_name in ("codepoint_at", "codepoint_len", "grapheme_len"):
            sig = manifest.find_function(f"str.{method_name}")
            self.assertIsNotNone(sig, f"missing manifest signature for str.{method_name}")
            assert sig is not None
            self.assertIsNotNone(sig.exception_effect)
            assert sig.exception_effect is not None
            self.assertFalse(
                sig.exception_effect.may_unwind,
                f"str.{method_name} should have exact may_unwind=False",
            )

    def test_build_stdlib_rebuilds_cleanly_into_isolated_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "std.cylib"
            result = build_stdlib(output_path=str(target), regenerate_unicode_tables=False)
            cylib_path = Path(result.cylib_path)
            assert result.cyi_path is not None
            cyi_path = Path(result.cyi_path)
            self.assertTrue(cylib_path.is_file())
            self.assertTrue(cyi_path.is_file())
            self.assertEqual(stat.S_IMODE(os.stat(cyi_path).st_mode) & 0o222, 0)
            verification = verify_cyi(
                cyi_path.read_text(encoding="utf-8"),
                result.archive.manifest,
                result.archive.fingerprint,
            )
            self.assertTrue(verification.is_current)

    def test_cyi_tampering_or_deletion_does_not_affect_cylib_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            copied_cylib = Path(tmpdir) / "std.cylib"
            copied_cyi = Path(tmpdir) / "std.cyi"
            shutil.copy2(STD_CYLIB, copied_cylib)

            copied_cyi.write_text(
                "class str:\n    bogus: int64\n    def fake(self) -> int64: ...\n",
                encoding="utf-8",
            )
            clear_std_prelude_cache()
            tampered_decls = load_std_prelude_declarations(cylib_path=str(copied_cylib))
            tampered_classes = {
                decl.name for decl in tampered_decls if isinstance(decl, HirClass)
            }
            expected_public = {
                "slice",
                "str",
                "list",
                "dict",
                "set",
                "dict_values",
                "dict_items",
                "list_iterator",
                "dict_key_iterator",
                "dict_value_iterator",
                "dict_item_iterator",
                "set_iterator",
            }
            self.assertTrue(expected_public.issubset(tampered_classes))
            self.assertNotIn("bogus", tampered_classes)
            str_cls = next(
                decl for decl in tampered_decls if isinstance(decl, HirClass) and decl.name == "str"
            )
            str_methods = {
                m.source_name for m in str_cls.members if isinstance(m, HirFunction)
            }
            self.assertIn("byte_at", str_methods)
            self.assertIn("grapheme_len", str_methods)
            self.assertNotIn("fake", str_methods)

            copied_cyi.unlink()
            clear_std_prelude_cache()
            deleted_decls = load_std_prelude_declarations(cylib_path=str(copied_cylib))
            deleted_classes = {
                decl.name for decl in deleted_decls if isinstance(decl, HirClass)
            }
            self.assertEqual(deleted_classes, tampered_classes)

    def test_prelude_source_spans_remap_to_std_cyi_for_lsp_goto_definition(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / "probe.cy"
            src_path.write_text(
                "def main() -> int64:\n"
                '    s = "hi"\n'
                "    sl = slice(1, 2)\n"
                "    return s.byte_at(0) + s.grapheme_len() + sl.start\n",
                encoding="utf-8",
            )
            module = load_semantic_hir(
                str(src_path),
                search_paths=[tmpdir, str(REPO_ROOT)],
                compiled={},
                include_entry_declarations=True,
            )
            cyi_lines = STD_CYI.read_text(encoding="utf-8").splitlines()
            classes = {
                decl.name: decl
                for decl in module.declarations
                if isinstance(decl, HirClass) and decl.name in {"slice", "str"}
            }
            self.assertEqual(set(classes), {"slice", "str"})
            for name in ("slice", "str"):
                cls = classes[name]
                self.assertTrue(cls.provenance.is_std_prelude)
                self.assertEqual(cls.provenance.origin_source_path, str(STD_CYI))
                assert cls.span is not None
                self.assertEqual(cyi_lines[cls.span.start.line - 1].strip(), f"class {name}:")

            str_methods = {
                m.source_name: m
                for m in classes["str"].members
                if isinstance(m, HirFunction)
            }
            for sealed_name in ("codepoint_at", "codepoint_len", "grapheme_len"):
                method = str_methods[sealed_name]
                self.assertTrue(method.provenance.provider_sealed_interface)
                self.assertEqual(
                    method.symbol_identity.abi_name_override,
                    f"std__str__{sealed_name}",
                )
                self.assertEqual(method.provenance.origin_source_path, str(STD_CYI))
                assert method.span is not None
                self.assertIn(
                    "@interface",
                    cyi_lines[method.span.start.line - 1],
                )
            for hot_name in ("__len__", "byte_at", "byte_slice"):
                method = str_methods[hot_name]
                self.assertFalse(method.provenance.provider_sealed_interface)
                self.assertEqual(method.provenance.origin_source_path, str(STD_CYI))
                assert method.span is not None
                self.assertGreater(method.span.start.line, 0)


class StdlibPhase3IRAndABITests(unittest.TestCase):
    """Verify `@interface` truncation, inlineable hot paths, DWARF metadata, and CLI paths."""

    def test_interface_truncation_and_internal_hot_paths_in_caller_ir(self) -> None:
        _, ir = compile_source("""
            def main() -> int64:
                s = "Aé€😀"
                conj = "क्त"
                t = s + "!"
                eq = 1 if t == "Aé€😀!" else 0
                return (
                    len(s)
                    + s.byte_at(0)
                    + len(s.byte_slice(0, 3))
                    + s.codepoint_at(1)
                    + s.codepoint_len()
                    + conj.grapheme_len()
                    + eq
                )
        """)

        for sym in ("std__str__codepoint_at", "std__str__codepoint_len", "std__str__grapheme_len"):
            self.assertIn(f"declare i64 @{sym}", ir)
            self.assertNotIn(f"define i64 @{sym}", ir)
            self.assertNotIn(f"define internal i64 @{sym}", ir)

        self.assertIn("define internal i64 @str____len__", ir)
        self.assertIn("define internal i8 @str__byte_at", ir)
        self.assertIn("define internal { ptr, i64 } @str__byte_slice", ir)
        self.assertIn("define internal { ptr, i64 } @str____add__", ir)

        linked = link_support_into_module(ir)
        # 10 + 65 + 3 + 233 + 4 + 1 + 1 = 317
        self.assertEqual(jit_execute(linked, "phase3_truncation_and_hot"), 317)

    def test_dwarf_debug_info_preserves_cy_str_t_and_skips_std_manifest_classes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / "dbg.cy"
            src_path.write_text(
                "class UserBox:\n"
                "    label: str\n"
                "    def __init__(self, label: str):\n"
                "        self.label = label\n"
                "def main() -> int64:\n"
                '    b = UserBox("ok")\n'
                "    sl = slice(1, 4, 2)\n"
                "    return len(b.label) + sl.stop\n",
                encoding="utf-8",
            )
            ir, manifest = compile_file_with_debug_manifest(str(src_path))
            self.assertIn('name: "str"', ir)
            self.assertIn('name: "data"', ir)
            self.assertIn('name: "len"', ir)
            self.assertIn('name: "slice"', ir)
            self.assertEqual(list(manifest.classes), ["UserBox"])

    def test_no_std_bootstrap_mode_omits_prelude_and_cli_run_build_link_std(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            nostd_src = Path(tmpdir) / "bare.cy"
            nostd_src.write_text("def main() -> int64:\n    return 7\n", encoding="utf-8")
            bare_ir = compile_file(str(nostd_src), load_std_prelude=False)
            self.assertNotIn("@str____len__", bare_ir)
            self.assertNotIn("@std__str__grapheme_len", bare_ir)

            demo_src = Path(tmpdir) / "demo.cy"
            demo_bin = Path(tmpdir) / "demo_bin"
            demo_src.write_text(
                "def main() -> int64:\n"
                '    s = "Aé€😀"\n'
                '    conj = "क्त"\n'
                '    zwj = "👨\u200d👩"\n'
                '    joined = "hi " + "cy"\n'
                "    print(joined)\n"
                "    sl = slice(1, 5, 2)\n"
                "    if (\n"
                "        s.codepoint_len() == 4\n"
                "        and s.codepoint_at(6) == 128512\n"
                "        and conj.grapheme_len() == 1\n"
                "        and zwj.grapheme_len() == 1\n"
                "        and sl.start + sl.stop + sl.step == 8\n"
                "    ):\n"
                "        return 42\n"
                "    return 1\n",
                encoding="utf-8",
            )
            env = _python_env()
            run_proc = subprocess.run(
                [sys.executable, "-m", "cyc.main", "run", str(demo_src)],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(run_proc.returncode, 0, run_proc.stderr)
            self.assertEqual(run_proc.stdout, "hi cy\n")
            self.assertIn("exit code: 42", run_proc.stderr)

            build_proc = subprocess.run(
                [sys.executable, "-m", "cyc.main", "build", "-O2", str(demo_src), "-o", str(demo_bin)],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(build_proc.returncode, 0, build_proc.stderr)
            exec_proc = subprocess.run(
                [str(demo_bin)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(exec_proc.returncode, 42)
            self.assertEqual(exec_proc.stdout, "hi cy\n")

            nostd_ir_proc = subprocess.run(
                [sys.executable, "-m", "cyc.main", "ir", "--no-std", str(nostd_src)],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(nostd_ir_proc.returncode, 0, nostd_ir_proc.stderr)
            self.assertNotIn("@str____len__", nostd_ir_proc.stdout)


class StdlibPhase3ProtocolAndOrdinaryClassTests(unittest.TestCase):
    """Verify Step 3.0 protocol micro-prep and ordinary-class capabilities of `str` and `slice`."""

    def test_len_protocol_on_class_cref_and_vref_without_getitem(self) -> None:
        _, ir = compile_source("""
            class Sized(Protocol):
                @interface
                @const
                def __len__(self) -> int64: ...

            class OnlyLen:
                n: int64

                def __init__(self, n: int64):
                    self.n = n

                @const
                def __len__(self) -> int64:
                    return self.n

            def read_cref(x: cref[OnlyLen]) -> int64:
                return len(x)

            def read_vref(x: vref[Sized]) -> int64:
                return len(x)

            def main() -> int64:
                box = OnlyLen(12)
                s = "hello"
                vb: vref[Sized] = vref[Sized](box)
                vs: vref[Sized] = vref[Sized](s)
                return len(box) + read_cref(box) + read_vref(vb) + read_vref(vs)
        """)

        self.assertEqual(_execute_main_value(ir, "phase3_len_protocols"), 41)

    def test_class_hir_slice_getitem_and_setitem_and_overloads_with_str_and_slice(self) -> None:
        _, ir = compile_source("""
            class Grid:
                last_write: int64

                def __init__(self):
                    self.last_write = 0

                def __getitem__(self, s: slice) -> int64:
                    return (
                        s.start * 1000
                        + s.stop * 100
                        + s.step * 10
                        + (1 if s.has_start else 0)
                        + (2 if s.has_stop else 0)
                        + (4 if s.has_step else 0)
                    )

                def __setitem__(self, s: slice, value: int64):
                    self.last_write = value + s.start + s.stop

            @overload
            def tag(x: str) -> int64:
                return len(x) + 100

            @overload
            def tag(x: slice) -> int64:
                return x.stop - x.start + 200

            @overload
            def tag(x: int64) -> int64:
                return x + 300

            def read_str_ref(r: ref[str], c: cref[str]) -> int64:
                return len(r()) + len(c)

            def main() -> int64:
                g = Grid()
                gr = ref(g)
                g[2:5] = 30
                got = gr()[1:4:2]
                s = "abc"
                sr = ref(s)
                sl = slice(2, 9)
                return g.last_write + got + tag(s) + tag(sl) + tag(5) + read_str_ref(sr, s)
        """)

        # g.last_write = 37; got = 1000+400+20+7 = 1427; tag(s) = 103; tag(sl) = 207;
        # tag(5) = 305; read_str_ref = 6 -> sum = 2085
        self.assertEqual(_execute_main_value(ir, "phase3_slice_and_overloads"), 2085)


class StdlibPhase3SliceAndStrParityTests(unittest.TestCase):
    """Verify full `slice` and `str` behavioral parity, rejection rules, and runtime traps."""

    def test_slice_all_fifteen_positional_constructor_overloads(self) -> None:
        _, ir = compile_source("""
            def check(s: slice, start: int64, stop: int64, step: int64, hs: bool, hp: bool, ht: bool) -> int64:
                if (
                    s.start == start
                    and s.stop == stop
                    and s.step == step
                    and s.has_start == hs
                    and s.has_stop == hp
                    and s.has_step == ht
                ):
                    return 1
                return 0

            def main() -> int64:
                ok = 0
                ok = ok + check(slice(5), 0, 5, 1, False, True, False)
                ok = ok + check(slice(None), 0, 0, 1, False, False, False)
                ok = ok + check(slice(1, 5), 1, 5, 1, True, True, False)
                ok = ok + check(slice(None, 5), 0, 5, 1, False, True, False)
                ok = ok + check(slice(1, None), 1, 0, 1, True, False, False)
                ok = ok + check(slice(None, None), 0, 0, 1, False, False, False)
                ok = ok + check(slice(1, 5, 2), 1, 5, 2, True, True, True)
                ok = ok + check(slice(None, 5, 2), 0, 5, 2, False, True, True)
                ok = ok + check(slice(1, None, 2), 1, 0, 2, True, False, True)
                ok = ok + check(slice(1, 5, None), 1, 5, 1, True, True, False)
                ok = ok + check(slice(None, None, 2), 0, 0, 2, False, False, True)
                ok = ok + check(slice(None, 5, None), 0, 5, 1, False, True, False)
                ok = ok + check(slice(1, None, None), 1, 0, 1, True, False, False)
                ok = ok + check(slice(None, None, None), 0, 0, 1, False, False, False)
                xs = [10, 20, 30, 40, 50]
                sub = xs[slice(1, 4, 2)]
                if len(sub) == 2 and sub[0] == 20 and sub[1] == 40:
                    ok = ok + 1
                return ok
        """)

        self.assertEqual(_execute_main_value(ir, "phase3_slice_all_overloads"), 15)

    def test_str_core_operations_hash_containers_match_and_exceptions(self) -> None:
        _, ir = compile_source("""
            def main() -> int64:
                a = "hello"
                b = " world"
                c = a + b
                d: dict[str, int64] = {"hello": 10, "hello world": 25}
                st: set[str] = {"alpha", "beta"}
                matched = 0
                match c:
                    case "hello world":
                        matched = 1
                    case _:
                        matched = 0
                exc_len = 0
                try:
                    raise ValueError("boom!")
                except ValueError as e:
                    exc_len = len(e.message)
                hash_ok = 1 if (a.__hash__() == "hello".__hash__() and a.__hash__() != b.__hash__()) else 0
                str_ok = 1 if (a.__str__() == "hello" and a != b and c == "hello world") else 0
                set_ok = 1 if ("alpha" in st and "gamma" not in st) else 0
                return d["hello"] + d[c] + matched + exc_len + hash_ok + str_ok + set_ok
        """)

        # 10 + 25 + 1 + 5 + 1 + 1 + 1 = 44
        self.assertEqual(_execute_main_value(ir, "phase3_str_core_parity"), 44)

    def test_str_unicode_grapheme_rules_via_std_cylib(self) -> None:
        _, ir = compile_source("""
            def main() -> int64:
                ok = 0
                if "hello".grapheme_len() == 5:
                    ok = ok + 1
                if "e\u0301o\u0308".grapheme_len() == 2:
                    ok = ok + 1
                if "\r\na".grapheme_len() == 2:
                    ok = ok + 1
                if "🇺🇸🇨🇦".grapheme_len() == 2:
                    ok = ok + 1
                if "👨\u200d👩".grapheme_len() == 1:
                    ok = ok + 1
                if "क्त".grapheme_len() == 1:
                    ok = ok + 1
                if "क़्त".grapheme_len() == 1:
                    ok = ok + 1
                if "ಕ಼್ತ".grapheme_len() == 2:
                    ok = ok + 1
                return ok
        """)

        self.assertEqual(_execute_main_value(ir, "phase3_str_unicode_parity"), 8)

    def test_rejected_str_operations_fail_at_compile_time(self) -> None:
        rejected_cases = [
            ("index", 'def main() -> int64:\n    s = "abc"\n    return s[0]\n'),
            ("slice", 'def main() -> int64:\n    s = "abc"\n    t = s[0:2]\n    return len(t)\n'),
            ("lt", 'def main() -> int64:\n    return 1 if "a" < "b" else 0\n'),
            ("in", 'def main() -> int64:\n    return 1 if "a" in "abc" else 0\n'),
            ("for", 'def main() -> int64:\n    n = 0\n    for c in "abc":\n        n = n + 1\n    return n\n'),
        ]
        for label, source in rejected_cases:
            with self.subTest(case=label), self.assertRaises(ModuleLoadError):
                compile_source(source)

    def test_str_bounds_and_utf8_invalid_traps_abort_at_runtime(self) -> None:
        trap_cases = [
            ("byte_at_oob", 'def main() -> int64:\n    return "hi".byte_at(5)\n'),
            ("byte_slice_oob", 'def main() -> int64:\n    return len("hi".byte_slice(2, 1))\n'),
            ("codepoint_at_mid_scalar", 'def main() -> int64:\n    return "é".codepoint_at(1)\n'),
            (
                "codepoint_len_truncated",
                'def main() -> int64:\n    return "é".byte_slice(0, 1).codepoint_len()\n',
            ),
        ]
        env = _python_env()
        with tempfile.TemporaryDirectory() as tmpdir:
            for label, source in trap_cases:
                with self.subTest(case=label):
                    src = Path(tmpdir) / f"{label}.cy"
                    exe = Path(tmpdir) / f"{label}_bin"
                    src.write_text(source, encoding="utf-8")
                    built = subprocess.run(
                        [sys.executable, "-m", "cyc.main", "build", str(src), "-o", str(exe)],
                        capture_output=True,
                        text=True,
                        env=env,
                        check=False,
                    )
                    self.assertEqual(built.returncode, 0, built.stderr)
                    proc = subprocess.run([str(exe)], capture_output=True, check=False)
                    self.assertNotEqual(proc.returncode, 0, f"{label} should trap at runtime")


if __name__ == "__main__":
    unittest.main()
