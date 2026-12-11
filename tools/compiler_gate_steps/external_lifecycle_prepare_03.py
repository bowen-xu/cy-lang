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
    state.unwind_dict_list_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_dict_list, released\n\n        def "
        + 'fail() -> int64:\n            raise RuntimeError("boom")\n            '
        + "return 0\n\n        def consume(values: dict[int64, list[Box]]) -> int64:\n "
        + "           fail()\n            return 0\n\n        def main() -> int64:\n "
        + "           try:\n                consume(make_dict_list(41))\n        "
        + "    except RuntimeError:\n                return released\n           "
        + " return 0\n        "
    ).lstrip()
    state.normal_list_tuple_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_list_tuple, released\n\n        def "
        + "consume(values: list[tuple[Box]]) -> int64:\n            return 0\n\n "
        + "       def main() -> int64:\n            consume(make_list_tuple(41))\n "
        + "           return released\n        "
    ).lstrip()
    state.unwind_list_tuple_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_list_tuple, released\n\n        def "
        + 'fail() -> int64:\n            raise RuntimeError("boom")\n            '
        + "return 0\n\n        def consume(values: list[tuple[Box]]) -> int64:\n "
        + "           fail()\n            return 0\n\n        def main() -> int64:\n "
        + "           try:\n                consume(make_list_tuple(41))\n       "
        + "     except RuntimeError:\n                return released\n          "
        + "  return 0\n        "
    ).lstrip()
    state.normal_list_tuple_source = textwrap.dedent(
        "\n        from dep import Box, make_list_tuple, released\n\n        def "
        + "scope() -> int64:\n            values = make_list_tuple(41)\n         "
        + "   return 0\n\n        def main() -> int64:\n            scope()\n    "
        + "        return released\n        "
    ).lstrip()
    state.unwind_list_tuple_source = textwrap.dedent(
        "\n        from dep import Box, make_list_tuple, released\n\n        def "
        + 'fail() -> int64:\n            raise RuntimeError("boom")\n            '
        + "return 0\n\n        def scope() -> int64:\n            values = make_list_tuple(41)\n "
        + "           fail()\n            return 0\n\n        def main() -> int64:\n "
        + "           try:\n                scope()\n            except RuntimeError:\n "
        + "               return released\n            return 0\n        "
    ).lstrip()
    state.normal_dict_variant_list_source = textwrap.dedent(
        "\n        from dep import Box, make_dict_variant_list, released\n\n   "
        + "     def scope() -> int64:\n            values = make_dict_variant_list(41)\n "
        + "           return 0\n\n        def main() -> int64:\n            scope()\n "
        + "           return released\n        "
    ).lstrip()
    state.unwind_dict_variant_list_source = textwrap.dedent(
        "\n        from dep import Box, make_dict_variant_list, released\n\n   "
        + '     def fail() -> int64:\n            raise RuntimeError("boom")\n   '
        + "         return 0\n\n        def scope() -> int64:\n            values "
        + "= make_dict_variant_list(41)\n            fail()\n            return 0\n\n "
        + "       def main() -> int64:\n            try:\n                scope()\n "
        + "           except RuntimeError:\n                return released\n    "
        + "        return 0\n        "
    ).lstrip()
    state.normal_dict_variant_list_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_dict_variant_list, released\n\n   "
        + "     def consume(values: dict[int64, variant[list[Box], int64]]) -> int64:\n "
        + "           return 0\n\n        def main() -> "
        + "int64:\n            consume(make_dict_variant_list(41))\n "
        + "           return released\n        "
    ).lstrip()
    state.unwind_dict_variant_list_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_dict_variant_list, released\n\n   "
        + '     def fail() -> int64:\n            raise RuntimeError("boom")\n   '
        + "         return 0\n\n        def consume(values: dict[int64, variant[list[Box], "
        + "int64]]) -> int64:\n            fail()\n            return 0\n\n      "
        + "  def main() -> int64:\n            try:\n   "
        + "             consume(make_dict_variant_list(41))\n "
        + "           except RuntimeError:\n                return released\n    "
        + "        return 0\n        "
    ).lstrip()
    state.normal_tuple_set_source = textwrap.dedent(
        "\n        from dep import Box, make_tuple_set, released\n\n        def "
        + "scope() -> int64:\n            values = make_tuple_set(41)\n          "
        + "  return 0\n\n        def main() -> int64:\n            scope()\n     "
        + "       return released\n        "
    ).lstrip()
    state.unwind_tuple_set_source = textwrap.dedent(
        "\n        from dep import Box, make_tuple_set, released\n\n        def "
        + 'fail() -> int64:\n            raise RuntimeError("boom")\n            '
        + "return 0\n\n        def scope() -> int64:\n            values = make_tuple_set(41)\n "
        + "           fail()\n            return 0\n\n        def main() -> int64:\n "
        + "           try:\n                scope()\n            except RuntimeError:\n "
        + "               return released\n            return 0\n        "
    ).lstrip()
    state.normal_tuple_set_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_tuple_set, released\n\n        def "
        + "consume(values: tuple[set[Box]]) -> int64:\n            return 0\n\n  "
        + "      def main() -> int64:\n            consume(make_tuple_set(41))\n "
        + "           return released\n        "
    ).lstrip()
    state.unwind_tuple_set_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_tuple_set, released\n\n        def "
        + 'fail() -> int64:\n            raise RuntimeError("boom")\n            '
        + "return 0\n\n        def consume(values: tuple[set[Box]]) -> int64:\n  "
        + "          fail()\n            return 0\n\n        def main() -> int64:\n "
        + "           try:\n                consume(make_tuple_set(41))\n        "
        + "    except RuntimeError:\n                return released\n           "
        + " return 0\n        "
    ).lstrip()
    state.normal_tuple_dict_list_source = textwrap.dedent(
        "\n        from dep import Box, make_tuple_dict_list, released\n\n     "
        + "   def scope() -> int64:\n            values = make_tuple_dict_list(41)\n "
        + "           return 0\n\n        def main() -> int64:\n            scope()\n "
        + "           return released\n        "
    ).lstrip()
    state.unwind_tuple_dict_list_source = textwrap.dedent(
        "\n        from dep import Box, make_tuple_dict_list, released\n\n     "
        + '   def fail() -> int64:\n            raise RuntimeError("boom")\n     '
        + "       return 0\n\n        def scope() -> int64:\n            values = "
        + "make_tuple_dict_list(41)\n            fail()\n            return 0\n\n "
        + "       def main() -> int64:\n            try:\n                scope()\n "
        + "           except RuntimeError:\n                return released\n    "
        + "        return 0\n        "
    ).lstrip()
    state.normal_tuple_dict_list_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_tuple_dict_list, released\n\n     "
        + "   def consume(values: tuple[dict[int64, list[Box]]]) -> int64:\n     "
        + "       return 0\n\n        def main() -> int64:\n "
        + "           consume(make_tuple_dict_list(41))\n "
        + "           return released\n        "
    ).lstrip()
