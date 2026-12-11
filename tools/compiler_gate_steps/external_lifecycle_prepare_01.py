"""Stage implementation for a compiler gate."""

from __future__ import annotations

import textwrap
from functools import partial
from pathlib import Path
from typing import cast

from tools.compiler_gate_probe_contract import compile_gate_file_with_provider
from tools.compiler_gate_sources import read_gate_source
from tools.compiler_gate_state import CompilerGateState

__all__: list[str] = []


def run(state: CompilerGateState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider

    root = cast(Path, state.root)

    # Checks in this gate for declarations, call, and resume lock the legacy typed-pointer IR shape.
    # Inject the test Adapter explicitly so the production native opaque-pointer backend does not alter audit semantics.
    state.compile_file = partial(
        compile_gate_file_with_provider,
        ir_backend_provider=create_test_ir_backend_provider(),
    )
    state.mir_functions_source = read_gate_source(root, "cyc/mir/functions.py")

    def method_source(source: str, name: str) -> str:
        """Provide tool-layer method_source operations."""
        start = source.find(f"    def {name}(")
        if start < 0:
            return ""
        end = source.find("\n    def ", start + 1)
        return source[start:] if end < 0 else source[start:end]

    state.method_source = method_source
    state.type_support_source = state.method_source(
        state.mir_functions_source, "_type_supports_zero_cost_fast_path"
    )
    state.runtime_container_element_source = state.method_source(
        state.mir_functions_source,
        "_runtime_container_element_supports_zero_cost_fast_path",
    )
    state.variant_member_support_source = state.method_source(
        state.mir_functions_source, "_variant_member_supports_zero_cost_fast_path"
    )
    state.dependency_source = textwrap.dedent(
        "\n        released: int64 = 0\n\n        class Box:\n            value: "
        + "int64\n\n            def __init__(self, value: int64):\n              "
        + "  self.value = value\n\n            def __hash__(self) -> int64:\n    "
        + "            return self.value\n\n            def __eq__(self, other: cref[Box]) "
        + "-> bool:\n                return self.value == other.value\n\n        "
        + "    def __del__(self):\n                global released\n             "
        + "   released = released + self.value\n\n        def make_nested(value: "
        + "int64) -> list[dict[int64, Box]]:\n            return [{1: Box(value)}]\n\n "
        + "       def make_list_tuple(value: int64) -> list[tuple[Box]]:\n       "
        + "     return [(Box(value),)]\n\n        def make_dict_list(value: int64) "
        + "-> dict[int64, list[Box]]:\n            return {1: [Box(value)]}\n\n  "
        + "      def make_dict_variant_list(value: int64) -> dict[int64, variant[list[Box], "
        + "int64]]:\n            return {1: variant[list[Box], int64]([Box(value)])}\n\n "
        + "       def make_tuple_set(value: int64) -> tuple[set[Box]]:\n         "
        + "   return ({Box(value)},)\n\n        def make_tuple_dict_list(value: int64) "
        + "-> tuple[dict[int64, list[Box]]]:\n            return ({1: [Box(value)]},)\n\n "
        + "       def make_array(value: int64) -> array[list[Box], 1]:\n         "
        + "   return array[list[Box], 1]([[Box(value)]])\n\n        def make_variant(value: "
        + "int64) -> variant[Box, int64]:\n            return variant[Box, int64](Box(value))\n\n "
        + "       def make_variant_list(value: int64) -> variant[list[Box], int64]:\n "
        + "           return variant[list[Box], int64]([Box(value)])\n        "
    ).lstrip()
    state.dependency_module_global_source = textwrap.dedent(
        "\n        released: int64 = 0\n\n        class Box:\n            def __init__(self):\n "
        + "               global released\n                released = 17\n\n     "
        + "       def __del__(self):\n                global released\n          "
        + "      released = released + 1\n\n        global_box: Box = Box()\n    "
        + "    "
    ).lstrip()
    state.dependency_module_global_executable_source = textwrap.dedent(
        "\n        from dep import released\n\n        def main() -> int64:\n  "
        + "          return released\n        "
    ).lstrip()
    state.dependency_module_global_fini_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_throwing_fini_source = textwrap.dedent(
        "\n        class Box:\n            def __init__(self):\n               "
        + ' pass\n\n            def __del__(self):\n                raise RuntimeError("module '
        + 'fini ran")\n\n        global_box: Box = Box()\n        '
    ).lstrip()
    state.dependency_module_global_container_fini_source = textwrap.dedent(
        "\n        class Box:\n            def __init__(self):\n               "
        + ' pass\n\n            def __del__(self):\n                raise RuntimeError("module '
        + 'list fini ran")\n\n        items: list[Box] = [Box()]\n        '
    ).lstrip()
    state.dependency_module_global_container_fini_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_container_rollback_source = textwrap.dedent(
        "\n        class Box:\n            def __init__(self):\n               "
        + ' pass\n\n            def __del__(self):\n                raise RuntimeError("container '
        + 'rollback ran")\n\n        class Fails:\n            def __init__(self):\n '
        + '               raise RuntimeError("boom")\n\n        items: list[Box] '
        + "= [Box()]\n        second: Fails = Fails()\n        "
    ).lstrip()
    state.dependency_module_global_container_rollback_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_dict_list_fini_source = textwrap.dedent(
        "\n        class Box:\n            def __init__(self):\n               "
        + ' pass\n\n            def __del__(self):\n                raise RuntimeError("dict '
        + 'list fini ran")\n\n        items: dict[int64, list[Box]] = {1: [Box()]}\n '
        + "       "
    ).lstrip()
    state.dependency_module_global_dict_list_fini_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_dict_list_rollback_source = textwrap.dedent(
        "\n        class Box:\n            def __init__(self):\n               "
        + ' pass\n\n            def __del__(self):\n                raise RuntimeError("dict '
        + 'list rollback ran")\n\n        class Fails:\n            def __init__(self):\n '
        + '               raise RuntimeError("boom")\n\n        items: dict[int64, '
        + "list[Box]] = {1: [Box()]}\n        second: Fails = Fails()\n        "
    ).lstrip()
    state.dependency_module_global_dict_list_rollback_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_variant_list_fini_source = textwrap.dedent(
        "\n        class Box:\n            def __init__(self):\n               "
        + ' pass\n\n            def __del__(self):\n                raise RuntimeError("variant '
        + 'list fini ran")\n\n        item: variant[list[Box], int64] = variant[list[Box], '
        + "int64]([Box()])\n        "
    ).lstrip()
    state.dependency_module_global_variant_list_fini_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_variant_list_rollback_source = textwrap.dedent(
        "\n        class Box:\n            def __init__(self):\n               "
        + ' pass\n\n            def __del__(self):\n                raise RuntimeError("variant '
        + 'list rollback ran")\n\n        class Fails:\n            def __init__(self):\n '
        + '               raise RuntimeError("boom")\n\n        item: variant[list[Box], '
        + "int64] = variant[list[Box], int64]([Box()])\n        second: Fails = Fails()\n "
        + "       "
    ).lstrip()
    state.dependency_module_global_variant_list_rollback_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
