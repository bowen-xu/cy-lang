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
    check_type_object_constructor_cref_array_callable_param: Callable[..., None]
    check_type_object_constructor_ref_container_callable_param: Callable[..., None]
    check_top_level_callable_return_immediate_call: Callable[..., None]
    type_object_constructor_ref_array_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_cref_array_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_ref_container_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_cref_container_callable_param_ir_checks: dict[str, bool]
    vref_dynamic_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_callable_return_immediate_call_ir_checks: dict[str, bool]


def run(state: _CallableStorageWorkspaceState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    try:
        state.check_type_object_constructor_cref_array_callable_param(
            state.tmp_path / "type-object-constructor-ref-array-callable-param",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Speaker:\n                    @interface\n "
                + "                   def speak(self) -> int64: ...\n\n                class "
                + "Dog:\n                    values: ref[array[tuple[callable[[int64], int64]"
                + "], 1]]\n\n                    def __init__(self, values: ref[array[tuple[c"
                + "allable[[int64], int64]], 1]]):\n                        self.values = val"
                + "ues\n\n                    def get_values(self) -> ref[array[tuple[callabl"
                + "e[[int64], int64]], 1]]:\n                        return self.values\n\n  "
                + "                  def speak(self) -> int64:\n                        value"
                + "s = self.get_values()\n                        return values()[0][0](41)\n"
                + "\n                def make_and_speak(t: type[Speaker]) -> int64:\n        "
                + "            values: array[tuple[callable[[int64], int64]], 1] = array[tupl"
                + "e[callable[[int64], int64]], 1]([(inc,)])\n                    value = t(r"
                + "ef(values))\n                    if isinstance(value, Dog):\n             "
                + "           return value.speak()\n                    return 0\n\n         "
                + "       def main() -> int64:\n                    t: type[Speaker] = Dog\n "
                + "                   return make_and_speak(t)\n                "
            ),
            target=state.type_object_constructor_ref_array_callable_param_ir_checks,
            detail_name="type_object_constructor_ref_array_callable_param",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object constructor ref array callable param guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_constructor_cref_array_callable_param(
            state.tmp_path / "type-object-constructor-cref-array-callable-param",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Speaker:\n                    @interface\n "
                + "                   def speak(self) -> int64: ...\n\n                class "
                + "Dog:\n                    values: cref[array[tuple[callable[[int64], int64"
                + "]], 1]]\n\n                    def __init__(self, values: cref[array[tuple"
                + "[callable[[int64], int64]], 1]]):\n                        self.values = v"
                + "alues\n\n                    def get_values(self) -> cref[array[tuple[call"
                + "able[[int64], int64]], 1]]:\n                        return self.values\n"
                + "\n                    def speak(self) -> int64:\n                        v"
                + "alues = self.get_values()\n                        return values()[0][0](4"
                + "1)\n\n                def make_and_speak(t: type[Speaker]) -> int64:\n    "
                + "                values: array[tuple[callable[[int64], int64]], 1] = array["
                + "tuple[callable[[int64], int64]], 1]([(inc,)])\n                    value ="
                + " t(values)\n                    if isinstance(value, Dog):\n              "
                + "          return value.speak()\n                    return 0\n\n          "
                + "      def main() -> int64:\n                    t: type[Speaker] = Dog\n  "
                + "                  return make_and_speak(t)\n                "
            ),
            target=state.type_object_constructor_cref_array_callable_param_ir_checks,
            detail_name="type_object_constructor_cref_array_callable_param",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object constructor cref array callable param guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_constructor_ref_container_callable_param(
            state.tmp_path / "type-object-constructor-ref-container-callable-param",
            (
                "\n                def add20(x: int64) -> int64:\n                    retur"
                + "n x + 20\n\n                def add1(x: int64) -> int64:\n                "
                + "    return x + 1\n\n                class Speaker:\n                    @i"
                + "nterface\n                    def speak(self) -> int64: ...\n\n           "
                + "     class Dog:\n                    funcs: ref[list[callable[[int64], int"
                + "64]]]\n                    mapping: cref[dict[int64, callable[[int64], int"
                + "64]]]\n\n                    def __init__(self, funcs: ref[list[callable[["
                + "int64], int64]]], mapping: cref[dict[int64, callable[[int64], int64]]]):\n"
                + "                        self.funcs = funcs\n                        self.m"
                + "apping = mapping\n\n                    def get_funcs(self) -> ref[list[ca"
                + "llable[[int64], int64]]]:\n                        return self.funcs\n\n  "
                + "                  @const\n                    def get_mapping(self) -> cre"
                + "f[dict[int64, callable[[int64], int64]]]:\n                        return "
                + "self.mapping\n\n                    def speak(self) -> int64:\n           "
                + "             funcs = self.get_funcs()\n                        mapping = s"
                + "elf.get_mapping()\n                        return funcs()[0](20) + mapping"
                + "()[1](1)\n\n                def make_and_speak(t: type[Speaker]) -> int64:"
                + "\n                    funcs = [add20]\n                    mapping = {1: a"
                + "dd1}\n                    value = t(ref(funcs), cref(mapping))\n          "
                + "          if isinstance(value, Dog):\n                        return value"
                + ".speak()\n                    return 0\n\n                def main() -> in"
                + "t64:\n                    t: type[Speaker] = Dog\n                    retu"
                + "rn make_and_speak(t)\n                "
            ),
            target=state.type_object_constructor_ref_container_callable_param_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object constructor ref container callable param guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_constructor_ref_container_callable_param(
            state.tmp_path / "type-object-constructor-cref-container-callable-param",
            (
                "\n                def add20(x: int64) -> int64:\n                    retur"
                + "n x + 20\n\n                def add1(x: int64) -> int64:\n                "
                + "    return x + 1\n\n                class Speaker:\n                    @i"
                + "nterface\n                    def speak(self) -> int64: ...\n\n           "
                + "     class Dog:\n                    funcs: cref[list[callable[[int64], in"
                + "t64]]]\n                    mapping: ref[dict[int64, callable[[int64], int"
                + "64]]]\n\n                    def __init__(self, funcs: cref[list[callable["
                + "[int64], int64]]], mapping: ref[dict[int64, callable[[int64], int64]]]):\n"
                + "                        self.funcs = funcs\n                        self.m"
                + "apping = mapping\n\n                    @const\n                    def ge"
                + "t_funcs(self) -> cref[list[callable[[int64], int64]]]:\n                  "
                + "      return self.funcs\n\n                    def get_mapping(self) -> re"
                + "f[dict[int64, callable[[int64], int64]]]:\n                        return "
                + "self.mapping\n\n                    def speak(self) -> int64:\n           "
                + "             funcs = self.get_funcs()\n                        mapping = s"
                + "elf.get_mapping()\n                        return funcs()[0](20) + mapping"
                + "()[1](1)\n\n                def make_and_speak(t: type[Speaker]) -> int64:"
                + "\n                    funcs = [add20]\n                    mapping = {1: a"
                + "dd1}\n                    value = t(cref(funcs), ref(mapping))\n          "
                + "          if isinstance(value, Dog):\n                        return value"
                + ".speak()\n                    return 0\n\n                def main() -> in"
                + "t64:\n                    t: type[Speaker] = Dog\n                    retu"
                + "rn make_and_speak(t)\n                "
            ),
            target=state.type_object_constructor_cref_container_callable_param_ir_checks,
            detail_name="type_object_constructor_cref_container_callable_param",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object constructor cref container callable param guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Provider:\n                    @interface\n"
                + "                    def make(self) -> callable[[int64], int64]: ...\n\n   "
                + "             class Impl:\n                    def __init__(self):\n       "
                + "                 pass\n\n                    def make(self) -> callable[[i"
                + "nt64], int64]:\n                        return inc\n\n                def "
                + "run(p: vref[Provider]) -> int64:\n                    return p.make()(41)"
                + "\n\n                def main() -> int64:\n                    impl = Impl("
                + ")\n                    return run(vref[Provider](impl))\n                "
            ),
            callable_arg=41,
            target=state.vref_dynamic_callable_return_immediate_call_ir_checks,
            dispatch_kind="vref_dynamic",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-ref-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Provider:\n                    @interface\n"
                + "                    def get(self) -> ref[callable[[int64], int64]]: ...\n"
                + "\n                class Impl:\n                    f: callable[[int64], in"
                + "t64]\n\n                    def __init__(self):\n                        s"
                + "elf.f = inc\n\n                    def get(self) -> ref[callable[[int64], "
                + "int64]]:\n                        return ref(self.f)\n\n                de"
                + "f run(p: vref[Provider]) -> int64:\n                    return p.get()()(4"
                + "1)\n\n                def main() -> int64:\n                    impl = Imp"
                + "l()\n                    return run(vref[Provider](impl))\n               "
                + " "
            ),
            callable_arg=41,
            target=state.vref_dynamic_ref_callable_return_immediate_call_ir_checks,
            dispatch_kind="vref_dynamic",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic ref callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
