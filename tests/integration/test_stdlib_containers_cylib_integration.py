"""End-to-end `.cylib` / `.cyd` integration tests for standard-library generic containers."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar, override

from cyc.build_backend import (
    check_in_process_linker_capabilities,
    check_in_process_shared_library_linker_capabilities,
)
from cyc.compiler import compile_file
from cyc.cylib import (
    CylibBuilder,
    CylibBuildRequest,
    open_cyd_for_cylib,
)
from cyc.lljit_loader import load_lljit

__all__: list[str] = ["StdlibContainersCylibIntegrationTests"]

_ROOT = Path(__file__).resolve().parents[2]
_STDLIB_DIR = _ROOT / "stdlib"
_STDLIB_PACKAGES: tuple[tuple[str, str], ...] = (
    ("raw_containers", "raw_containers"),
    ("iterators", "iterators"),
    ("list", "std_list"),
    ("dict", "std_dict"),
    ("set", "std_set"),
)

_COMPREHENSIVE_APP = """\
from std_list import StdList
from std_dict import StdDict, StdDictValues, StdDictItems
from std_set import StdSet
from iterators import StdListIterator, StdDictKeyIterator, StdDictValueIterator, StdDictItemIterator, StdSetIterator

LIVE: int64 = 0
DESTROY_HASH: int64 = 0
FAIL_COPY_ID: int64 = -1
FAIL_HASH_ID: int64 = -1
FAIL_EQ_ID: int64 = -1
FORCE_CONSTANT_HASH: bool = False


class TrackedResource:
    id: int64
    tag: int64

    @overload
    def __init__(self):
        global LIVE
        self.id = 0
        self.tag = 0
        LIVE = LIVE + 1

    @overload
    def __init__(self, id: int64, tag: int64):
        global LIVE
        self.id = id
        self.tag = tag
        LIVE = LIVE + 1

    def __assign__(self, other: cref[TrackedResource]) -> None:
        global LIVE
        if other.id == FAIL_COPY_ID:
            raise ValueError("copy failed")
        if self.id == 0 and self.tag == 0:
            LIVE = LIVE + 1
        self.id = other.id
        self.tag = other.tag

    def __del__(self) -> None:
        global LIVE, DESTROY_HASH
        if self.id != 0 or self.tag != 0:
            DESTROY_HASH = DESTROY_HASH * 31 + self.id
        LIVE = LIVE - 1

    @const
    def __hash__(self) -> int64:
        if self.id == FAIL_HASH_ID:
            raise ValueError("hash failed")
        if FORCE_CONSTANT_HASH:
            return 77
        return self.id * 17 + 3

    @const
    def __eq__(self, other: cref[TrackedResource]) -> bool:
        if self.id == FAIL_EQ_ID or other.id == FAIL_EQ_ID:
            raise ValueError("eq failed")
        return self.id == other.id and self.tag == other.tag


def test_inline_layouts() -> int64:
    if sizeof[StdList[int64]]() != 24:
        return 1
    if sizeof[StdDict[int64, int64]]() != 40:
        return 2
    if sizeof[StdSet[int64]]() != 32:
        return 3
    return 0


