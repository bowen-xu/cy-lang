"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


class _CallableStorageWorkspaceState(Protocol):
    """声明本阶段消费的探针回调、临时目录和结果映射。"""

    errors: list[str]
    tmp_path: Path
    check_vref_dynamic_return_narrowing: Callable[..., None]
    check_variant_method_return_binding: Callable[..., None]
    vref_dynamic_return_isinstance_ir_checks: dict[str, bool]
    vref_dynamic_return_not_isinstance_ir_checks: dict[str, bool]
    vref_dynamic_return_match_binding_ir_checks: dict[str, bool]
    variant_method_return_isinstance_ir_checks: dict[str, bool]
    variant_method_return_match_binding_ir_checks: dict[str, bool]


def run(state: _CallableStorageWorkspaceState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    try:
        state.check_vref_dynamic_return_narrowing(
            state.tmp_path / "vref-dynamic-return-isinstance",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Provider:\n                    @interface\n "
                + "                   def make(self, use_tuple: "
                + "bool) -> variant[tuple[callable[[int64], "
                + ""
                + "int64]], list[callable[[int64], int64]]]: ...\n\n                class "
                + "Impl:\n                    def __init__(self):\n                      "
                + "  pass\n\n                    def make(self, "
                + "use_tuple: bool) -> variant[tuple[callable[[int64], "
                + ""
                + ""
                + "int64]], list[callable[[int64], int64]]]:\n                        if "
                + "use_tuple:\n                            return (inc,)\n               "
                + "         return [inc]\n\n                def run(p: vref[Provider]) -> "
                + "int64:\n                    value = p.make(True)\n                    "
                + "if isinstance(value, tuple[callable[[int64], int64]]):\n              "
                + "          return value[0](41)\n                    return 0\n\n       "
                + "         def main() -> int64:\n                    impl = Impl()\n    "
                + "                return run(vref[Provider](impl))\n                "
            ),
            callable_arg=41,
            target=state.vref_dynamic_return_isinstance_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic return isinstance narrowing guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_vref_dynamic_return_narrowing(
            state.tmp_path / "vref-dynamic-return-not-isinstance",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 2\n\n                class Provider:\n                    @interface\n "
                + "                   def make(self, use_tuple: "
                + "bool) -> variant[tuple[callable[[int64], "
                + ""
                + "int64]], list[callable[[int64], int64]]]: ...\n\n                class "
                + "Impl:\n                    def __init__(self):\n                      "
                + "  pass\n\n                    def make(self, "
                + "use_tuple: bool) -> variant[tuple[callable[[int64], "
                + ""
                + ""
                + "int64]], list[callable[[int64], int64]]]:\n                        if "
                + "use_tuple:\n                            return (inc,)\n               "
                + "         return [inc]\n\n                def run(p: vref[Provider]) -> "
                + "int64:\n                    value = p.make(False)\n                   "
                + " if not isinstance(value, tuple[callable[[int64], int64]]):\n         "
                + "               return value[0](40)\n                    return 0\n\n  "
                + "              def main() -> int64:\n                    impl = Impl()\n "
                + "                   return run(vref[Provider](impl))\n                "
            ),
            callable_arg=40,
            target=state.vref_dynamic_return_not_isinstance_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"vref dynamic return not-isinstance narrowing guard failed: {type(exc).__name__}: "
            + f"{exc}"
        )
    try:
        state.check_vref_dynamic_return_narrowing(
            state.tmp_path / "vref-dynamic-return-match-binding",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 2\n\n                class Provider:\n                    @interface\n "
                + "                   def make(self, use_tuple: "
                + "bool) -> variant[tuple[callable[[int64], "
                + ""
                + "int64]], list[callable[[int64], int64]]]: ...\n\n                class "
                + "Impl:\n                    def __init__(self):\n                      "
                + "  pass\n\n                    def make(self, "
                + "use_tuple: bool) -> variant[tuple[callable[[int64], "
                + ""
                + ""
                + "int64]], list[callable[[int64], int64]]]:\n                        if "
                + "use_tuple:\n                            return (inc,)\n               "
                + "         return [inc]\n\n                def run(p: vref[Provider]) -> "
                + "int64:\n                    value = p.make(False)\n                   "
                + " match value:\n                        case tuple[callable[[int64], int64]] "
                + "as funcs:\n                            return funcs[0](41)\n          "
                + "              case list[callable[[int64], int64]] as funcs:\n         "
                + "                   return funcs[0](40)\n                    return 0\n\n "
                + "               def main() -> int64:\n                    impl = Impl()\n "
                + "                   return run(vref[Provider](impl))\n                "
            ),
            callable_arg=40,
            target=state.vref_dynamic_return_match_binding_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic return match binding guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_variant_method_return_binding(
            state.tmp_path / "variant-method-return-isinstance",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class A:\n                    def make(self, "
                + "use_tuple: bool) -> variant[tuple[callable[[int64], "
                + "int64]], list[callable[[int64], "
                + ""
                + "int64]]]:\n                        if use_tuple:\n                    "
                + "        return (inc,)\n                        return [inc]\n\n       "
                + "         class B:\n                    def make(self, use_tuple: bool) "
                + "-> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:\n "
                + "                       if use_tuple:\n                            return "
                + "(inc,)\n                        return [inc]\n\n                def run(value: "
                + "variant[A, B]) -> int64:\n                    funcs = value.make(True)\n "
                + "                   if isinstance(funcs, tuple[callable[[int64], int64]]):\n "
                + "                       return funcs[0](41)\n                    return "
                + "0\n\n                def main() -> int64:\n                    value: "
                + "variant[A, B] = A()\n                    return run(value)\n          "
                + "      "
            ),
            callable_arg=41,
            target=state.variant_method_return_isinstance_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "variant method return isinstance binding guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_variant_method_return_binding(
            state.tmp_path / "variant-method-return-match-binding",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 2\n\n                class A:\n                    def make(self, "
                + "use_tuple: bool) -> variant[tuple[callable[[int64], "
                + "int64]], list[callable[[int64], "
                + ""
                + "int64]]]:\n                        if use_tuple:\n                    "
                + "        return (inc,)\n                        return [inc]\n\n       "
                + "         class B:\n                    def make(self, use_tuple: bool) "
                + "-> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:\n "
                + "                       if use_tuple:\n                            return "
                + "(inc,)\n                        return [inc]\n\n                def run(value: "
                + "variant[A, B]) -> int64:\n                    funcs = value.make(False)\n "
                + "                   match funcs:\n            "
                + "            case tuple[callable[[int64], "
                + ""
                + "int64]] as xs:\n                            return xs[0](41)\n        "
                + "                case list[callable[[int64], int64]] as xs:\n          "
                + "                  return xs[0](40)\n                    return 0\n\n  "
                + "              def main() -> int64:\n                    value: variant[A, "
                + "B] = A()\n                    return run(value)\n                "
            ),
            callable_arg=40,
            target=state.variant_method_return_match_binding_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "variant method return match binding guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
