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
    variant_method_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_ref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_cref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_ref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_cref_array_callable_return_immediate_call_ir_checks: dict[str, bool]


def run(state: _CallableStorageWorkspaceState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "variant-method-tuple-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class A:\n                    def make(self) -> t"
                + "uple[callable[[int64], int64]]:\n                        return (inc,)\n\n"
                + "                class B:\n                    def make(self) -> tuple[call"
                + "able[[int64], int64]]:\n                        return (inc,)\n\n         "
                + "       def run(value: variant[A, B]) -> int64:\n                    funcs "
                + "= value.make()\n                    return funcs[0](41)\n\n               "
                + " def main() -> int64:\n                    value: variant[A, B] = A()\n   "
                + "                 return run(value)\n                "
            ),
            callable_arg=41,
            target=state.variant_method_tuple_callable_return_immediate_call_ir_checks,
            dispatch_kind="variant_method",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "variant method tuple callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "variant-method-ref-tuple-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class A:\n                    funcs: tuple[callab"
                + "le[[int64], int64]]\n\n                    def __init__(self):\n          "
                + "              self.funcs = (inc,)\n\n                    def get(self) -> "
                + "ref[tuple[callable[[int64], int64]]]:\n                        return ref("
                + "self.funcs)\n\n                class B:\n                    funcs: tuple["
                + "callable[[int64], int64]]\n\n                    def __init__(self):\n    "
                + "                    self.funcs = (inc,)\n\n                    def get(sel"
                + "f) -> ref[tuple[callable[[int64], int64]]]:\n                        retur"
                + "n ref(self.funcs)\n\n                def run(value: variant[A, B]) -> int6"
                + "4:\n                    return value.get()()[0](41)\n\n                def"
                + " main() -> int64:\n                    value: variant[A, B] = A()\n       "
                + "             return run(value)\n                "
            ),
            callable_arg=41,
            target=state.variant_method_ref_tuple_callable_return_immediate_call_ir_checks,
            dispatch_kind="variant_method",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "variant method ref tuple callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "variant-method-cref-tuple-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class A:\n                    funcs: tuple[callab"
                + "le[[int64], int64]]\n\n                    def __init__(self):\n          "
                + "              self.funcs = (inc,)\n\n                    @const\n         "
                + "           def get(self) -> cref[tuple[callable[[int64], int64]]]:\n      "
                + "                  return cref(self.funcs)\n\n                class B:\n   "
                + "                 funcs: tuple[callable[[int64], int64]]\n\n               "
                + "     def __init__(self):\n                        self.funcs = (inc,)\n\n "
                + "                   @const\n                    def get(self) -> cref[tuple"
                + "[callable[[int64], int64]]]:\n                        return cref(self.fun"
                + "cs)\n\n                def run(value: variant[A, B]) -> int64:\n          "
                + "          return value.get()()[0](41)\n\n                def main() -> int"
                + "64:\n                    value: variant[A, B] = A()\n                    r"
                + "eturn run(value)\n                "
            ),
            callable_arg=41,
            target=state.variant_method_cref_tuple_callable_return_immediate_call_ir_checks,
            dispatch_kind="variant_method",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "variant method cref tuple callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "variant-method-array-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class A:\n                    def make(self) -> a"
                + "rray[callable[[int64], int64], 1]:\n                        return array[c"
                + "allable[[int64], int64], 1]([inc])\n\n                class B:\n          "
                + "          def make(self) -> array[callable[[int64], int64], 1]:\n         "
                + "               return array[callable[[int64], int64], 1]([inc])\n\n       "
                + "         def run(value: variant[A, B]) -> int64:\n                    func"
                + "s = value.make()\n                    return funcs[0](41)\n\n             "
                + "   def main() -> int64:\n                    value: variant[A, B] = A()\n "
                + "                   return run(value)\n                "
            ),
            callable_arg=41,
            target=state.variant_method_array_callable_return_immediate_call_ir_checks,
            dispatch_kind="variant_method",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "variant method array callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "variant-method-ref-array-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class A:\n                    values: ref[array[t"
                + "uple[callable[[int64], int64]], 1]]\n\n                    def __init__(se"
                + "lf, values: ref[array[tuple[callable[[int64], int64]], 1]]):\n            "
                + "            self.values = values\n\n                    def get(self) -> r"
                + "ef[array[tuple[callable[[int64], int64]], 1]]:\n                        re"
                + "turn self.values\n\n                class B:\n                    values: "
                + "ref[array[tuple[callable[[int64], int64]], 1]]\n\n                    def "
                + "__init__(self, values: ref[array[tuple[callable[[int64], int64]], 1]]):\n "
                + "                       self.values = values\n\n                    def get"
                + "(self) -> ref[array[tuple[callable[[int64], int64]], 1]]:\n               "
                + "         return self.values\n\n                def run(value: variant[A, B"
                + "]) -> int64:\n                    return value.get()()[0][0](41)\n\n      "
                + "          def main() -> int64:\n                    values: ref[array[tupl"
                + "e[callable[[int64], int64]], 1]] = new array[tuple[callable[[int64], int64"
                + "]], 1]([(inc,)])\n                    value: variant[A, B] = A(values)\n  "
                + "                  return run(value)\n                "
            ),
            callable_arg=41,
            target=state.variant_method_ref_array_callable_return_immediate_call_ir_checks,
            dispatch_kind="variant_method",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "variant method ref array callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "variant-method-cref-array-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class A:\n                    values: cref[array["
                + "tuple[callable[[int64], int64]], 1]]\n\n                    def __init__(s"
                + "elf, values: cref[array[tuple[callable[[int64], int64]], 1]]):\n          "
                + "              self.values = values\n\n                    @const\n        "
                + "            def get(self) -> cref[array[tuple[callable[[int64], int64]], 1"
                + "]]:\n                        return self.values\n\n                class B"
                + ":\n                    values: cref[array[tuple[callable[[int64], int64]],"
                + " 1]]\n\n                    def __init__(self, values: cref[array[tuple[ca"
                + "llable[[int64], int64]], 1]]):\n                        self.values = valu"
                + "es\n\n                    @const\n                    def get(self) -> cre"
                + "f[array[tuple[callable[[int64], int64]], 1]]:\n                        ret"
                + "urn self.values\n\n                def run(value: variant[A, B]) -> int64:"
                + "\n                    return value.get()()[0][0](41)\n\n                de"
                + "f main() -> int64:\n                    stack_values: array[tuple[callable"
                + "[[int64], int64]], 1] = array[tuple[callable[[int64], int64]], 1]([(inc,)]"
                + ")\n                    value: variant[A, B] = A(stack_values)\n           "
                + "         return run(value)\n                "
            ),
            callable_arg=41,
            target=state.variant_method_cref_array_callable_return_immediate_call_ir_checks,
            dispatch_kind="variant_method",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "variant method cref array callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