def test_list_semantics_slicing_and_iterators() -> int64:
    xs = StdList[int64]()
    xs.reserve(12)
    i: int64 = 0
    while i < 10:
        xs.append(i * 10)
        i = i + 1
    if len(xs) != 10 or xs[0] != 0 or xs[9] != 90:
        return 10

    # Deep copy, self-assignment, and ref(xs[i]) isolation
    ys: StdList[int64] = xs
    xs = xs
    r: ref[int64] = ref(xs[3])
    r() = 333
    if xs[3] != 333 or ys[3] != 30:
        return 11
    if not (333 in xs) or (333 in ys):
        return 12

    # Concatenation
    tail = StdList[int64]()
    tail.append(100)
    tail.append(110)
    combined = ys + tail
    if len(combined) != 12 or combined[10] != 100 or combined[11] != 110:
        return 13

    # Forward and negative-step slicing
    sub = ys[slice(2, 7, 2)]
    if len(sub) != 3 or sub[0] != 20 or sub[1] != 40 or sub[2] != 60:
        return 14
    rev = ys[slice(None, None, -1)]
    if len(rev) != 10 or rev[0] != 90 or rev[9] != 0:
        return 15

    # Self-aliasing slice write: xs[:] = xs
    ys[slice(None, None)] = ys
    if len(ys) != 10 or ys[0] != 0 or ys[9] != 90:
        return 16

    # Extended slice replacement
    repl = StdList[int64]()
    repl.append(101)
    repl.append(102)
    repl.append(103)
    ys[slice(0, 6, 2)] = repl
    if ys[0] != 101 or ys[1] != 10 or ys[2] != 102 or ys[4] != 103:
        return 17

    # Shared-cursor iterator, __next_opt__, StopIteration, and for-in loop
    it1 = ys.__iter__()
    it2: StdListIterator[int64] = it1
    if it1.__next__() != 101 or it2.__next__() != 10:
        return 18

    slot: ptr[int64] = alloc[int64](1)
    sum_rest: int64 = 0
    while it1.__next_opt__(slot):
        sum_rest = sum_rest + slot()
    dealloc(slot)
    if sum_rest != 585:
        return 19

    stopped: int64 = 0
    try:
        _unused = it2.__next__()
    except StopIteration:
        stopped = 1
    if stopped != 1:
        return 20

    sum_for: int64 = 0
    for item in ys:
        sum_for = sum_for + item
    if sum_for != 101 + 10 + 585:
        return 21
    return 0


def _run_list_reverse_destroy_and_self_alias_resources() -> int64:
    global DESTROY_HASH
    rs = StdList[TrackedResource]()
    rs.append(TrackedResource(1, 10))
    rs.append(TrackedResource(2, 20))
    rs.append(TrackedResource(3, 30))
    rs.append(TrackedResource(4, 40))

    # Self-aliasing with non-trivial elements
    rs[slice(None, None)] = rs
    if len(rs) != 4 or rs[0].id != 1 or rs[3].id != 4:
        return 25

    DESTROY_HASH = 0
    empty = StdList[TrackedResource]()
    rs[slice(1, 3)] = empty
    # Destroy order for [1:3] (ids 2, 3) must be reverse: 3 then 2.
    if DESTROY_HASH != 3 * 31 + 2:
        return 26
    if len(rs) != 2 or rs[0].id != 1 or rs[1].id != 4:
        return 27
    return 0


def test_list_reverse_destroy() -> int64:
    global LIVE, DESTROY_HASH
    LIVE = 0
    DESTROY_HASH = 0
    rc = _run_list_reverse_destroy_and_self_alias_resources()
    if rc != 0:
        return rc
    if LIVE != 0:
        return 28
    return 0


