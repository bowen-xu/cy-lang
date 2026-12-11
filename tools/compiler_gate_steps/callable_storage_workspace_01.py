"""Stage implementation for the compiler gate."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


class _CallableStorageWorkspaceState(Protocol):
    """Declare the temporary directory, probe callbacks, and IR evidence map consumed by this stage."""

    tmp: str
    tmp_path: Path
    errors: list[str]
    check_top_level_callable_return_immediate_call: Callable[..., None]
    type_object_static_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_array_callable_return_immediate_call_ir_checks: dict[str, bool]


def run(state: _CallableStorageWorkspaceState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    state.tmp_path = Path(state.tmp)
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "type-object-static-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Factory:\n                    @staticmethod"
                + "\n                    @interface\n                    def make() -> callab"
                + "le[[int64], int64]: ...\n\n                class Impl:\n                  "
                + "  @staticmethod\n                    def make() -> callable[[int64], int64"
                + "]:\n                        return inc\n\n                def run(t: type["
                + "Factory]) -> int64:\n                    return t.make()(41)\n\n          "
                + "      def main() -> int64:\n                    t: type[Factory] = Impl\n "
                + "                   return run(t)\n                "
            ),
            callable_arg=41,
            target=state.type_object_static_callable_return_immediate_call_ir_checks,
            dispatch_kind="type_object_static",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "type-object-static-ref-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Factory:\n                    @staticmethod"
                + "\n                    @interface\n                    def get(value: ref[c"
                + "allable[[int64], int64]]) -> ref[callable[[int64], int64]]: ...\n\n       "
                + "         class Impl:\n                    @staticmethod\n                 "
                + "   def get(value: ref[callable[[int64], int64]]) -> ref[callable[[int64], "
                + "int64]]:\n                        return value\n\n                def run("
                + "t: type[Factory]) -> int64:\n                    f: callable[[int64], int6"
                + "4] = inc\n                    return t.get(ref(f))()(41)\n\n              "
                + "  def main() -> int64:\n                    t: type[Factory] = Impl\n     "
                + "               return run(t)\n                "
            ),
            callable_arg=41,
            target=state.type_object_static_ref_callable_return_immediate_call_ir_checks,
            dispatch_kind="type_object_static",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static ref callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "type-object-static-cref-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Factory:\n                    @staticmethod"
                + "\n                    @interface\n                    def get(value: cref["
                + "callable[[int64], int64]]) -> cref[callable[[int64], int64]]: ...\n\n     "
                + "           class Impl:\n                    @staticmethod\n               "
                + "     def get(value: cref[callable[[int64], int64]]) -> cref[callable[[int6"
                + "4], int64]]:\n                        return value\n\n                def "
                + "run(t: type[Factory]) -> int64:\n                    f: callable[[int64], "
                + "int64] = inc\n                    return t.get(cref(f))()(41)\n\n         "
                + "       def main() -> int64:\n                    t: type[Factory] = Impl\n"
                + "                    return run(t)\n                "
            ),
            callable_arg=41,
            target=state.type_object_static_cref_callable_return_immediate_call_ir_checks,
            dispatch_kind="type_object_static",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static cref callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "type-object-static-tuple-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Factory:\n                    @staticmethod"
                + "\n                    @interface\n                    def make() -> tuple["
                + "callable[[int64], int64]]: ...\n\n                class Impl:\n           "
                + "         @staticmethod\n                    def make() -> tuple[callable[["
                + "int64], int64]]:\n                        return (inc,)\n\n               "
                + " def run(t: type[Factory]) -> int64:\n                    funcs = t.make()"
                + "\n                    return funcs[0](41)\n\n                def main() ->"
                + " int64:\n                    t: type[Factory] = Impl\n                    "
                + "return run(t)\n                "
            ),
            callable_arg=41,
            target=state.type_object_static_tuple_callable_return_immediate_call_ir_checks,
            dispatch_kind="type_object_static",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static tuple callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "type-object-static-ref-tuple-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Factory:\n                    @staticmethod"
                + "\n                    @interface\n                    def get(values: ref["
                + "tuple[callable[[int64], int64]]]) -> ref[tuple[callable[[int64], int64]]]:"
                + " ...\n\n                class Impl:\n                    @staticmethod\n  "
                + "                  def get(values: ref[tuple[callable[[int64], int64]]]) ->"
                + " ref[tuple[callable[[int64], int64]]]:\n                        return val"
                + "ues\n\n                def run(t: type[Factory]) -> int64:\n              "
                + "      funcs = (inc,)\n                    return t.get(ref(funcs))()[0](41"
                + ")\n\n                def main() -> int64:\n                    t: type[Fac"
                + "tory] = Impl\n                    return run(t)\n                "
            ),
            callable_arg=41,
            target=state.type_object_static_ref_tuple_callable_return_immediate_call_ir_checks,
            dispatch_kind="type_object_static",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static ref tuple callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "type-object-static-cref-tuple-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Factory:\n                    @staticmethod"
                + "\n                    @interface\n                    def get(values: cref"
                + "[tuple[callable[[int64], int64]]]) -> cref[tuple[callable[[int64], int64]]"
                + "]: ...\n\n                class Impl:\n                    @staticmethod\n"
                + "                    def get(values: cref[tuple[callable[[int64], int64]]])"
                + " -> cref[tuple[callable[[int64], int64]]]:\n                        return"
                + " values\n\n                def run(t: type[Factory]) -> int64:\n          "
                + "          funcs = (inc,)\n                    return t.get(cref(funcs))()["
                + "0](41)\n\n                def main() -> int64:\n                    t: typ"
                + "e[Factory] = Impl\n                    return run(t)\n                "
            ),
            callable_arg=41,
            target=state.type_object_static_cref_tuple_callable_return_immediate_call_ir_checks,
            dispatch_kind="type_object_static",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static cref tuple callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "type-object-static-array-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Factory:\n                    @staticmethod"
                + "\n                    @interface\n                    def make() -> array["
                + "callable[[int64], int64], 1]: ...\n\n                class Impl:\n        "
                + "            @staticmethod\n                    def make() -> array[callabl"
                + "e[[int64], int64], 1]:\n                        return array[callable[[int"
                + "64], int64], 1]([inc])\n\n                def run(t: type[Factory]) -> int"
                + "64:\n                    funcs = t.make()\n                    return func"
                + "s[0](41)\n\n                def main() -> int64:\n                    t: t"
                + "ype[Factory] = Impl\n                    return run(t)\n                "
            ),
            callable_arg=41,
            target=state.type_object_static_array_callable_return_immediate_call_ir_checks,
            dispatch_kind="type_object_static",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static array callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
