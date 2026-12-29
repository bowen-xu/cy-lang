"""Integration tests for runtime-kwargs vref receivers and imported container deps."""

from __future__ import annotations

import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_value

_REPO_ROOT = str(Path(__file__).resolve().parents[2])


def _compile_and_run_files(
    files: dict[str, str],
    *,
    entry: str = "case.cy",
    opt_level: int = 0,
) -> tuple[str, int]:
    with tempfile.TemporaryDirectory() as tmpdir:
        for filename, source in files.items():
            file_path = Path(tmpdir) / filename
            _ = file_path.write_text(
                textwrap.dedent(source).lstrip(), encoding="utf-8"
            )
        ir_text = compile_file(
            str(Path(tmpdir) / entry),
            search_paths=[tmpdir, _REPO_ROOT],
            compiled={},
            opt_level=opt_level,
        )
        result = run_linked_main_value(
            ir_text,
            module_name="runtime_kwargs_and_imported_containers",
            opt_level=opt_level,
        )
        return ir_text, result


class RuntimeKwargsAndImportedContainersIntegrationTests(unittest.TestCase):
    """Verify hoisted runtime-kwargs vref receivers and cross-module container deps."""

    def test_runtime_kwargs_vref_field_and_owned_container_receivers_use_zero_cost(
        self,
    ) -> None:
        source = """
            class Runner:
                @interface
                def run(self) -> int64: ...

            class Impl(Runner):
                def run(self) -> int64:
                    raise ValueError
                    return 0

            class Box:
                item: vref[Runner]

                def __init__(self, item: vref[Runner]):
                    self.item = item

            def make_kwargs(p: ref[Impl]) -> dict[str, vref[Runner]]:
                return {"item": vref[Runner](p)}

            def make_tuple_kwargs(
                p: ref[Impl]
            ) -> dict[str, tuple[vref[Runner], vref[Runner]]]:
                return {"items": (vref[Runner](p), vref[Runner](p))}

            def make_list(item: vref[Runner]) -> list[vref[Runner]]:
                return [item]

            def make_dict(item: vref[Runner]) -> dict[int64, vref[Runner]]:
                return {1: item}

            def make_tuple_list(
                items: tuple[vref[Runner], vref[Runner]]
            ) -> list[tuple[vref[Runner], vref[Runner]]]:
                return [items]

            def run_all(p: ref[Impl]) -> int64:
                total: int64 = 0
                try:
                    total = total + new Box(**make_kwargs(p))().item.run()
                except ValueError:
                    total = total + 10
                try:
                    total = total + make_list(**make_kwargs(p))[0].run()
                except ValueError:
                    total = total + 11
                try:
                    total = total + make_dict(**make_kwargs(p))[1].run()
                except ValueError:
                    total = total + 12
                try:
                    total = total + make_tuple_list(**make_tuple_kwargs(p))[0][1].run()
                except ValueError:
                    total = total + 9
                return total

            def main() -> int64:
                p: ref[Impl] = new Impl()
                return run_all(p)
        """
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                ir_text, result = _compile_and_run_files(
                    {"case.cy": source},
                    opt_level=opt_level,
                )
                self.assertNotIn("__cy_legacy_exc_state", ir_text)
                self.assertEqual(result, 42)

    def test_imported_module_function_with_local_callable_list_uses_zero_cost(
        self,
    ) -> None:
        files = {
            "helpers.cy": """
                def consume(f: callable[[int64], int64]) -> int64:
                    values: list[callable[[int64], int64]] = [f]
                    try:
                        return values[0](1)
                    except ValueError:
                        return 42
                    return 0
            """,
            "case.cy": """
                import helpers

                def fail(x: int64) -> int64:
                    raise ValueError
                    return x

                def main() -> int64:
                    return helpers.consume(fail)
            """,
        }
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                ir_text, result = _compile_and_run_files(files, opt_level=opt_level)
                self.assertNotIn("__cy_legacy_exc_state", ir_text)
                self.assertEqual(result, 42)


if __name__ == "__main__":
    _ = unittest.main()