def _run_dict_views_iterators_and_rollbacks() -> int64:
    global FAIL_COPY_ID, FAIL_HASH_ID, FAIL_EQ_ID, FORCE_CONSTANT_HASH
    d = StdDict[int64, int64]()
    k: int64 = 0
    while k < 24:
        d[k] = k * 100
        k = k + 1
    if len(d) != 24 or d[15] != 1500:
        return 30

    # Deep copy, self-assignment, and ref(d[k]) isolation
    d2: StdDict[int64, int64] = d
    d = d
    vr: ref[int64] = ref(d[15])
    vr() = 9999
    if d[15] != 9999 or d2[15] != 1500:
        return 31

    # Tombstone removal & repeated insert/remove tombstone recycling
    if not d.remove(15) or d.remove(15):
        return 32
    if len(d) != 23 or (15 in d):
        return 33
    r_idx: int64 = 100
    while r_idx < 140:
        d[r_idx] = r_idx * 2
        if not d.remove(r_idx):
            return 34
        r_idx = r_idx + 1
    d[15] = 1515
    if d[15] != 1515 or len(d) != 24:
        return 35

    # Dict views (values & items) + shared-cursor iterators + __next_opt__
    vals: StdDictValues[int64, int64] = d2.values()
    if len(vals) != 24 or not (1500 in vals) or (9999 in vals):
        return 36
    items: StdDictItems[int64, int64] = d2.items()
    if len(items) != 24 or not ((15, 1500) in items) or ((15, 1501) in items):
        return 37

    kit1: StdDictKeyIterator[int64, int64] = d2.__iter__()
    kit2: StdDictKeyIterator[int64, int64] = kit1
    k_sum: int64 = kit1.__next__() + kit2.__next__()
    k_slot: ptr[int64] = alloc[int64](1)
    while kit1.__next_opt__(k_slot):
        k_sum = k_sum + k_slot()
    dealloc(k_slot)
    if k_sum != 276:
        return 38

    v_sum: int64 = 0
    for v in vals:
        v_sum = v_sum + v
    if v_sum != 27600:
        return 39

    iit1: StdDictItemIterator[int64, int64] = items.__iter__()
    iit2: StdDictItemIterator[int64, int64] = iit1
    first_pair: tuple[int64, int64] = iit1.__next__()
    second_pair: tuple[int64, int64] = iit2.__next__()
    item_sum: int64 = first_pair[0] + first_pair[1] + second_pair[0] + second_pair[1]
    pair_slot: ptr[tuple[int64, int64]] = alloc[tuple[int64, int64]](1)
    while iit1.__next_opt__(pair_slot):
        p: tuple[int64, int64] = pair_slot()
        item_sum = item_sum + p[0] + p[1]
    dealloc(pair_slot)
    if item_sum != 276 + 27600:
        return 40

    # Transactional rehash rollback when __hash__ throws
    td = StdDict[TrackedResource, TrackedResource]()
    td[TrackedResource(1, 1)] = TrackedResource(11, 2)
    td[TrackedResource(2, 1)] = TrackedResource(12, 2)
    td[TrackedResource(3, 1)] = TrackedResource(13, 2)
    td[TrackedResource(4, 1)] = TrackedResource(14, 2)
    td[TrackedResource(5, 1)] = TrackedResource(15, 2)
    FAIL_HASH_ID = 3
    caught_hash: int64 = 0
    try:
        td[TrackedResource(6, 1)] = TrackedResource(16, 2)
    except ValueError:
        caught_hash = 1
    FAIL_HASH_ID = -1
    if caught_hash != 1 or len(td) != 5 or td.contains(TrackedResource(6, 1)):
        return 41
    if td[TrackedResource(1, 1)].id != 11 or td[TrackedResource(5, 1)].id != 15:
        return 42

    # Transactional rehash rollback when __eq__ throws (forced hash collision during rehash)
    FORCE_CONSTANT_HASH = True
    FAIL_EQ_ID = 3
    caught_eq: int64 = 0
    try:
        td[TrackedResource(6, 1)] = TrackedResource(16, 2)
    except ValueError:
        caught_eq = 1
    FAIL_EQ_ID = -1
    FORCE_CONSTANT_HASH = False
    if caught_eq != 1 or len(td) != 5 or td.contains(TrackedResource(6, 1)):
        return 43

    # Mid-insert value copy failure must roll back already-initialized key without leaking
    FAIL_COPY_ID = 77
    caught_val: int64 = 0
    try:
        bad_val = TrackedResource(77, 2)
        td[TrackedResource(7, 1)] = bad_val
    except ValueError:
        caught_val = 1
    FAIL_COPY_ID = -1
    if caught_val != 1 or len(td) != 5 or td.contains(TrackedResource(7, 1)):
        return 44
    return 0


def test_dict_suite() -> int64:
    global LIVE, FAIL_COPY_ID, FAIL_HASH_ID, FAIL_EQ_ID, FORCE_CONSTANT_HASH
    LIVE = 0
    FAIL_COPY_ID = -1
    FAIL_HASH_ID = -1
    FAIL_EQ_ID = -1
    FORCE_CONSTANT_HASH = False
    rc = _run_dict_views_iterators_and_rollbacks()
    if rc != 0:
        return rc
    if LIVE != 0:
        return 45
    return 0


