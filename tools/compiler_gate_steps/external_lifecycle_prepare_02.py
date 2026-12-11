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
    state.dependency_module_global_array_list_fini_source = textwrap.dedent(
        "\n        class Box:\n            def __init__(self):\n               "
        + ' pass\n\n            def __del__(self):\n                raise RuntimeError("array '
        + 'list fini ran")\n\n        items: array[list[Box], 1] = array[list[Box], '
        + "1]([[Box()]])\n        "
    ).lstrip()
    state.dependency_module_global_array_list_fini_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_array_list_rollback_source = textwrap.dedent(
        "\n        class Box:\n            def __init__(self):\n               "
        + ' pass\n\n            def __del__(self):\n                raise RuntimeError("array '
        + 'list rollback ran")\n\n        class Fails:\n            def __init__(self):\n '
        + '               raise RuntimeError("boom")\n\n        items: array[list[Box], '
        + "1] = array[list[Box], 1]([[Box()]])\n        second: Fails = Fails()\n "
        + "       "
    ).lstrip()
    state.dependency_module_global_array_list_rollback_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_tuple_set_fini_source = textwrap.dedent(
        "\n        class Box:\n            value: int64\n\n            def __init__(self):\n "
        + "               self.value = 1\n\n            def __hash__(self) -> int64:\n "
        + "               return self.value\n\n            def __eq__(self, other: "
        + "cref[Box]) -> bool:\n                return self.value == other.value\n\n "
        + '           def __del__(self):\n                raise RuntimeError("tuple '
        + 'set fini ran")\n\n        items: tuple[set[Box]] = ({Box()},)\n       '
        + " "
    ).lstrip()
    state.dependency_module_global_tuple_set_fini_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_tuple_set_rollback_source = textwrap.dedent(
        "\n        class Box:\n            value: int64\n\n            def __init__(self):\n "
        + "               self.value = 1\n\n            def __hash__(self) -> int64:\n "
        + "               return self.value\n\n            def __eq__(self, other: "
        + "cref[Box]) -> bool:\n                return self.value == other.value\n\n "
        + '           def __del__(self):\n                raise RuntimeError("tuple '
        + 'set rollback ran")\n\n        class Fails:\n            def __init__(self):\n '
        + '               raise RuntimeError("boom")\n\n        items: tuple[set[Box]] '
        + "= ({Box()},)\n        second: Fails = Fails()\n        "
    ).lstrip()
    state.dependency_module_global_tuple_set_rollback_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_tuple_dict_list_fini_source = textwrap.dedent(
        "\n        class Box:\n            def __init__(self):\n               "
        + ' pass\n\n            def __del__(self):\n                raise RuntimeError("tuple '
        + 'dict list fini ran")\n\n        items: tuple[dict[int64, list[Box]]] = '
        + "({1: [Box()]},)\n        "
    ).lstrip()
    state.dependency_module_global_tuple_dict_list_fini_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_tuple_dict_list_rollback_source = textwrap.dedent(
        "\n        class Box:\n            def __init__(self):\n               "
        + ' pass\n\n            def __del__(self):\n                raise RuntimeError("tuple '
        + 'dict list rollback ran")\n\n        class Fails:\n            def __init__(self):\n '
        + '               raise RuntimeError("boom")\n\n        items: tuple[dict[int64, '
        + "list[Box]]] = ({1: [Box()]},)\n        second: Fails = Fails()\n      "
        + "  "
    ).lstrip()
    state.dependency_module_global_tuple_dict_list_rollback_executable_source = textwrap.dedent(
        "\n        from dep import Box\n\n        def main() -> int64:\n       "
        + "     return 0\n        "
    ).lstrip()
    state.dependency_module_global_rollback_source = textwrap.dedent(
        "\n        released: int64 = 0\n\n        class Box:\n            value: "
        + "int64\n\n            def __init__(self, value: int64):\n              "
        + "  self.value = value\n\n            def __del__(self):\n              "
        + "  global released\n                released = released + self.value\n\n "
        + "       class Fails:\n            def __init__(self):\n                "
        + 'raise RuntimeError("boom")\n\n        first: Box = Box(41)\n        second: '
        + "Fails = Fails()\n        "
    ).lstrip()
    state.dependency_module_global_rollback_executable_source = textwrap.dedent(
        "\n        from dep import released\n\n        def main() -> int64:\n  "
        + "          return released\n        "
    ).lstrip()
    state.normal_source = textwrap.dedent(
        "\n        from dep import Box, make_nested, released\n\n        def scope() "
        + "-> int64:\n            values = make_nested(41)\n            return 0\n\n "
        + "       def main() -> int64:\n            scope()\n            return released\n "
        + "       "
    ).lstrip()
    state.unwind_source = textwrap.dedent(
        "\n        from dep import Box, make_nested, released\n\n        def fail() "
        + '-> int64:\n            raise RuntimeError("boom")\n            return '
        + "0\n\n        def scope() -> int64:\n            values = make_nested(41)\n "
        + "           fail()\n            return 0\n\n        def main() -> int64:\n "
        + "           try:\n                scope()\n            except RuntimeError:\n "
        + "               return released\n            return 0\n        "
    ).lstrip()
    state.normal_dict_list_source = textwrap.dedent(
        "\n        from dep import Box, make_dict_list, released\n\n        def "
        + "scope() -> int64:\n            values = make_dict_list(41)\n          "
        + "  return 0\n\n        def main() -> int64:\n            scope()\n     "
        + "       return released\n        "
    ).lstrip()
    state.unwind_dict_list_source = textwrap.dedent(
        "\n        from dep import Box, make_dict_list, released\n\n        def "
        + 'fail() -> int64:\n            raise RuntimeError("boom")\n            '
        + "return 0\n\n        def scope() -> int64:\n            values = make_dict_list(41)\n "
        + "           fail()\n            return 0\n\n        def main() -> int64:\n "
        + "           try:\n                scope()\n            except RuntimeError:\n "
        + "               return released\n            return 0\n        "
    ).lstrip()
    state.normal_dict_list_parameter_source = textwrap.dedent(
        "\n        from dep import Box, make_dict_list, released\n\n        def "
        + "consume(values: dict[int64, list[Box]]) -> int64:\n            return "
        + "0\n\n        def main() -> int64:\n            consume(make_dict_list(41))\n "
        + "           return released\n        "
    ).lstrip()
