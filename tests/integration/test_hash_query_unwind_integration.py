"""Verify callback exceptions and enclosing cleanup for read-only lookups on hash containers."""

from __future__ import annotations

import signal
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from cyc.support import link_support_into_module

_ROOT = Path(__file__).resolve().parents[2]


def _source(container: str, query: str, failure: str) -> str:
    failure_mode = 1 if failure == "hash" else 2
    return textwrap.dedent(
        f"""
        failure_mode: int64 = 0
        hash_calls: int64 = 0
        equal_calls: int64 = 0
        destroyed: int64 = 0

        class Guard:
            def __init__(self):
                pass
            def __del__(self):
                global destroyed
                destroyed = destroyed + 1

        class Key:
            def __init__(self, value: int64):
                self.value = value
            def __hash__(self) -> int64:
                global hash_calls
                hash_calls = hash_calls + 1
                if failure_mode == 1:
                    raise ValueError("hash")
                return 1
            def __eq__(self, other: cref[Key]) -> bool:
                global equal_calls
                equal_calls = equal_calls + 1
                if failure_mode == 2:
                    raise ValueError("equal")
                return self.value == other.value

        def read() -> int64:
            global failure_mode, hash_calls, equal_calls
            guard = Guard()
            key = Key(1)
            {container}
            hash_calls = 0
            equal_calls = 0
            failure_mode = {failure_mode}
            {query}
            return 0

        def main() -> int64:
            try:
                read()
            except ValueError:
                if destroyed == 1 and hash_calls == 1 and equal_calls == {failure_mode - 1}:
                    return 42
                return 100 + destroyed * 10 + hash_calls * 2 + equal_calls
            return 1
        """
    ).lstrip()