def _run_set_suite() -> int64:
    global FAIL_HASH_ID, FAIL_EQ_ID, FORCE_CONSTANT_HASH
    s = StdSet[TrackedResource]()
    s.add(TrackedResource(10, 2))
    s.add(TrackedResource(20, 2))
    s.add(TrackedResource(30, 2))
    s.add(TrackedResource(30, 2))
    s.add(TrackedResource(40, 2))
    s.add(TrackedResource(50, 2))
    if len(s) != 5:
        return 50

    # Rehash rollback on throwing __hash__
    FAIL_HASH_ID = 20
    caught_h: int64 = 0
    try:
        s.add(TrackedResource(60, 2))
    except ValueError:
        caught_h = 1
    FAIL_HASH_ID = -1
    if caught_h != 1 or len(s) != 5 or s.contains(TrackedResource(60, 2)):
        return 51

    # Rehash rollback on throwing __eq__
    FORCE_CONSTANT_HASH = True
    FAIL_EQ_ID = 20
    caught_e: int64 = 0
    try:
        s.add(TrackedResource(60, 2))
    except ValueError:
        caught_e = 1
    FAIL_EQ_ID = -1
    FORCE_CONSTANT_HASH = False
    if caught_e != 1 or len(s) != 5:
        return 52

    # Self-assignment, deep copy, tombstone remove, and shared-cursor iterator
    s = s
    s_copy: StdSet[TrackedResource] = s
    if not s.remove(TrackedResource(30, 2)) or len(s) != 4 or len(s_copy) != 5:
        return 53

    sit1: StdSetIterator[TrackedResource] = s.__iter__()
    sit2: StdSetIterator[TrackedResource] = sit1
    e1: TrackedResource = sit1.__next__()
    e2: TrackedResource = sit2.__next__()
    id_sum: int64 = e1.id + e2.id
    eslot: ptr[TrackedResource] = alloc[TrackedResource](1)
    while sit1.__next_opt__(eslot):
        id_sum = id_sum + eslot().id
        ptr_destroy[TrackedResource](eslot)
    dealloc(eslot)
    if id_sum != 10 + 20 + 40 + 50:
        return 54
    return 0


def test_set_suite() -> int64:
    global LIVE, FAIL_HASH_ID, FAIL_EQ_ID, FORCE_CONSTANT_HASH
    LIVE = 0
    FAIL_HASH_ID = -1
    FAIL_EQ_ID = -1
    FORCE_CONSTANT_HASH = False
    rc = _run_set_suite()
    if rc != 0:
        return rc
    if LIVE != 0:
        return 55
    return 0


def _run_nested_eh_unwind() -> int64:
    global FAIL_COPY_ID
    outer = StdList[StdDict[int64, StdList[TrackedResource]]]()
    d1 = StdDict[int64, StdList[TrackedResource]]()
    inner1 = StdList[TrackedResource]()
    inner1.append(TrackedResource(7, 1))
    inner1.append(TrackedResource(8, 1))
    inner1.append(TrackedResource(9, 1))
    d1[1] = inner1
    outer.append(d1)

    # Full deep copy & mutation isolation across 3 nested container levels
    cloned: StdList[StdDict[int64, StdList[TrackedResource]]] = outer
    r_inner: ref[StdList[TrackedResource]] = ref(cloned[0][1])
    r_inner().append(TrackedResource(10, 1))
    if len(outer[0][1]) != 3 or len(cloned[0][1]) != 4:
        return 60

    # Fail mid-copy inside 3rd nesting level; zero-cost EH must unwind all partial state
    FAIL_COPY_ID = 8
    caught: int64 = 0
    try:
        failed_copy: StdList[StdDict[int64, StdList[TrackedResource]]] = outer
    except ValueError:
        caught = 1
    FAIL_COPY_ID = -1
    if caught != 1:
        return 61
    if len(outer) != 1 or len(outer[0][1]) != 3 or outer[0][1][2].id != 9:
        return 62
    return 0


