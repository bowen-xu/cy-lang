"""Integration tests for nested reference/cref elements in stdlib containers and calls."""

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
            module_name="nested_ref_cref_integration",
            opt_level=opt_level,
        )


class NestedRefCrefContainersIntegrationTests(unittest.TestCase):
    """Verify cref[ref[T]] and cref[cref[T]] materialization across container and call sites."""

    def test_dict_and_list_with_ref_values_preserve_pointer_indirection(self) -> None:
        result = _compile_and_run("""
            class Box:
                code: int64

                def __init__(self, code: int64):
                    self.code = code

            def read_borrowed_ref(slot: cref[ref[Box]]) -> int64:
                return slot()().code

            def main() -> int64:
                first: ref[Box] = new Box(19)
                second: ref[Box] = new Box(23)
                literal_map: dict[int64, ref[Box]] = {1: first}
                assigned_map: dict[int64, ref[Box]] = {}
                assigned_map[2] = second
                items: list[ref[Box]] = [first]
                items.append(second)
                direct = read_borrowed_ref(first)
                explicit = read_borrowed_ref(cref(second))
                return (
                    literal_map[1]().code
                    + assigned_map[2]().code
                    + items[0]().code
                    + items[1]().code
                    + direct
                    + explicit
                )
        """)
        self.assertEqual(result, 19 + 23 + 19 + 23 + 19 + 23)

    def test_except_payload_ref_non_escaping_local_containers_execute_cleanly(self) -> None:
        result = _compile_and_run("""
            class MyError(Exception):
                code: int64

                def __init__(self, code: int64):
                    self.code = code

            def handled() -> int64:
                try:
                    raise MyError(19)
                except MyError as e:
                    alias = e
                    xs = [e]
                    pushed: list[ref[MyError]] = []
                    pushed.append(e)
                    rebound: list[ref[MyError]] = []
                    rebound.append(e)
                    rebound_first = rebound[0]().code
                    rebound = []
                    mapping = {1: e}
                    assigned: dict[int64, ref[MyError]] = {}
                    assigned[1] = e
                    nested = ((alias,),)
                    by_alias = alias.code
                    by_list = xs[0]().code
                    by_pushed = pushed[0]().code
                    by_dict = mapping[1]().code
                    by_assigned = assigned[1]().code
                    by_tuple = nested[0][0]().code
                    return (
                        by_alias
                        + by_list
                        + by_pushed
                        + by_dict
                        + by_assigned
                        + by_tuple
                        + rebound_first
                    )
                return 0

            def main() -> int64:
                return handled()
        """)
        self.assertEqual(result, 133)

    def test_dict_and_list_with_cref_callable_elements_preserve_clean_abi(self) -> None:
        result = _compile_and_run("""
            def inc(x: int64) -> int64:
                return x + 1

            def read_list(slots: list[ref[callable[[int64], int64]]]) -> int64:
                return slots[0]()(20)

            def read_dict(slots: dict[int64, cref[callable[[int64], int64]]]) -> int64:
                fn = slots[1]()
                return fn(21)

            def main() -> int64:
                fn: callable[[int64], int64] = inc
                refs: list[ref[callable[[int64], int64]]] = [ref(fn)]
                crefs: dict[int64, cref[callable[[int64], int64]]] = {1: cref(fn)}
                return read_list(refs) + read_dict(crefs)
        """)
        self.assertEqual(result, 43)


if __name__ == "__main__":
    _ = unittest.main()
