"""Interpreter recursion headroom for compiling deeply nested programs."""

from __future__ import annotations

import sys
import tempfile
import unittest
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import cyc.hir.modules
from cyc.compiler import compile_file
from cyc.grammar.lexer import parse
from cyc.hir.builder import HirBuilder
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirFunction, HirModule
from cyc.recursion_limit import ensure_recursion_headroom

__all__: list[str] = ["RecursionHeadroomTests"]

# CPython's default. The compiler raises the limit of a process that loads a module or
# compiles, so a test that is about the default has to restore it first.
_DEFAULT_LIMIT: int = 1000


class RecursionHeadroomTests(unittest.TestCase):
    """Verify compiler recursion headroom management and O(1) HirBuilder stack depth."""

    def test_loading_a_module_raises_the_recursion_limit(self) -> None:
        """Verify loading a module raises CPython's default recursion limit."""
        with _recursion_limit(_DEFAULT_LIMIT):
            _ = _load(_call_chain_program(depth=2))
            self.assertGreaterEqual(sys.getrecursionlimit(), 100_000)

    def test_a_limit_the_process_chose_is_kept(self) -> None:
        """Verify an explicitly higher process recursion limit is preserved."""
        with _recursion_limit(1_000_000):
            ensure_recursion_headroom()
            self.assertEqual(sys.getrecursionlimit(), 1_000_000)

    def test_compiling_asks_for_the_headroom_itself(self) -> None:
        """Verify compile_file requests recursion headroom independently of module load."""
        # The loader's own request is turned off. Loading this program overflows at the
        # default limit, so a compile that relied on the loader fails here.
        with (
            _recursion_limit(_DEFAULT_LIMIT),
            mock.patch.object(cyc.hir.modules, "ensure_recursion_headroom"),
        ):
            _ = _compile(_call_chain_program(depth=60))
            self.assertGreaterEqual(sys.getrecursionlimit(), 100_000)

    def test_programs_deeper_than_the_default_limit_compile(self) -> None:
        """Verify deep call expressions and function chains load from default limit."""
        # At the default limit, building the HIR of 14 nested calls overflows, and so does
        # inferring a chain of 29 functions.
        with _recursion_limit(_DEFAULT_LIMIT):
            for label, program in (
                ("nested calls", _nested_call_program(depth=60)),
                ("call chain", _call_chain_program(depth=60)),
            ):
                with self.subTest(label):
                    module = _load(program)
                    self.assertTrue(
                        any(
                            isinstance(decl, HirFunction) and decl.name == "main"
                            for decl in module.declarations
                        )
                    )

    def test_hir_builder_stays_within_default_limit_at_3000_levels(self) -> None:
        """Verify HirBuilder lowers 3,000 nested calls without raising the 1,000 limit."""
        # ANTLR's generated recursive-descent parser uses headroom during CST parsing,
        # while HirBuilder itself builds 3,000+ nested levels in O(1) Python frames.
        program = _nested_call_program(depth=3000)
        with _recursion_limit(200_000):
            tree = parse(program)
        with _recursion_limit(_DEFAULT_LIMIT):
            module = HirBuilder("main").visit(tree)
            self.assertIsInstance(module, HirModule)

    def test_a_deep_program_compiles_to_ir_from_the_default_limit(self) -> None:
        """Verify full compilation to LLVM IR succeeds from the default limit."""
        # The stages after loading overflow at the default limit as well: lowering a chain
        # of 90 functions, or 130 nested calls, does not fit in 1,000 frames.
        with _recursion_limit(_DEFAULT_LIMIT):
            for label, program in (
                ("nested calls", _nested_call_program(depth=150)),
                ("call chain", _call_chain_program(depth=120)),
            ):
                with self.subTest(label):
                    self.assertIn("define i64 @main(", _compile(program))


@contextmanager
def _recursion_limit(limit: int) -> Generator[None, None, None]:
    """Run a block with the interpreter recursion limit set to ``limit``."""

    original = sys.getrecursionlimit()
    sys.setrecursionlimit(limit)
    try:
        yield
    finally:
        sys.setrecursionlimit(original)


def _load(program: str) -> HirModule:
    """Load ``program`` as the only module of a temporary directory."""

    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "main.cy"
        _ = source.write_text(program, encoding="utf-8")
        return load_semantic_hir(str(source), search_paths=[tmpdir])


def _compile(program: str) -> str:
    """Compile ``program`` as the only module of a temporary directory."""

    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "main.cy"
        _ = source.write_text(program, encoding="utf-8")
        return compile_file(str(source))


def _nested_call_program(depth: int) -> str:
    return (
        "def g(x: int64) -> int64:\n"
        "    return x + 1\n"
        "\n"
        "\n"
        "def main() -> int64:\n"
        "    x: int64 = 3\n"
        f"    return {'g(' * depth}x{')' * depth}\n"
    )


def _call_chain_program(depth: int) -> str:
    lines = [
        f"def f{index}(x: int64) -> int64:\n    return f{index + 1}(x) + 1\n"
        for index in range(depth)
    ]
    lines.append(f"def f{depth}(x: int64) -> int64:\n    return x\n")
    lines.append("def main() -> int64:\n    return f0(1)\n")
    return "\n".join(lines)


if __name__ == "__main__":
    _ = unittest.main()