def test_nested_eh_no_leak() -> int64:
    global LIVE, FAIL_COPY_ID
    LIVE = 0
    FAIL_COPY_ID = -1
    rc = _run_nested_eh_unwind()
    if rc != 0:
        return rc
    if LIVE != 0:
        return 63
    return 0


def main() -> int64:
    r0 = test_inline_layouts()
    if r0 != 0:
        return r0
    r1 = test_list_semantics_slicing_and_iterators()
    if r1 != 0:
        return r1
    r2 = test_list_reverse_destroy()
    if r2 != 0:
        return r2
    r3 = test_dict_suite()
    if r3 != 0:
        return r3
    r4 = test_set_suite()
    if r4 != 0:
        return r4
    r5 = test_nested_eh_no_leak()
    if r5 != 0:
        return r5
    return 42
"""


def _run_cli(
    args: list[str],
    *,
    cache_dir: Path,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    """Invoke ``python -m cyc.main`` with an isolated ``CY_CACHE_DIR``."""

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


class StdlibContainersCylibIntegrationTests(unittest.TestCase):
    """Verify standalone `.cylib` stdlib containers across LLJIT, AOT, and `.cyd` truncation."""

    _tmp_dir: ClassVar[tempfile.TemporaryDirectory[str] | None] = None
    _pkg_dir: ClassVar[Path]

    @classmethod
    @override
    def setUpClass(cls) -> None:
        super().setUpClass()
        try:
            _ = load_lljit()
        except (OSError, RuntimeError, ImportError) as exc:
            raise unittest.SkipTest(f"lljit backend unavailable: {exc}") from exc

        tmp = tempfile.TemporaryDirectory(prefix="cy-stdlib-containers-")
        cls._tmp_dir = tmp
        pkg_dir = Path(tmp.name) / "pkg"
        pkg_dir.mkdir(parents=True, exist_ok=True)
        cls._pkg_dir = pkg_dir

        builder = CylibBuilder()
        for src_name, mod_name in _STDLIB_PACKAGES:
            staged = pkg_dir / f"{mod_name}.cy"
            _ = shutil.copy2(_STDLIB_DIR / f"{src_name}.cy", staged)
            try:
                result = builder.build(
                    CylibBuildRequest(
                        source_path=str(staged),
                        output_path=str(pkg_dir / f"{mod_name}.cylib"),
                        search_paths=(str(pkg_dir),),
                    )
                )
                assert result.cyi_path is not None and Path(result.cyi_path).exists()
            finally:
                staged.unlink(missing_ok=True)

    @classmethod
    @override
    def tearDownClass(cls) -> None:
        if cls._tmp_dir is not None:
            cls._tmp_dir.cleanup()
            cls._tmp_dir = None
        super().tearDownClass()

    def test_end_to_end_lljit_native_and_caller_ir_truncation(self) -> None:
        """Verify all container invariants in LLJIT and AOT, and caller IR ``declare`` truncation."""

        app_path = self._pkg_dir / "comprehensive_app.cy"
        _ = app_path.write_text(_COMPREHENSIVE_APP, encoding="utf-8")
        cache_dir = self._pkg_dir.parent / "cache_static"

        # 1. Caller IR with externalized dependencies must only declare raw_containers__std_raw_*
        #    and never define or duplicate them per concrete element type T.
        caller_ir = compile_file(
            str(app_path),
            search_paths=[str(self._pkg_dir)],
            externalize_imported_dependencies=True,
        )
        raw_defines = re.findall(
            r'^define\b[^\n]*@"?raw_containers__std_raw_[\w$]+"?\(',
            caller_ir,
            flags=re.MULTILINE,
        )
        raw_declares = re.findall(
            r'^declare\b[^\n]*@"?raw_containers__std_raw_[\w$]+"?\(',
            caller_ir,
            flags=re.MULTILINE,
        )
        self.assertEqual(raw_defines, [])
        self.assertGreaterEqual(len(raw_declares), 15)

        # 2. Execute end-to-end via `cy run` (LLJIT).
        jit_res = _run_cli(["run", str(app_path)], cache_dir=cache_dir, cwd=self._pkg_dir)
        self.assertEqual(jit_res.returncode, 0, jit_res.stderr)
        self.assertIn("exit code: 42", jit_res.stderr)

        # 3. Compile and execute end-to-end via `cy build` (native executable).
        if check_in_process_linker_capabilities().available:
            exe_path = self._pkg_dir.parent / "comprehensive_app_bin"
            build_res = _run_cli(
                ["build", str(app_path), "-o", str(exe_path)],
                cache_dir=cache_dir,
                cwd=self._pkg_dir,
            )
            self.assertEqual(build_res.returncode, 0, build_res.stderr)
            native_run = subprocess.run(
                [str(exe_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(native_run.returncode, 42, native_run.stderr)

    def test_forced_dynamic_cyd_truncation_and_cache_reuse(self) -> None:
        """Verify ``--cylib-dynamic`` truncation, IR declares, and `.cyd` reuse across callers."""

        if not check_in_process_shared_library_linker_capabilities().available:
            self.skipTest("in-process shared-library linker unavailable")

        cache_dir = self._pkg_dir.parent / "cache_dynamic"
        raw_cylib = self._pkg_dir / "raw_containers.cylib"
        list_cylib = self._pkg_dir / "std_list.cylib"

        caller_a = self._pkg_dir / "dyn_caller_a.cy"
        _ = caller_a.write_text(
            """\
