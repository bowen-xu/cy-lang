"""验证活动异常清理与正常清理期间析构抛异常的 Python 风格 unraisable 契约。"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from cyc.support import link_support_into_module

_ROOT = Path(__file__).resolve().parents[2]

_TRACE_IR = """\
declare i64 @write(i32, ptr, i64)
declare ptr @_ZSt13set_terminatePFvvE(ptr)
declare void @abort() noreturn

define void @trace__mark(i64 %event) {
entry:
  %install = icmp eq i64 %event, 1
  br i1 %install, label %set, label %emit
set:
  %prior = call ptr @_ZSt13set_terminatePFvvE(ptr @probe_handler)
  br label %emit
emit:
  %v = trunc i64 %event to i8
  %c = add i8 %v, 48
  %b = alloca i8
  store i8 %c, ptr %b
  %n = call i64 @write(i32 1, ptr %b, i64 1)
  ret void
}
define void @probe_handler() noreturn {
  call void @trace__mark(i64 5)
  call void @abort()
  unreachable
}
"""


def _run_traced(
    directory: Path, source_text: str, backend: str, optimization: int
) -> subprocess.CompletedProcess[str]:
    """在隔离子进程中运行带事件与 terminate handler 探针的 Cy 程序。"""

    source = directory / "main.cy"
    _ = source.write_text(textwrap.dedent(source_text).lstrip(), encoding="utf-8")
    _ = (directory / "trace.cy").write_text(
        "def mark(event: int64):\n    pass\n",
        encoding="utf-8",
    )
    ir = compile_file(
        str(source),
        search_paths=[str(directory), str(_ROOT)],
        externalize_imported_dependencies=True,
        opt_level=optimization,
    )
    linked = link_support_into_module(
        ir, dependency_ir_modules=[_TRACE_IR], opt_level=optimization
    )
    ir_path = directory / "traced.ll"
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
    executable = directory / "traced_program"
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
        [str(executable)], capture_output=True, text=True, check=False, timeout=30
    )


_TUPLE_PROGRAM = """
from trace import mark

armed: bool = False

class Bomb:
    def __init__(self, code: int64, fail: bool):
        self.code = code
        self.fail = fail
    def __del__(self):
        if armed:
            mark(self.code)
            if self.fail:
                raise RuntimeError("tuple")

def make_pair() -> tuple[Bomb, Bomb]:
    return (Bomb(3, SECOND_FAIL), Bomb(2, True))

def run() -> int64:
    global armed
    items = make_pair()
    armed = True
    if ACTIVE:
        mark(1)
        raise ValueError("first")
    return 0

def main() -> int64:
    try:
        run()
    except RuntimeError:
        mark(4)
        return 100
    except ValueError:
        mark(6)
        return 30
    return 19
"""

_CONTAINER_PROGRAM = """
from trace import mark

armed: bool = False

class Item:
    def __init__(self, code: int64, fail: bool):
        self.code = code
        self.fail = fail
    def __hash__(self) -> int64:
        return self.code
    def __eq__(self, other: cref[Item]) -> bool:
        return self.code == other.code
    def __del__(self):
        if armed:
            mark(self.code)
            if self.fail:
                raise RuntimeError("item")

CONTAINER_FACTORY

def run() -> int64:
    global armed
    items = make_items()
    armed = True
    mark(1)
    raise ValueError("first")

def main() -> int64:
    try:
        run()
    except RuntimeError:
        mark(4)
        return 100
    except ValueError:
        mark(6)
        return 30
    return 19
"""

_CLOSURE_PROGRAM = """
from trace import mark

armed: bool = False

class Cap:
    def __init__(self, code: int64, fail: bool):
        self.code = code
        self.fail = fail
    def __del__(self):
        if armed:
            mark(self.code)
            if self.fail:
                raise RuntimeError("cap")

def make_closure() -> callable[[], int64]:
    first = Cap(2, True)
    second = Cap(3, False)
    def keep() -> int64:
        return first.code + second.code
    return keep

def run() -> int64:
    global armed
    fn = make_closure()
    armed = True
    mark(1)
    if ACTIVE:
        raise ValueError("first")
    return fn()

def main() -> int64:
    try:
        run()
    except RuntimeError:
        mark(4)
        return 100
    except ValueError:
        mark(6)
        return 30
    return 19
"""

_FINALLY_PROGRAM = """
from trace import mark

class Bomb:
    def __init__(self, code: int64, fail: bool):
        self.code = code
        self.fail = fail
    def __del__(self):
        mark(self.code)
        if self.fail:
            raise RuntimeError("finally_dtor")

def run() -> int64:
    earlier = Bomb(3, False)
    later = Bomb(2, True)
    try:
        mark(1)
        raise ValueError("first")
    finally:
        FINALLY_BODY

def main() -> int64:
    try:
        run()
    except TypeError:
        mark(7)
        return 77
    except RuntimeError:
        mark(4)
        return 100
    except ValueError:
        mark(6)
        return 30
    return 19
