"""编译器 gate 的一个阶段实现。"""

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
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider

    root = cast(Path, state.root)

    # 本 gate 的声明、call、resume 等检查锁定 legacy typed-pointer IR 形状。
    # 显式注入测试 Adapter，避免生产 native opaque-pointer backend 改变审计语义。
    state.compile_file = partial(
        compile_gate_file_with_provider,
        ir_backend_provider=create_test_ir_backend_provider(),
    )
    state.mir_functions_source = read_gate_source(root, "cyc/mir/functions.py")
    state.codegen_container_cleanup_source = read_gate_source(
        root, "cyc/codegen/container_cleanup.py"
    )
    codegen_llvm_gen_source = (root / "cyc/codegen/llvm_gen.py").read_text(
        encoding="utf-8"
    )
    state.codegen_llvm_gen_source = codegen_llvm_gen_source

    def method_source(source: str, name: str) -> str:
        """提供工具层的 method_source 操作。"""
        start = source.find(f"    def {name}(")
        if start < 0:
            return ""
        end = source.find("\n    def ", start + 1)
        return source[start:] if end < 0 else source[start:end]

    state.method_source = method_source
    state.collect_external_origin_source = state.method_source(
        state.mir_functions_source, "_collect_external_dependency_value_type_origins"
    )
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
    state.lower_module_source = state.method_source(state.mir_functions_source, "lower_module")
    state.class_dtor_source = state.method_source(
        state.codegen_container_cleanup_source, "_class_dtor_for_type"
    )
    state.external_dtor_source = state.method_source(
        state.codegen_container_cleanup_source,
        "_external_dependency_class_destructor_function",
    )
    state.generate_source = state.method_source(codegen_llvm_gen_source, "generate")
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