from std_list import StdList
from std_dict import StdDict
from std_set import StdSet

def main() -> int64:
    xs = StdList[int64]()
    xs.append(10)
    xs.append(20)
    xs.append(30)
    rev = xs[slice(None, None, -1)]
    d = StdDict[int64, int64]()
    d[1] = rev[0]
    s = StdSet[int64]()
    s.add(12)
    return d[1] + (12 if s.contains(12) else 0)
""",
            encoding="utf-8",
        )
        caller_b = self._pkg_dir / "dyn_caller_b.cy"
        _ = caller_b.write_text(
            """\
from std_list import StdList

def main() -> int64:
    xs = StdList[int64]()
    xs.append(19)
    xs.append(23)
    return xs[0] + xs[1]
""",
            encoding="utf-8",
        )

        # 1. `--cylib-dynamic raw_containers` IR must declare every raw_containers__std_raw_*
        #    and define none, while populating raw_containers's `.cyd`.
        ir_raw = _run_cli(
            ["ir", "--cylib-dynamic", "raw_containers", str(caller_a)],
            cache_dir=cache_dir,
            cwd=self._pkg_dir,
        )
        self.assertEqual(ir_raw.returncode, 0, ir_raw.stderr)
        self.assertNotRegex(ir_raw.stdout, r'(?m)^define\b[^\n]*@"?raw_containers__std_raw_')
        self.assertRegex(ir_raw.stdout, r'(?m)^declare\b[^\n]*@"?raw_containers__std_raw_list_grow')

        run_raw_a = _run_cli(
            ["run", "--cylib-dynamic", "raw_containers", str(caller_a)],
            cache_dir=cache_dir,
            cwd=self._pkg_dir,
        )
        self.assertEqual(run_raw_a.returncode, 0, run_raw_a.stderr)
        self.assertIn("exit code: 42", run_raw_a.stderr)

        raw_cyds = list((cache_dir / "cyd").rglob("raw_containers.cyd"))
        self.assertEqual(len(raw_cyds), 1)
        raw_idx_a = open_cyd_for_cylib(str(raw_cyds[0]), str(raw_cylib))

        run_raw_b = _run_cli(
            ["run", "--cylib-dynamic", "raw_containers", str(caller_b)],
            cache_dir=cache_dir,
            cwd=self._pkg_dir,
        )
        self.assertEqual(run_raw_b.returncode, 0, run_raw_b.stderr)
        self.assertIn("exit code: 42", run_raw_b.stderr)
        raw_idx_b = open_cyd_for_cylib(str(raw_cyds[0]), str(raw_cylib))
        self.assertEqual(set(raw_idx_b.chunks), set(raw_idx_a.chunks))

        # 2. `--cylib-dynamic std_list` truncates generic StdList[int64] into std_list.cyd
        #    and reuses the exact same compiled chunk across caller_a and caller_b.
        ir_list = _run_cli(
            ["ir", "--cylib-dynamic", "std_list", str(caller_a)],
            cache_dir=cache_dir,
            cwd=self._pkg_dir,
        )
        self.assertEqual(ir_list.returncode, 0, ir_list.stderr)
        self.assertNotRegex(ir_list.stdout, r'(?m)^define\b[^\n]*@"?std_list__StdList__int64__')
        self.assertRegex(ir_list.stdout, r'(?m)^declare\b[^\n]*@"?std_list__StdList__int64__')

        run_list_a = _run_cli(
            ["run", "--cylib-dynamic", "std_list", str(caller_a)],
            cache_dir=cache_dir,
            cwd=self._pkg_dir,
        )
        self.assertEqual(run_list_a.returncode, 0, run_list_a.stderr)
        self.assertIn("exit code: 42", run_list_a.stderr)

        list_cyds = list((cache_dir / "cyd").rglob("std_list.cyd"))
        self.assertEqual(len(list_cyds), 1)
        list_idx_a = open_cyd_for_cylib(str(list_cyds[0]), str(list_cylib))
        self.assertEqual(len(list_idx_a.chunks), 1)

        run_list_b = _run_cli(
            ["run", "--cylib-dynamic", "std_list", str(caller_b)],
            cache_dir=cache_dir,
            cwd=self._pkg_dir,
        )
        self.assertEqual(run_list_b.returncode, 0, run_list_b.stderr)
        self.assertIn("exit code: 42", run_list_b.stderr)
        list_idx_b = open_cyd_for_cylib(str(list_cyds[0]), str(list_cylib))
        self.assertEqual(set(list_idx_b.chunks), set(list_idx_a.chunks))

    def test_bounds_and_slice_traps(self) -> None:
        """Verify runtime traps for step==0, mismatched extended slice length, and OOB access."""

        cache_dir = self._pkg_dir.parent / "cache_traps"
        trap_cases: dict[str, str] = {
            "slice_step_zero": """\
