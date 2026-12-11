"""Verify Python-style non-throwing ``__del__`` semantics under LLJIT and native O0/O2."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from cyc.support import link_support_into_module
from tests.integration.ref_model_helpers import compile_source
from tests.llvm_ir_assertions import extract_ir_function as ir_function

_ROOT = Path(__file__).resolve().parents[2]


def _run_program(
    directory: Path,
    source_text: str,
    backend: str,
    optimization: int,
) -> subprocess.CompletedProcess[str]:
    """Compile and run a Cy program in an isolated subprocess, returning its exit code and stdout/stderr."""

    source = directory / "main.cy"
    _ = source.write_text(textwrap.dedent(source_text).lstrip(), encoding="utf-8")
    ir = compile_file(
        str(source),
        search_paths=[str(directory), str(_ROOT)],
        externalize_imported_dependencies=True,
        opt_level=optimization,
    )
    linked = link_support_into_module(ir, opt_level=optimization)
    ir_path = directory / "program.ll"
    _ = ir_path.write_text(linked, encoding="utf-8")
    if backend == "jit":
        runner = (
            "import sys; from pathlib import Path; "
            "from cyc.lljit_loader import load_lljit; "
            "ir = Path(sys.argv[1]).read_text(encoding='utf-8'); "
            "result = load_lljit().run_ir(ir, opt_level=int(sys.argv[2]), "
            "entry_symbol='main', require_eh=True); "
            "raise SystemExit(int(result) % 256)"
        )
        return subprocess.run(
            [sys.executable, "-c", runner, str(ir_path), str(optimization)],
            cwd=_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    if not check_in_process_linker_capabilities().available:
        pytest.skip("当前平台不支持进程内原生链接")
    executable = directory / "program"
    build_script = (
        "import sys; from pathlib import Path; "
        "from cyc.support import compile_to_exe; "
        "ir = Path(sys.argv[3]).read_text(encoding='utf-8'); "
        "compile_to_exe(sys.argv[1], sys.argv[2], main_ir=ir, "
        "opt_level=int(sys.argv[4]))"
    )
    built = subprocess.run(
        [
            sys.executable,
            "-c",
            build_script,
            str(source),
            str(executable),
            str(ir_path),
            str(optimization),
        ],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert built.returncode == 0, built.stderr
    return subprocess.run(
        [str(executable)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_direct_and_empty_message_unraisable_stderr_format(
    tmp_path: Path, backend: str, optimization: int
) -> None:
    """Verify that both non-empty and empty-message exceptions at __del__ exit format to stderr in CPython style without escaping."""

    source = """
    class DirectThrow:
        def __init__(self, with_msg: bool):
            self.with_msg = with_msg

        def __del__(self):
            if self.with_msg:
                raise ValueError("boom")
            raise ValueError()

    def trigger() -> int64:
        a = DirectThrow(True)
        b = DirectThrow(False)
        return 7

    def main() -> int64:
        try:
            return trigger()
        except ValueError:
            return 99
    """
    result = _run_program(tmp_path, source, backend, optimization)
    assert result.returncode == 7, result.stderr
    assert result.stderr == (
        "Exception ignored in: DirectThrow.__del__\n"
        "ValueError\n"
        "Exception ignored in: DirectThrow.__del__\n"
        "ValueError: boom\n"
    )


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_unrestricted_destructor_features_work_end_to_end(
    tmp_path: Path, backend: str, optimization: int
) -> None:
    """Verify that print, managed-object construction, runtime callable, vref, del, and try/finally are allowed inside __del__."""

    source = """
    events: int64 = 0

    class Helper:
        def __init__(self, step: int64):
            self.step = step

        def __del__(self):
            global events
            events = events * 10 + self.step

    class Speaker:
        @interface
        def speak(self) -> int64:
            return 0

    class RealSpeaker(Speaker):
        def __init__(self):
            pass

        def speak(self) -> int64:
            global events
            events = events * 10 + 3
            return 3

    def make_callback() -> callable[[int64], int64]:
        def cb(x: int64) -> int64:
            global events
            events = events * 10 + x
            return x
        return cb

    class RichDestructor:
        def __init__(self):
            pass

        def __del__(self):
            global events
            print("rich_dtor")
            local_owned = Helper(1)
            heap_owned = new Helper(2)
            del heap_owned
            s = RealSpeaker()
            vr: vref[Speaker] = vref[Speaker](s)
            spoke = vr.speak()
            fn = make_callback()
            cb_res = fn(4)
            try:
                raise ValueError("caught_inside")
            except ValueError:
                events = events * 10 + 5
            try:
                raise RuntimeError("escapes_finally")
            finally:
                events = events * 10 + 6

    def run_once():
        r = RichDestructor()

    def main() -> int64:
        run_once()
        return events % 100
    """
    result = _run_program(tmp_path, source, backend, optimization)
    # Order: del heap_owned (2) -> vr.speak (3) -> fn(4) -> caught_inside (5)
    # -> finally (6) -> local_owned.__del__ (1) => last two digits are 61
    assert result.stdout == "rich_dtor\n"
    assert result.returncode == 61, (result.returncode, result.stderr)
    assert result.stderr == (
        "Exception ignored in: RichDestructor.__del__\n"
        "RuntimeError: escapes_finally\n"
    )


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_active_unwind_and_nested_rethrow_preserve_outer_exception(
    tmp_path: Path, backend: str, optimization: int
) -> None:
    """Verify that destructors containing unmatched try/except rethrows during active unwind or inside an outer except block do not corrupt the outer exception."""

    source = """
    trace: int64 = 0

    class Good:
        def __init__(self, tag: int64):
            self.tag = tag

        def __del__(self):
            global trace
            trace = trace * 10 + self.tag

    def inner_unmatched():
        try:
            raise RuntimeError("in_dtor")
        except TypeError:
            global trace
            trace = 999

    class Bad:
        def __init__(self):
            pass

        def __del__(self):
            global trace
            trace = trace * 10 + 2
            inner_unmatched()

    def trigger_active():
        g = Good(1)
        b = Bad()
        raise ValueError("outer")

    def trigger_inside_except():
        try:
            raise ValueError("kept_across_except_dtor")
        except ValueError:
            b = Bad()
            raise

    def main() -> int64:
        ok: int64 = 0
        try:
            trigger_active()
        except ValueError as e:
            if e.message == "outer":
                ok = ok + 10
        try:
            trigger_inside_except()
        except ValueError as e2:
            if e2.message == "kept_across_except_dtor":
                ok = ok + 20
        # trace: Bad(2), Good(1), then second Bad(2) => 212; ok == 30
        if trace == 212:
            return ok
        return trace % 100
    """
    result = _run_program(tmp_path, source, backend, optimization)
    assert result.returncode == 30, (result.returncode, result.stderr)
    expected_block = (
        "Exception ignored in: Bad.__del__\n"
        "RuntimeError: in_dtor\n"
    )
    assert result.stderr == expected_block * 2


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_user_exception_payload_and_recursive_throwing_destructor(
    tmp_path: Path, backend: str, optimization: int
) -> None:
    """Verify that when __del__ raises a user exception with a managed field whose own __del__ also raises, both are reported and the field is cleaned up."""

    source = """
    field_cleaned: int64 = 0

    class Leaf:
        def __init__(self):
            pass

        def __del__(self):
            global field_cleaned
            field_cleaned = field_cleaned + 1

    class MyError(Exception):
        leaf: Leaf

        def __init__(self):
            self.leaf = Leaf()

        def __del__(self):
            raise TypeError("from_my_error")

    class Holder:
        def __init__(self):
            pass

        def __del__(self):
            raise MyError()

    def run_once():
        h = Holder()

    def main() -> int64:
        run_once()
        return field_cleaned
    """
    result = _run_program(tmp_path, source, backend, optimization)
    assert result.returncode == 1, (result.returncode, result.stderr)
    assert result.stderr == (
        "Exception ignored in: Holder.__del__\n"
        "MyError\n"
        "Exception ignored in: MyError.__del__\n"
        "TypeError: from_my_error\n"
    )


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_containers_aggregates_closures_del_and_globals_complete_cleanup(
    tmp_path: Path, backend: str, optimization: int
) -> None:
    """Verify that list/dict/set/tuple/array/variant/closure/del and module globals continue cleaning up remaining items after a destructor exception."""

    source = """
    cleaned: int64 = 0

    class Item:
        def __init__(self, tag: int64, boom: bool):
            self.tag = tag
            self.boom = boom

        def __del__(self):
            global cleaned
            cleaned = cleaned + 1
            if self.boom:
                raise RuntimeError("item_boom")

        def __hash__(self) -> int64:
            return self.tag

        def __eq__(self, other: cref[Item]) -> bool:
            return self.tag == other.tag

    def make_closure(x: Item) -> callable[[], int64]:
        def inner() -> int64:
            return x.tag
        return inner

    def run_all():
        items: list[Item] = [Item(1, False), Item(2, True)]
        mapping: dict[int64, Item] = {1: Item(3, False), 2: Item(4, True)}
        bag: set[Item] = {Item(5, False), Item(6, True)}
        pair: tuple[Item, Item] = (Item(7, False), Item(8, True))
        arr: array[Item, 2] = array[Item, 2]([Item(9, False), Item(10, True)])
        v: variant[Item, int64] = Item(11, True)
        fn = make_closure(Item(12, True))
        tag_val = fn()
        p = new Item(13, True)
        del p

    global_first: Item = Item(100, False)
    global_second: Item = Item(101, True)

    def main() -> int64:
        run_all()
        if cleaned >= 13:
            return 42
        return cleaned
    """
    result = _run_program(tmp_path, source, backend, optimization)
    assert result.returncode == 42, (result.returncode, result.stderr)
    # 7 booms in run_all + 1 global_second (__cy_module_fini) = 8 reports
    report = "Exception ignored in: Item.__del__\nRuntimeError: item_boom\n"
    assert result.stderr.count(report) >= 8, result.stderr


def test_clean_destructor_has_zero_wrapper_and_no_active_unwind_or_terminate_ir() -> None:
    """Verify that non-throwing __del__ incurs zero wrapper overhead and the module emits neither _active_unwind nor cy_terminate."""

    _, clean_ir = compile_source(
        """
        counter: int64 = 0

        class Clean:
            def __init__(self):
                pass

            def __del__(self):
                global counter
                counter = counter + 1

        def main() -> int64:
            c = Clean()
            return counter
        """
    )
    dtor_ir = ir_function(clean_ir, "Clean____del__")
    assert "personality" not in dtor_ir
    assert "__cy_dtor_body__" not in clean_ir
    assert "__cy_report_unraisable_exception" not in clean_ir
    assert "@write" not in clean_ir
    assert 'call void @"cy_terminate"' not in clean_ir
    assert "call void @cy_terminate" not in clean_ir
    assert "cy_eh_enter_active_unwind(" not in clean_ir or "call " not in clean_ir.split("cy_eh_enter_active_unwind")[0].splitlines()[-1]
    assert not any(
        line.startswith("define ") and "_active_unwind" in line
        for line in clean_ir.splitlines()
    )

    _, throwing_ir = compile_source(
        """
        class Throwing:
            def __init__(self):
                pass

            def __del__(self):
                raise ValueError("oops")

        def caller() -> int64:
            t = Throwing()
            return 1

        def main() -> int64:
            return caller()
        """
    )
    caller_ir = ir_function(throwing_ir, "caller")
    wrapper_ir = ir_function(throwing_ir, "Throwing____del__")
    assert "personality" not in caller_ir
    assert (
        'call void @"Throwing____del__"' in caller_ir
        or "call void @Throwing____del__" in caller_ir
    )
    assert 'invoke void @"Throwing____del__"' not in caller_ir
    assert "invoke void @Throwing____del__" not in caller_ir
    assert (
        'invoke void @"__cy_dtor_body__Throwing____del__"' in wrapper_ir
        or "invoke void @__cy_dtor_body__Throwing____del__" in wrapper_ir
    )
    assert (
        'call void @"__cy_report_unraisable_exception"' in wrapper_ir
        or "call void @__cy_report_unraisable_exception" in wrapper_ir
    )
    assert 'call void @"cy_terminate"' not in throwing_ir
    assert "call void @cy_terminate" not in throwing_ir
    assert not any(
        line.startswith("define ") and "_active_unwind" in line
        for line in throwing_ir.splitlines()
    )


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_nonthrowing_destructor_observes_committed_global_overwrite_and_slice(
    tmp_path: Path, backend: str, optimization: int
) -> None:
    """Verify that a non-throwing user __del__ observes the committed new value during both whole-global assignment and slice replacement."""

    source = """
    observed_overwrite: int64 = -1
    observed_slice: int64 = -1
    stage: int64 = 0
    items: list[Watcher] = []
    local_alias: ref[list[Watcher]] = None

    class Watcher:
        tag: int64

        def __init__(self, tag: int64):
            self.tag = tag

        def __del__(self):
            global observed_overwrite
            global observed_slice
            if stage == 1 and local_alias != None:
                observed_overwrite = len(local_alias())
            elif stage == 2:
                observed_slice = len(items)

    def main() -> int64:
        global stage
        global items
        global local_alias
        local_items: list[Watcher] = [Watcher(1)]
        local_alias = ref(local_items)
        stage = 1
        local_items = [Watcher(2), Watcher(3)]
        local_alias = None
        items = [Watcher(4)]
        stage = 2
        items[:] = []
        stage = 0
        if observed_overwrite == 2 and observed_slice == 0:
            return 42
        return observed_overwrite * 10 + observed_slice
    """
    result = _run_program(tmp_path, source, backend, optimization)
    assert result.stderr == ""
    assert result.returncode == 42