def _run_jit(
    source: Path, optimization: int, directory: Path, *, gate: str | None = None
) -> subprocess.CompletedProcess[str]:
    ir = compile_file(
        str(source),
        search_paths=[str(directory), str(_ROOT)],
        opt_level=optimization,
        typeflow_return_gate=gate,
    )
    ir_path = directory / "module.ll"
    _ = ir_path.write_text(ir, encoding="utf-8")
    runner = (
        "import sys; from pathlib import Path; "
        "from tests.integration.lljit_execution_helpers import run_linked_main_value; "
        "ir = Path(sys.argv[1]).read_text(encoding='utf-8'); "
        "result = run_linked_main_value(ir, entry_symbol='main', opt_level=int(sys.argv[2])); "
        "raise SystemExit(result % 256)"
    )
    return subprocess.run(
        [sys.executable, "-c", runner, str(ir_path), str(optimization)],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def _run_native(
    source: Path,
    optimization: int,
    directory: Path,
    *,
    dependency_source_imports: bool = False,
) -> subprocess.CompletedProcess[str]:
    if not check_in_process_linker_capabilities().available:
        pytest.skip("当前平台不支持进程内原生链接")
    executable = directory / "program"
    dependency_flags = (
        ["--dependency-source-imports"] if dependency_source_imports else []
    )
    built = subprocess.run(
        [
            sys.executable,
            "-m",
            "cyc.main",
            "build",
            *dependency_flags,
            f"-O{optimization}",
            str(source),
            "-o",
            str(executable),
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


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
@pytest.mark.parametrize("failure", ("hash", "equality"))
@pytest.mark.parametrize(
    ("container", "query"),
    (
        ("values: dict[Key, int64] = {key: 42}", "return values[key]"),
        ("values: dict[Key, int64] = {key: 42}", "result = values.contains(key)"),
        ("values: dict[Key, int64] = {key: 42}", "result = key in values"),
        ("values: dict[Key, int64] = {key: 42}", "result = key not in values"),
        ("values: set[Key] = {key}", "result = values.contains(key)"),
        ("values: set[Key] = {key}", "result = key in values"),
        ("values: set[Key] = {key}", "result = key not in values"),
    ),
)
def test_hash_query_unwinds_and_cleans_outer_scope(
    tmp_path: Path,
    optimization: int,
    backend: str,
    failure: str,
    container: str,
    query: str,
) -> None:
    """Lookup callback exceptions propagate across functions, cleaning up constructed locals exactly once."""
    source = tmp_path / "main.cy"
    _ = source.write_text(_source(container, query, failure), encoding="utf-8")
    result = (
        _run_jit(source, optimization, tmp_path)
        if backend == "jit"
        else _run_native(source, optimization, tmp_path)
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("gate", ("off", "audit", "enforce", "apply"))
def test_hash_query_unwind_under_typeflow_gates(tmp_path: Path, gate: str) -> None:
    """TypeFlow mode must not alter callback exceptions or enclosing cleanup."""
    source = tmp_path / "main.cy"
    _ = source.write_text(
        _source(
            "values: dict[Key, int64] = {key: 42}",
            "result = values.contains(key)",
            "hash",
        ),
        encoding="utf-8",
    )
    result = _run_jit(source, 0, tmp_path, gate=gate)
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("container_kind", ("dict", "set"))
@pytest.mark.parametrize("failure", ("hash", "equality"))
@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_borrowed_hash_query_uses_runtime_callback_unwind(
    tmp_path: Path, container_kind: str, failure: str, optimization: int, backend: str
) -> None:
    """Containers borrowed across functions propagate exceptions via their runtime callbacks and clean up local values."""
    container_type = "dict[Key, int64]" if container_kind == "dict" else "set[Key]"
    initializer = "{key: 42}" if container_kind == "dict" else "{key}"
    source = tmp_path / "main.cy"
    _ = source.write_text(
        textwrap.dedent(
            f"""
            mode: int64 = 0
            destroyed: int64 = 0
            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
            class Key:
                def __init__(self):
                    pass
                def __hash__(self) -> int64:
                    if mode == 1:
                        raise ValueError("hash")
                    return 1
                def __eq__(self, other: cref[Key]) -> bool:
                    if mode == 2:
                        raise ValueError("equal")
                    return True
            def read(values: cref[{container_type}], key: cref[Key]) -> bool:
                guard = Guard()
                return values.contains(key)
            def main() -> int64:
                global mode
                key = Key()
                values: {container_type} = {initializer}
                mode = {1 if failure == "hash" else 2}
                try:
                    read(values, key)
                except ValueError:
                    if destroyed == 1:
                        return 42
                return 0
            """
        ).lstrip(),
        encoding="utf-8",
    )
    result = (
        _run_jit(source, optimization, tmp_path)
        if backend == "jit"
        else _run_native(source, optimization, tmp_path)
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_imported_borrowed_dict_uses_runtime_callback(
    tmp_path: Path, optimization: int, backend: str
) -> None:
    """Callback exception semantics are preserved when containers are constructed across modules and borrowed for lookups."""
    modules = {
        "model": """
            class Key:
                def __init__(self, fail: bool):
                    self.fail = fail
                def __hash__(self) -> int64:
                    if self.fail:
                        raise ValueError("hash")
                    return 1
                def __eq__(self, other: cref[Key]) -> bool:
                    return True
        """,
        "producer": """
            from model import Key
            def make() -> dict[Key, int64]:
                key = Key(False)
                return {key: 42}
        """,
        "consumer": """
            from model import Key
            destroyed: int64 = 0
            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
            def read(values: cref[dict[Key, int64]], key: cref[Key]) -> bool:
                guard = Guard()
                return values.contains(key)
            def count() -> int64:
                return destroyed
        """,
        "main": """
            from model import Key
            from producer import make
            from consumer import read, count
            def main() -> int64:
                values = make()
                key = Key(True)
                try:
                    read(values, key)
                except ValueError:
                    if count() == 1:
                        return 42
                    return 100 + count()
                return 0
        """,
    }
    for name, content in modules.items():
        _ = (tmp_path / f"{name}.cy").write_text(
            textwrap.dedent(content).lstrip(), encoding="utf-8"
        )
    source = tmp_path / "main.cy"
    result = (
        _run_jit(source, optimization, tmp_path)
        if backend == "jit"
        else _run_native(source, optimization, tmp_path, dependency_source_imports=True)
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_hash_query_cleanup_may_catch_destructor_internal_exception(
    tmp_path: Path, optimization: int, backend: str
) -> None:
    """Exceptions caught inside a destructor must not interrupt propagation of the original lookup exception."""
    source = tmp_path / "main.cy"
    _ = source.write_text(
        textwrap.dedent(
            """
            failure: bool = False
            destroyed: int64 = 0
            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    try:
                        raise RuntimeError("internal")
                    except RuntimeError:
                        destroyed = destroyed + 1
            class Key:
                def __init__(self):
                    pass
                def __hash__(self) -> int64:
                    if failure:
                        raise ValueError("hash")
                    return 1
                def __eq__(self, other: cref[Key]) -> bool:
                    return True
            def read() -> int64:
                global failure
                guard = Guard()
                key = Key()
                values: dict[Key, int64] = {key: 42}
                failure = True
                return values[key]
            def main() -> int64:
                try:
                    read()
                except ValueError:
                    if destroyed == 1:
                        return 42
                return 0
            """
        ).lstrip(),
        encoding="utf-8",
    )
    result = (
        _run_jit(source, optimization, tmp_path)
        if backend == "jit"
        else _run_native(source, optimization, tmp_path)
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_hash_query_double_unwind_reports_unraisable_and_preserves_outer_exception(
    tmp_path: Path, optimization: int, backend: str
) -> None:
    """A destructor raising during an active lookup exception reports Python unraisable to stderr and keeps propagating the original exception."""
    source = tmp_path / "main.cy"
    _ = source.write_text(
        textwrap.dedent(
            """
            failure: bool = False
            class Bomb:
                def __init__(self):
                    pass
                def __del__(self):
                    raise RuntimeError("destructor")
            class Key:
                def __init__(self):
                    pass
                def __hash__(self) -> int64:
                    if failure:
                        raise ValueError("hash")
                    return 1
                def __eq__(self, other: cref[Key]) -> bool:
                    return True
            def read() -> int64:
                global failure
                bomb = Bomb()
                key = Key()
                values: dict[Key, int64] = {key: 42}
                failure = True
                return values[key]
            def main() -> int64:
                try:
                    read()
                except RuntimeError:
                    return 100
                except ValueError:
                    return 30
                return 19
            """
        ).lstrip(),
        encoding="utf-8",
    )
    result = (
        _run_jit(source, optimization, tmp_path)
        if backend == "jit"
        else _run_native(source, optimization, tmp_path)
    )
    assert result.returncode == 30, result.stderr
    assert (
        result.stderr
        == "Exception ignored in: Bomb.__del__\nRuntimeError: destructor\n"
    )


_TRACE_IR = """\
declare i64 @write(i32, ptr, i64)
declare ptr @_ZSt13set_terminatePFvvE(ptr)
declare void @_ZSt9terminatev() noreturn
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
define void @trace__terminate() noreturn {
  call void @_ZSt9terminatev()
  unreachable
}
define void @trace__abort() noreturn {
  call void @abort()
  unreachable
}
define void @probe_handler() noreturn {
  call void @trace__mark(i64 5)
  call void @abort()
  unreachable
}
"""

_TRACE_PROGRAM = """\
from trace import mark
failure: bool = False
class Quiet:
    def __init__(self):
        pass
    def __del__(self):
        mark(3)
class Bomb:
    def __init__(self):
        pass
    def __del__(self):
        mark(2)
        raise RuntimeError("destructor")
class Key:
    def __init__(self):
        pass
    def __hash__(self) -> int64:
        if failure:
            mark(1)
            raise ValueError("hash")
        return 1
    def __eq__(self, other: cref[Key]) -> bool:
        return True
def read() -> int64:
    global failure
    quiet = Quiet()
    bomb = Bomb()
    key = Key()
    values: dict[Key, int64] = {key: 42}
    failure = FAILURE
    return values[key]
def main() -> int64:
    try:
        read()
    except RuntimeError:
        mark(4)
        return 100
    except ValueError:
        mark(6)
        return 30
    return 19
"""


def _run_traced_program(
    directory: Path, source_text: str, backend: str, optimization: int
) -> subprocess.CompletedProcess[str]:
    """Swap in test marker implementations in externalized dependencies while keeping production compiler interfaces unchanged."""
    source = directory / "main.cy"
    _ = source.write_text(source_text, encoding="utf-8")
    _ = (directory / "trace.cy").write_text(
        "def mark(event: int64):\n    pass\ndef terminate():\n    pass\ndef abort():\n    pass\n",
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


@pytest.mark.skipif(
    sys.platform != "darwin", reason="事件探针使用 macOS Itanium C++ ABI"
)
@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_hash_query_double_unwind_reports_unraisable_and_runs_remaining_cleanup(
    tmp_path: Path, optimization: int, backend: str
) -> None:
    """A destructor exception during an active exception must report unraisable to stderr, run remaining cleanups, and preserve the original exception."""
    result = _run_traced_program(
        tmp_path, _TRACE_PROGRAM.replace("FAILURE", "True"), backend, optimization
    )
    assert result.stdout == "1236", (result.returncode, result.stderr)
    assert result.returncode == 30, result.stderr
    assert (
        result.stderr
        == "Exception ignored in: Bomb.__del__\nRuntimeError: destructor\n"
    )


@pytest.mark.skipif(
    sys.platform != "darwin", reason="事件探针使用 macOS Itanium C++ ABI"
)
@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
@pytest.mark.parametrize(
    ("source_text", "expected_output", "expected_returncode", "expected_stderr"),
    (
        (
            _TRACE_PROGRAM.replace("FAILURE", "False"),
            "23",
            19,
            "Exception ignored in: Bomb.__del__\nRuntimeError: destructor\n",
        ),
        (
            (
                "from trace import mark, terminate\ndef main() -> int64:\n"
                "    mark(1)\n    mark(2)\n    terminate()\n    return 19\n"
            ),
            "125",
            -signal.SIGABRT,
            "",
        ),
        (
            (
                "from trace import abort\ndef main() -> int64:\n"
                "    abort()\n    return 19\n"
            ),
            "",
            -signal.SIGABRT,
            "",
        ),
    ),
)
def test_hash_query_terminate_event_controls(
    tmp_path: Path,
    optimization: int,
    backend: str,
    source_text: str,
    expected_output: str,
    expected_returncode: int,
    expected_stderr: str,
) -> None:
    """Verify that unraisable destructor reports on normal exit, explicit terminate, and early abort are distinguishable."""
    result = _run_traced_program(tmp_path, source_text, backend, optimization)
    assert result.stdout == expected_output, result.stderr
    assert result.returncode == expected_returncode, result.stderr
    assert result.stderr == expected_stderr


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_missing_dict_key_still_aborts(
    tmp_path: Path, optimization: int, backend: str
) -> None:
    """Missing keys still follow the runtime termination contract without being caught by exception handlers."""
    source = tmp_path / "main.cy"
    _ = source.write_text(
        textwrap.dedent(
            """
            def main() -> int64:
                values: dict[int64, int64] = {1: 42}
                try:
                    return values[2]
                except Exception:
                    return 5
            """
        ).lstrip(),
        encoding="utf-8",
    )
    result = (
        _run_jit(source, optimization, tmp_path)
        if backend == "jit"
        else _run_native(source, optimization, tmp_path)
    )
    assert result.returncode == -signal.SIGABRT, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_successful_hash_queries_preserve_results(
    tmp_path: Path, optimization: int, backend: str
) -> None:
    """Normal lookups and negations do not mutate existing container values."""
    source = tmp_path / "main.cy"
    _ = source.write_text(
        textwrap.dedent(
            """
            class Key:
                def __init__(self, value: int64):
                    self.value = value
                def __hash__(self) -> int64:
                    return 1
                def __eq__(self, other: cref[Key]) -> bool:
                    return self.value == other.value
            def main() -> int64:
                key = Key(1)
                missing = Key(2)
                values: dict[Key, int64] = {key: 42}
                members: set[Key] = {key}
                if values.contains(key) and key in values and missing not in values:
                    if members.contains(key) and key in members and missing not in members:
                        return values[key]
                return 0
            """
        ).lstrip(),
        encoding="utf-8",
    )
    result = (
        _run_jit(source, optimization, tmp_path)
        if backend == "jit"
        else _run_native(source, optimization, tmp_path)
    )
    assert result.returncode == 42, result.stderr


@pytest.mark.parametrize("optimization", (0, 2))
@pytest.mark.parametrize("backend", ("jit", "native"))
def test_hash_query_keeps_try_and_outer_locals_alive_until_function_exit(
    tmp_path: Path, optimization: int, backend: str
) -> None:
    """When a sibling handler in function scope catches an exception, try-block and enclosing user objects are not destroyed early and clean up together at function exit."""
    source = tmp_path / "main.cy"
    _ = source.write_text(
        textwrap.dedent(
            """
            failure: bool = False
            destroyed: int64 = 0
            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
            class Key:
                def __init__(self):
                    pass
                def __hash__(self) -> int64:
                    if failure:
                        raise ValueError("hash")
                    return 1
                def __eq__(self, other: cref[Key]) -> bool:
                    return True
            def read() -> int64:
                global failure
                outer = Guard()
                key = Key()
                values: dict[Key, int64] = {key: 42}
                try:
                    inner = Guard()
                    failure = True
                    result = values.contains(key)
                except ValueError:
                    if destroyed != 0:
                        return 0
                return 21
            def main() -> int64:
                result = read()
                if result == 21 and destroyed == 2:
                    return 42
                return 0
            """
        ).lstrip(),
        encoding="utf-8",
    )
    result = (
        _run_jit(source, optimization, tmp_path)
        if backend == "jit"
        else _run_native(source, optimization, tmp_path)
    )
    assert result.returncode == 42, result.stderr
