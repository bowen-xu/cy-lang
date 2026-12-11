"""Stage implementation for a compiler gate."""

from __future__ import annotations

import textwrap

from tools.compiler_gate_state import CompilerGateState

__all__: list[str] = []


def run(state: CompilerGateState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    state.unwind_tuple_dict_list_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_tuple_dict_list, released\n\n     "
        + '   def fail() -> int64:\n            raise RuntimeError("boom")\n     '
        + "       return 0\n\n        def consume(values: tuple[dict[int64, list[Box]]]) "
        + "-> int64:\n            fail()\n            return 0\n\n        def main() "
        + "-> int64:\n            try:\n                consume(make_tuple_dict_list(41))\n "
        + "           except RuntimeError:\n                return released\n    "
        + "        return 0\n        "
    ).lstrip()
    state.normal_array_source = textwrap.dedent(
        "\n        from dep import Box, make_array, released\n\n        def scope() "
        + "-> int64:\n            values = make_array(41)\n            return 0\n\n "
        + "       def main() -> int64:\n            scope()\n            return released\n "
        + "       "
    ).lstrip()
    state.unwind_array_source = textwrap.dedent(
        "\n        from dep import Box, make_array, released\n\n        def fail() "
        + '-> int64:\n            raise RuntimeError("boom")\n            return '
        + "0\n\n        def scope() -> int64:\n            values = make_array(41)\n "
        + "           fail()\n            return 0\n\n        def main() -> int64:\n "
        + "           try:\n                scope()\n            except RuntimeError:\n "
        + "               return released\n            return 0\n        "
    ).lstrip()
    state.normal_array_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_array, released\n\n        def consume(values: "
        + "array[list[Box], 1]) -> int64:\n            return 0\n\n        def main() "
        + "-> int64:\n            consume(make_array(41))\n            return released\n "
        + "       "
    ).lstrip()
    state.unwind_array_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_array, released\n\n        def fail() "
        + '-> int64:\n            raise RuntimeError("boom")\n            return '
        + "0\n\n        def consume(values: array[list[Box], 1]) -> int64:\n     "
        + "       fail()\n            return 0\n\n        def main() -> int64:\n "
        + "           try:\n                consume(make_array(41))\n            "
        + "except RuntimeError:\n                return released\n            return "
        + "0\n        "
    ).lstrip()
    state.normal_variant_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_variant, released\n\n        def consume(value: "
        + "variant[Box, int64]) -> int64:\n            return 0\n\n        def main() "
        + "-> int64:\n            consume(make_variant(41))\n            return released\n "
        + "       "
    ).lstrip()
    state.unwind_variant_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_variant, released\n\n        def fail() "
        + '-> int64:\n            raise RuntimeError("boom")\n            return '
        + "0\n\n        def consume(value: variant[Box, int64]) -> int64:\n      "
        + "      fail()\n            return 0\n\n        def main() -> int64:\n  "
        + "          try:\n                consume(make_variant(41))\n           "
        + " except RuntimeError:\n                return released\n            return "
        + "0\n        "
    ).lstrip()
    state.normal_variant_list_source = textwrap.dedent(
        "\n        from dep import Box, make_variant_list, released\n\n        "
        + "def scope() -> int64:\n            value = make_variant_list(41)\n    "
        + "        return 0\n\n        def main() -> int64:\n            scope()\n "
        + "           return released\n        "
    ).lstrip()
    state.unwind_variant_list_source = textwrap.dedent(
        "\n        from dep import Box, make_variant_list, released\n\n        "
        + 'def fail() -> int64:\n            raise RuntimeError("boom")\n        '
        + "    return 0\n\n        def scope() -> int64:\n "
        + "           value = make_variant_list(41)\n "
        + "           fail()\n            return 0\n\n        def main() -> int64:\n "
        + "           try:\n                scope()\n            except RuntimeError:\n "
        + "               return released\n            return 0\n        "
    ).lstrip()
    state.normal_variant_list_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_variant_list, released\n\n        "
        + "def consume(value: variant[list[Box], int64]) -> int64:\n            return "
        + "0\n\n        def main() -> int64:\n            consume(make_variant_list(41))\n "
        + "           return released\n        "
    ).lstrip()
    state.unwind_variant_list_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_variant_list, released\n\n        "
        + 'def fail() -> int64:\n            raise RuntimeError("boom")\n        '
        + "    return 0\n\n        def consume(value: variant[list[Box], int64]) "
        + "-> int64:\n            fail()\n            return 0\n\n        def main() "
        + "-> int64:\n            try:\n                consume(make_variant_list(41))\n "
        + "           except RuntimeError:\n                return released\n    "
        + "        return 0\n        "
    ).lstrip()
    state.normal_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_nested, released\n\n        def consume(values: "
        + "list[dict[int64, Box]]) -> int64:\n            return 0\n\n        def "
        + "main() -> int64:\n            consume(make_nested(41))\n            return "
        + "released\n        "
    ).lstrip()
    state.unwind_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_nested, released\n\n        def fail() "
        + '-> int64:\n            raise RuntimeError("boom")\n            return '
        + "0\n\n        def consume(values: list[dict[int64, Box]]) -> int64:\n  "
        + "          fail()\n            return 0\n\n        def main() -> int64:\n "
        + "           try:\n                consume(make_nested(41))\n           "
        + " except RuntimeError:\n                return released\n            return "
        + "0\n        "
    ).lstrip()
