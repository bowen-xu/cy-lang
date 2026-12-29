"""Integration tests for owned container parameters across @interface vref and type_object calls."""

from __future__ import annotations

import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_value

_REPO_ROOT = str(Path(__file__).resolve().parents[2])


def _compile_and_run(source: str, *, opt_level: int = 0) -> int:
    with tempfile.TemporaryDirectory() as tmpdir:
        source_path = Path(tmpdir) / "case.cy"
        _ = source_path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir_text = compile_file(
            str(source_path),
            search_paths=[tmpdir, _REPO_ROOT],
            compiled={},
            opt_level=opt_level,
        )
        return run_linked_main_value(
            ir_text,
            module_name="interface_owned_container_dispatch",
            opt_level=opt_level,
        )


class InterfaceOwnedContainerDispatchIntegrationTests(unittest.TestCase):
    """Verify closed container parameter resolution and ownership transfer on interface calls."""

    def test_type_object_static_call_transfers_owned_list_on_normal_and_unwind_paths(
        self,
    ) -> None:
        source = """
            live_items: int64 = 0

            class Item:
                val: int64

                def __init__(self, val: int64 = 0):
                    global live_items
                    self.val = val
                    live_items = live_items + 1

                def __assign__(self, other: cref[Item]) -> None:
                    global live_items
                    self.val = other.val
                    live_items = live_items + 1

                def __del__(self):
                    global live_items
                    live_items = live_items - 1

            class Boom(Exception):
                code: int64

                def __init__(self, code: int64):
                    self.code = code

            class Counter:
                @interface
                @staticmethod
                def count(values: list[Item], should_fail: bool) -> int64: ...

            class Box(Counter):
                @staticmethod
                def count(values: list[Item], should_fail: bool) -> int64:
                    if should_fail:
                        raise Boom(17)
                    return len(values) + values[0].val + values[1].val

            def call_counter(T: type[Counter], fail: bool) -> int64:
                return T.count([Item(10), Item(20)], fail)

            def main() -> int64:
                ok = call_counter(Box, False)
                caught: int64 = 0
                try:
                    call_counter(Box, True)
                except Boom as err:
                    caught = err.code
                return ok + caught + live_items * 1000
        """
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                self.assertEqual(_compile_and_run(source, opt_level=opt_level), 49)

    def test_type_object_static_call_supports_list_and_dict_of_clean_callables(
        self,
    ) -> None:
        source = """
            class Runner:
                @interface
                @staticmethod
                def run_list(fns: list[callable[[int64], int64]], x: int64) -> int64: ...

                @interface
                @staticmethod
                def run_dict(fns: dict[int64, callable[[int64], int64]], x: int64) -> int64: ...

            class Worker(Runner):
                @staticmethod
                def run_list(fns: list[callable[[int64], int64]], x: int64) -> int64:
                    fn = fns[0]
                    return fn(x)

                @staticmethod
                def run_dict(fns: dict[int64, callable[[int64], int64]], x: int64) -> int64:
                    fn = fns[1]
                    return fn(x)

            def inc(x: int64) -> int64:
                return x + 1

            def dbl(x: int64) -> int64:
                return x * 2

            def invoke(T: type[Runner]) -> int64:
                xs: list[callable[[int64], int64]] = [inc]
                table: dict[int64, callable[[int64], int64]] = {1: dbl}
                return T.run_list(xs, 20) + T.run_dict(table, 11)

            def main() -> int64:
                return invoke(Worker)
        """
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                self.assertEqual(_compile_and_run(source, opt_level=opt_level), 43)

    def test_vref_interface_methods_transfer_nested_owned_containers_without_double_free(
        self,
    ) -> None:
        source = """
            live_tokens: int64 = 0

            class Token:
                code: int64

                def __init__(self, code: int64 = 0):
                    global live_tokens
                    self.code = code
                    live_tokens = live_tokens + 1

                def __assign__(self, other: cref[Token]) -> None:
                    global live_tokens
                    self.code = other.code
                    live_tokens = live_tokens + 1

                def __del__(self):
                    global live_tokens
                    live_tokens = live_tokens - 1

            class Boom(Exception):
                code: int64

                def __init__(self, code: int64):
                    self.code = code

            class Consumer:
                @interface
                def use(
                    self,
                    nested: list[list[Token]],
                    mapping: dict[int64, list[Token]],
                    tags: set[int64],
                    should_fail: bool
                ) -> int64: ...

            class Impl(Consumer):
                bias: int64

                def __init__(self, bias: int64):
                    self.bias = bias

                def use(
                    self,
                    nested: list[list[Token]],
                    mapping: dict[int64, list[Token]],
                    tags: set[int64],
                    should_fail: bool
                ) -> int64:
                    if should_fail:
                        raise Boom(13)
                    return (
                        self.bias
                        + nested[0][0].code
                        + mapping[1][0].code
                        + len(tags)
                    )

            def dispatch(pair: tuple[vref[Consumer], int64], fail: bool) -> int64:
                return pair[0].use(
                    [[Token(5)]],
                    {1: [Token(8)]},
                    {10, 20},
                    fail
                ) + pair[1]

            def main() -> int64:
                impl = Impl(3)
                consumer: vref[Consumer] = vref[Consumer](impl)
                holder: tuple[vref[Consumer], int64] = (consumer, 4)
                ok = dispatch(holder, False)
                caught: int64 = 0
                try:
                    dispatch(holder, True)
                except Boom as err:
                    caught = dispatch(holder, False) + err.code
                return ok + caught + live_tokens * 1000
        """
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                self.assertEqual(_compile_and_run(source, opt_level=opt_level), 57)

    def test_vref_protocol_supports_tuple_list_and_dict_clean_callable_params(
        self,
    ) -> None:
        source = """
            def inc(x: int64) -> int64:
                return x + 1

            def fail(x: int64) -> int64:
                raise ValueError
                return x

            class Runner(Protocol):
                @interface
                def run(
                    self,
                    funcs: tuple[callable[[int64], int64]],
                    fallbacks: list[callable[[int64], int64]],
                    handlers: dict[int64, callable[[int64], int64]]
                ) -> int64: ...

            class Impl(Runner):
                def run(
                    self,
                    funcs: tuple[callable[[int64], int64]],
                    fallbacks: list[callable[[int64], int64]],
                    handlers: dict[int64, callable[[int64], int64]]
                ) -> int64:
                    first = funcs[0](1)
                    fallbacks[0](first)
                    return handlers[1](41)

            def handle(runner: vref[Runner]) -> int64:
                try:
                    return runner.run((inc,), [fail], {1: inc})
                except ValueError:
                    return 42
                return 0

            def main() -> int64:
                impl = Impl()
                runner: vref[Runner] = vref[Runner](impl)
                return handle(runner)
        """
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                self.assertEqual(_compile_and_run(source, opt_level=opt_level), 42)


if __name__ == "__main__":
    _ = unittest.main()
