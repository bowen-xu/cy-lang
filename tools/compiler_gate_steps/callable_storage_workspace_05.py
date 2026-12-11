"""Stage implementation for the compiler gate."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


class _CallableStorageWorkspaceState(Protocol):
    """Declare the probe callbacks, temporary directory, and IR evidence map consumed by this stage."""

    tmp_path: Path
    errors: list[str]
    check_top_level_callable_return_immediate_call: Callable[..., None]
    vref_dynamic_cref_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_cref_array_callable_return_immediate_call_ir_checks: dict[str, bool]


def run(state: _CallableStorageWorkspaceState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-cref-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Provider:\n                    @const\n    "
                + "                @interface\n                    def get(self) -> cref[call"
                + "able[[int64], int64]]: ...\n\n                class Impl:\n               "
                + "     f: callable[[int64], int64]\n\n                    def __init__(self)"
                + ":\n                        self.f = inc\n\n                    @const\n   "
                + "                 def get(self) -> cref[callable[[int64], int64]]:\n       "
                + "                 return cref(self.f)\n\n                def run(p: vref[Pr"
                + "ovider]) -> int64:\n                    return p.get()()(41)\n\n          "
                + "      def main() -> int64:\n                    impl = Impl()\n           "
                + "         return run(vref[Provider](impl))\n                "
            ),
            callable_arg=41,
            target=state.vref_dynamic_cref_callable_return_immediate_call_ir_checks,
            dispatch_kind="vref_dynamic",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic cref callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-tuple-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Provider:\n                    @interface\n"
                + "                    def make(self) -> tuple[callable[[int64], int64]]: ..."
                + "\n\n                class Impl:\n                    def make(self) -> tup"
                + "le[callable[[int64], int64]]:\n                        return (inc,)\n\n  "
                + "              def run(p: vref[Provider]) -> int64:\n                    fu"
                + "ncs = p.make()\n                    return funcs[0](41)\n\n               "
                + " def main() -> int64:\n                    impl = Impl()\n                "
                + "    return run(vref[Provider](impl))\n                "
            ),
            callable_arg=41,
            target=state.vref_dynamic_tuple_callable_return_immediate_call_ir_checks,
            dispatch_kind="vref_dynamic",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic tuple callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-ref-tuple-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Provider:\n                    @interface\n"
                + "                    def get(self) -> ref[tuple[callable[[int64], int64]]]:"
                + " ...\n\n                class Impl:\n                    funcs: tuple[call"
                + "able[[int64], int64]]\n\n                    def __init__(self):\n        "
                + "                self.funcs = (inc,)\n\n                    def get(self) -"
                + "> ref[tuple[callable[[int64], int64]]]:\n                        return re"
                + "f(self.funcs)\n\n                def run(p: vref[Provider]) -> int64:\n   "
                + "                 return p.get()()[0](41)\n\n                def main() -> "
                + "int64:\n                    impl = Impl()\n                    return run("
                + "vref[Provider](impl))\n                "
            ),
            callable_arg=41,
            target=state.vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks,
            dispatch_kind="vref_dynamic",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic ref tuple callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-cref-tuple-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Provider:\n                    @const\n    "
                + "                @interface\n                    def get(self) -> cref[tupl"
                + "e[callable[[int64], int64]]]: ...\n\n                class Impl:\n        "
                + "            funcs: tuple[callable[[int64], int64]]\n\n                    "
                + "def __init__(self):\n                        self.funcs = (inc,)\n\n      "
                + "              @const\n                    def get(self) -> cref[tuple[call"
                + "able[[int64], int64]]]:\n                        return cref(self.funcs)\n"
                + "\n                def run(p: vref[Provider]) -> int64:\n                  "
                + "  return p.get()()[0](41)\n\n                def main() -> int64:\n       "
                + "             impl = Impl()\n                    return run(vref[Provider]("
                + "impl))\n                "
            ),
            callable_arg=41,
            target=state.vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks,
            dispatch_kind="vref_dynamic",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic cref tuple callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-array-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Provider:\n                    @interface\n"
                + "                    def make(self) -> array[callable[[int64], int64], 1]: "
                + "...\n\n                class Impl:\n                    def make(self) -> "
                + "array[callable[[int64], int64], 1]:\n                        return array["
                + "callable[[int64], int64], 1]([inc])\n\n                def run(p: vref[Pro"
                + "vider]) -> int64:\n                    funcs = p.make()\n                 "
                + "   return funcs[0](41)\n\n                def main() -> int64:\n          "
                + "          impl = Impl()\n                    return run(vref[Provider](imp"
                + "l))\n                "
            ),
            callable_arg=41,
            target=state.vref_dynamic_array_callable_return_immediate_call_ir_checks,
            dispatch_kind="vref_dynamic",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic array callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-ref-array-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Provider:\n                    @interface\n"
                + "                    def get(self) -> ref[array[tuple[callable[[int64], int"
                + "64]], 1]]: ...\n\n                class Impl:\n                    values:"
                + " ref[array[tuple[callable[[int64], int64]], 1]]\n\n                    def"
                + " __init__(self, values: ref[array[tuple[callable[[int64], int64]], 1]]):\n"
                + "                        self.values = values\n\n                    def ge"
                + "t(self) -> ref[array[tuple[callable[[int64], int64]], 1]]:\n              "
                + "          return self.values\n\n                def run(p: vref[Provider])"
                + " -> int64:\n                    return p.get()()[0][0](41)\n\n            "
                + "    def main() -> int64:\n                    values: ref[array[tuple[call"
                + "able[[int64], int64]], 1]] = new array[tuple[callable[[int64], int64]], 1]"
                + "([(inc,)])\n                    impl = Impl(values)\n                    r"
                + "eturn run(vref[Provider](impl))\n                "
            ),
            callable_arg=41,
            target=state.vref_dynamic_ref_array_callable_return_immediate_call_ir_checks,
            dispatch_kind="vref_dynamic",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic ref array callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-cref-array-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Provider:\n                    @const\n    "
                + "                @interface\n                    def get(self) -> cref[arra"
                + "y[tuple[callable[[int64], int64]], 1]]: ...\n\n                class Impl:"
                + "\n                    values: cref[array[tuple[callable[[int64], int64]], "
                + "1]]\n\n                    def __init__(self, values: cref[array[tuple[cal"
                + "lable[[int64], int64]], 1]]):\n                        self.values = value"
                + "s\n\n                    @const\n                    def get(self) -> cref"
                + "[array[tuple[callable[[int64], int64]], 1]]:\n                        retu"
                + "rn self.values\n\n                def run(p: vref[Provider]) -> int64:\n  "
                + "                  return p.get()()[0][0](41)\n\n                def main()"
                + " -> int64:\n                    stack_values: array[tuple[callable[[int64]"
                + ", int64]], 1] = array[tuple[callable[[int64], int64]], 1]([(inc,)])\n     "
                + "               impl = Impl(stack_values)\n                    return run(v"
                + "ref[Provider](impl))\n                "
            ),
            callable_arg=41,
            target=state.vref_dynamic_cref_array_callable_return_immediate_call_ir_checks,
            dispatch_kind="vref_dynamic",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic cref array callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