from std_list import StdList
def main() -> int64:
    xs = StdList[int64]()
    xs.append(1)
    xs.append(2)
    bad = xs[slice(0, 2, 0)]
    return len(bad)
""",
            "extended_slice_len_mismatch": """\
from std_list import StdList
def main() -> int64:
    xs = StdList[int64]()
    xs.append(1)
    xs.append(2)
    xs.append(3)
    xs.append(4)
    repl = StdList[int64]()
    repl.append(99)
    xs[slice(0, 4, 2)] = repl
    return len(xs)
""",
            "list_oob": """\
from std_list import StdList
def main() -> int64:
    xs = StdList[int64]()
    xs.append(1)
    return xs[5]
""",
            "dict_missing_key": """\
from std_dict import StdDict
def main() -> int64:
    d = StdDict[int64, int64]()
    d[1] = 10
    return d[99]
""",
        }
        for name, source in trap_cases.items():
            with self.subTest(case=name):
                src_path = self._pkg_dir / f"trap_{name}.cy"
                _ = src_path.write_text(source, encoding="utf-8")
                res = _run_cli(["run", str(src_path)], cache_dir=cache_dir, cwd=self._pkg_dir)
                self.assertNotEqual(res.returncode, 0, f"{name} unexpectedly succeeded")
                self.assertNotIn("exit code:", res.stderr)


if __name__ == "__main__":
    _ = unittest.main()