"""


@pytest.mark.skipif(
    sys.platform != "darwin", reason="事件探针使用 macOS Itanium C++ ABI"
)
@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
@pytest.mark.parametrize(
    ("active", "second_fail", "expected_output", "expected_code", "expected_reports"),
    (
        ("False", "False", "23", 19, 1),
        ("True", "False", "1236", 30, 1),
        ("False", "True", "123", 19, 2),
    ),
)
def test_tuple_active_unwind_and_second_throw_contract(
    tmp_path: Path,
    optimization: int,
    backend: str,
    active: str,
    second_fail: str,
    expected_output: str,
    expected_code: int,
    expected_reports: int,
) -> None:
    """验证 tuple 析构在正常单次/二次异常与活动异常下按序清理、报告 unraisable 且不触发 terminate。"""

    source = _TUPLE_PROGRAM.replace("ACTIVE", active).replace(
        "SECOND_FAIL", second_fail
    )
    if active == "False" and second_fail == "True":
        # 安装 terminate 探针，证明连续两个成员析构抛异常都不会触发 std::terminate。
        source = source.replace("    armed = True", "    armed = True\n    mark(1)")
    result = _run_traced(tmp_path, source, backend, optimization)
    assert result.stdout == expected_output, (result.returncode, result.stderr)
    assert result.returncode == expected_code, result.stderr
    assert (
        result.stderr
        == "Exception ignored in: Bomb.__del__\nRuntimeError: tuple\n"
        * expected_reports
    )


@pytest.mark.skipif(
    sys.platform != "darwin", reason="事件探针使用 macOS Itanium C++ ABI"
)
@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
@pytest.mark.parametrize(
    ("container_factory", "ordered", "expected_reports"),
    (
        (
            "def make_items() -> list[Item]:\n    return [Item(3, False), Item(2, True)]",
            True,
            1,
        ),
        (
            "def make_items() -> dict[int64, Item]:\n    return {1: Item(3, True), 2: Item(2, True)}",
            False,
            2,
        ),
        (
            "def make_items() -> dict[Item, int64]:\n    return {Item(2, True): 1, Item(3, True): 2}",
            False,
            2,
        ),
        (
            "def make_items() -> set[Item]:\n    return {Item(2, True), Item(3, True)}",
            False,
            2,
        ),
    ),
)
def test_containers_report_unraisable_and_preserve_outer_exception(
    tmp_path: Path,
    optimization: int,
    backend: str,
    container_factory: str,
    ordered: bool,
    expected_reports: int,
) -> None:
    """list、dict value/key 与 set 元素在活动异常中析构再抛时报告 unraisable、完成全部清理并保留原异常。"""

    source = _CONTAINER_PROGRAM.replace("CONTAINER_FACTORY", container_factory)
    result = _run_traced(tmp_path, source, backend, optimization)
    assert "4" not in result.stdout, (result.stdout, result.stderr)
    assert "5" not in result.stdout, (result.stdout, result.stderr)
    if ordered:
        assert result.stdout == "1236", (result.returncode, result.stderr)
    else:
        # 无论哈希桶先销毁哪一项，所有元素都必须完成析构且外层 ValueError 保持完整。
        assert result.stdout in ("1236", "1326"), (result.returncode, result.stderr)
    assert result.returncode == 30, result.stderr
    assert (
        result.stderr
        == "Exception ignored in: Item.__del__\nRuntimeError: item\n"
        * expected_reports
    )


@pytest.mark.skipif(
    sys.platform != "darwin", reason="事件探针使用 macOS Itanium C++ ABI"
)
@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_closure_capture_release_reports_unraisable_and_preserves_outer_exception(
    tmp_path: Path,
    optimization: int,
    backend: str,
) -> None:
    """活动异常期间 closure 捕获析构再抛必须报告 unraisable、继续释放后续捕获并保留原异常。"""

    source = _CLOSURE_PROGRAM.replace("ACTIVE", "True")
    result = _run_traced(tmp_path, source, backend, optimization)
    assert result.stdout == "1236", (result.returncode, result.stderr)
    assert result.returncode == 30, result.stderr
    assert result.stderr == "Exception ignored in: Cap.__del__\nRuntimeError: cap\n"


@pytest.mark.skipif(
    sys.platform != "darwin", reason="事件探针使用 macOS Itanium C++ ABI"
)
@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
@pytest.mark.parametrize(
    ("finally_body", "expected_output", "expected_code"),
    (
        ("mark(8)", "18236", 30),
        ('mark(8)\n        raise TypeError("override")', "18237", 77),
    ),
)
def test_finally_outgoing_cleanup_reports_unraisable_and_preserves_active_exception(
    tmp_path: Path,
    optimization: int,
    backend: str,
    finally_body: str,
    expected_output: str,
    expected_code: int,
) -> None:
    """finally 结束后的 outgoing cleanup 中析构抛异常时报告 unraisable、继续清理并保留活动异常。"""

    source = _FINALLY_PROGRAM.replace("FINALLY_BODY", finally_body)
    result = _run_traced(tmp_path, source, backend, optimization)
    assert result.stdout == expected_output, (result.returncode, result.stderr)
    assert result.returncode == expected_code, result.stderr
    assert (
        result.stderr
        == "Exception ignored in: Bomb.__del__\nRuntimeError: finally_dtor\n"
    )


@pytest.mark.skipif(
    sys.platform != "darwin", reason="事件探针使用 macOS Itanium C++ ABI"
)
@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_finally_user_override_preserves_override_semantics(
    tmp_path: Path,
    optimization: int,
    backend: str,
) -> None:
    """finally 用户代码主动抛新异常替代原异常时，正常析构后仍进入外层新异常处理器。"""

    source = """
    from trace import mark

    class Quiet:
        def __init__(self, code: int64):
            self.code = code
        def __del__(self):
            mark(self.code)

    def run() -> int64:
        q = Quiet(2)
        try:
            mark(1)
            raise ValueError("first")
        finally:
            mark(8)
            raise TypeError("override")

    def main() -> int64:
        try:
            run()
        except TypeError:
            mark(7)
            return 77
        except ValueError:
            mark(6)
            return 30
        return 19
    """
    result = _run_traced(tmp_path, source, backend, optimization)
    assert result.stdout == "1827", (result.returncode, result.stderr)
    assert result.returncode == 77, result.stderr
