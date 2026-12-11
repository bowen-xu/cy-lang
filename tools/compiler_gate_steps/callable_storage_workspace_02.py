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
    check_type_object_static_ref_container_callable_return_immediate_call: Callable[..., None]
    check_type_object_constructor_callable_param: Callable[..., None]
    type_object_static_ref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_constructor_callable_param_ir_checks: dict[str, bool]


def run(state: _CallableStorageWorkspaceState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "type-object-static-ref-array-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Factory:\n                    @staticmethod\n "
                + "                   @interface\n              "
                + "      def get(values: ref[array[tuple[callable[[int64], "
                + ""
                + ""
                + "int64]], 1]]) -> ref[array[tuple[callable[[int64], int64]], 1]]: ...\n\n "
                + "               class Impl:\n                    @staticmethod\n       "
                + "             def get(values: ref[array[tuple[callable[[int64], int64]], "
                + "1]]) -> ref[array[tuple[callable[[int64], int64]], 1]]:\n             "
                + "           return values\n\n                def run(t: type[Factory]) "
                + "-> int64:\n                    values: array[tuple[callable[[int64], int64]], "
                + "1] = array[tuple[callable[[int64], int64]], 1]([(inc,)])\n            "
                + "        return t.get(ref(values))()[0][0](41)\n\n                def main() "
                + "-> int64:\n                    t: type[Factory] = Impl\n              "
                + "      return run(t)\n                "
            ),
            callable_arg=41,
            target=state.type_object_static_ref_array_callable_return_immediate_call_ir_checks,
            dispatch_kind="type_object_static",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static ref array callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "type-object-static-cref-array-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Factory:\n                    @staticmethod\n "
                + "                   @interface\n              "
                + "      def get(values: cref[array[tuple[callable[[int64], "
                + ""
                + ""
                + "int64]], 1]]) -> cref[array[tuple[callable[[int64], int64]], 1]]: ...\n\n "
                + "               class Impl:\n                    @staticmethod\n       "
                + "             def get(values: cref[array[tuple[callable[[int64], int64]], "
                + "1]]) -> cref[array[tuple[callable[[int64], int64]], 1]]:\n            "
                + "            return values\n\n                def run(t: type[Factory]) "
                + "-> int64:\n                    values: array[tuple[callable[[int64], int64]], "
                + "1] = array[tuple[callable[[int64], int64]], 1]([(inc,)])\n            "
                + "        return t.get(values)()[0][0](41)\n\n                def main() "
                + "-> int64:\n                    t: type[Factory] = Impl\n              "
                + "      return run(t)\n                "
            ),
            callable_arg=41,
            target=state.type_object_static_cref_array_callable_return_immediate_call_ir_checks,
            dispatch_kind="type_object_static",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static cref array callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_static_ref_container_callable_return_immediate_call(
            state.tmp_path / "type-object-static-container-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                def add_twenty(x: int64) -> int64:\n         "
                + "           return x + 20\n\n                class Factory:\n          "
                + "          @staticmethod\n                    @interface\n             "
                + "       def get_list() -> list[callable[[int64], int64]]: ...\n\n      "
                + "              @staticmethod\n                    @interface\n         "
                + "           def get_dict() -> dict[int64, callable[[int64], int64]]: ...\n\n "
                + "               class Impl:\n                    @staticmethod\n       "
                + "             def get_list() -> list[callable[[int64], int64]]:\n      "
                + "                  return [inc]\n\n                    @staticmethod\n "
                + "                   def get_dict() -> dict[int64, callable[[int64], int64]]:\n "
                + "                       return {1: add_twenty}\n\n                def run(t: "
                + "type[Factory]) -> int64:\n                    funcs = t.get_list()\n  "
                + "                  mapping = t.get_dict()\n                    "
                + "return funcs[0](20) "
                + "+ mapping[1](1)\n\n                def main() -> int64:\n             "
                + "       t: type[Factory] = Impl\n                    return run(t)\n   "
                + "             "
            ),
            target=state.type_object_static_container_callable_return_immediate_call_ir_checks,
            detail_name="type_object_static_container_callable_return_immediate_call",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static container callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_static_ref_container_callable_return_immediate_call(
            state.tmp_path / "type-object-static-ref-container-callable-return-immediate-call",
            (
                "\n                def add20(x: int64) -> int64:\n                    return "
                + "x + 20\n\n                def add1(x: int64) -> int64:\n              "
                + "      return x + 1\n\n                class Factory:\n                "
                + "    @staticmethod\n                    @interface\n                   "
                + " def get_list(values: ref[list[callable[[int64], "
                + "int64]]]) -> ref[list[callable[[int64], "
                + ""
                + "int64]]]: ...\n\n                    @staticmethod\n                  "
                + "  @interface\n                    def get_dict(values: cref[dict[int64, "
                + "callable[[int64], int64]]]) -> cref[dict[int64, callable[[int64], int64]]]: "
                + "...\n\n                class Impl:\n                    @staticmethod\n "
                + "                   def get_list(values: ref[list[callable[[int64], int64]]]) "
                + "-> ref[list[callable[[int64], int64]]]:\n                        return "
                + "values\n\n                    @staticmethod\n                    def "
                + "get_dict(values: "
                + "cref[dict[int64, callable[[int64], int64]]]) "
                + "-> cref[dict[int64, callable[[int64], "
                + ""
                + "int64]]]:\n                        return values\n\n                def "
                + "run(t: type[Factory]) -> int64:\n                    funcs = [add20]\n "
                + "                   mapping = {1: add1}\n     "
                + "               return t.get_list(ref(funcs))()[0](20) "
                + ""
                + ""
                + "+ t.get_dict(cref(mapping))()[1](1)\n\n                def main() -> int64:\n "
                + "                   t: type[Factory] = Impl\n                    return "
                + "run(t)\n                "
            ),
            target=state.type_object_static_ref_container_callable_return_immediate_call_ir_checks,
            detail_name="type_object_static_ref_container_callable_return_immediate_call",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static ref container callable return immediate call guard "
            + f"failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_static_ref_container_callable_return_immediate_call(
            state.tmp_path / "type-object-static-cref-container-callable-return-immediate-call",
            (
                "\n                def add20(x: int64) -> int64:\n                    return "
                + "x + 20\n\n                def add1(x: int64) -> int64:\n              "
                + "      return x + 1\n\n                class Factory:\n                "
                + "    @staticmethod\n                    @interface\n                   "
                + " def get_list(values: cref[list[callable[[int64], "
                + "int64]]]) -> cref[list[callable[[int64], "
                + ""
                + "int64]]]: ...\n\n                    @staticmethod\n                  "
                + "  @interface\n                    def get_dict(values: cref[dict[int64, "
                + "callable[[int64], int64]]]) -> cref[dict[int64, callable[[int64], int64]]]: "
                + "...\n\n                class Impl:\n                    @staticmethod\n "
                + "                   def get_list(values: cref[list[callable[[int64], int64]]]) "
                + "-> cref[list[callable[[int64], int64]]]:\n                        return "
                + "values\n\n                    @staticmethod\n                    def "
                + "get_dict(values: "
                + "cref[dict[int64, callable[[int64], int64]]]) "
                + "-> cref[dict[int64, callable[[int64], "
                + ""
                + "int64]]]:\n                        return values\n\n                def "
                + "run(t: type[Factory]) -> int64:\n                    funcs = [add20]\n "
                + "                   mapping = {1: add1}\n     "
                + "               return t.get_list(cref(funcs))()[0](20) "
                + ""
                + ""
                + "+ t.get_dict(cref(mapping))()[1](1)\n\n                def main() -> int64:\n "
                + "                   t: type[Factory] = Impl\n                    return "
                + "run(t)\n                "
            ),
            target=state.type_object_static_cref_container_callable_return_immediate_call_ir_checks,
            detail_name="type_object_static_cref_container_callable_return_immediate_call",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object static cref container callable return immediate call guard "
            + f"failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_constructor_callable_param(
            state.tmp_path / "type-object-constructor-callable-param",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Speaker:\n                    @interface\n "
                + "                   def speak(self) -> int64: ...\n\n                class "
                + "Dog:\n                    f: callable[[int64], int64]\n\n             "
                + "       def __init__(self, f: callable[[int64], int64]):\n             "
                + "           self.f = f\n\n                    def speak(self) -> int64:\n "
                + "                       return self.f(41)\n\n                def make(t: "
                + "type[Speaker]) -> variant[Dog]:\n                    return t(inc)\n\n "
                + "               def main() -> int64:\n                    t: type[Speaker] "
                + "= Dog\n                    value = make(t)\n "
                + "                   if isinstance(value, "
                + ""
                + "Dog):\n                        return value.speak()\n                 "
                + "   return 0\n                "
            ),
            target=state.type_object_constructor_callable_param_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object constructor callable param guard failed: " + f"{type(exc).__name__}: {exc}"
        )
