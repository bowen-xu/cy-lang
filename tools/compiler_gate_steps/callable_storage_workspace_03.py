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
    check_type_object_constructor_callable_param: Callable[..., None]
    type_object_constructor_ref_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_cref_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_tuple_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_list_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_dict_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_array_callable_param_ir_checks: dict[str, bool]


def run(state: _CallableStorageWorkspaceState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    try:
        state.check_type_object_constructor_callable_param(
            state.tmp_path / "type-object-constructor-ref-callable-param",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Speaker:\n                    @interface\n "
                + "                   def speak(self) -> int64: ...\n\n                class "
                + "Dog:\n                    slot: ref[callable[[int64], int64]]\n\n     "
                + "               def __init__(self, slot: ref[callable[[int64], int64]]):\n "
                + "                       self.slot = slot\n\n                    "
                + "def get_slot(self) "
                + "-> ref[callable[[int64], int64]]:\n                        return self.slot\n\n "
                + "                   def speak(self) -> int64:\n                        "
                + "return self.get_slot()()(41)\n\n                def make(t: type[Speaker]) "
                + "-> int64:\n                    f: callable[[int64], int64] = inc\n    "
                + "                value = t(ref(f))\n                    if isinstance(value, "
                + "Dog):\n                        return value.speak()\n                 "
                + "   return 0\n\n                def main() -> int64:\n                 "
                + "   t: type[Speaker] = Dog\n                    return make(t)\n       "
                + "         "
            ),
            target=state.type_object_constructor_ref_callable_param_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object constructor ref callable param guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_constructor_callable_param(
            state.tmp_path / "type-object-constructor-cref-callable-param",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Speaker:\n                    @interface\n "
                + "                   def speak(self) -> int64: ...\n\n                class "
                + "Dog:\n                    slot: cref[callable[[int64], int64]]\n\n    "
                + "                def __init__(self, slot: cref[callable[[int64], int64]]):\n "
                + "                       self.slot = slot\n\n                    "
                + "def get_slot(self) "
                + "-> cref[callable[[int64], int64]]:\n                        return "
                + "self.slot\n\n "
                + "                   def speak(self) -> int64:\n                        "
                + "return self.get_slot()()(41)\n\n                def make(t: type[Speaker]) "
                + "-> int64:\n                    f: callable[[int64], int64] = inc\n    "
                + "                value = t(cref(f))\n                    if isinstance(value, "
                + "Dog):\n                        return value.speak()\n                 "
                + "   return 0\n\n                def main() -> int64:\n                 "
                + "   t: type[Speaker] = Dog\n                    return make(t)\n       "
                + "         "
            ),
            target=state.type_object_constructor_cref_callable_param_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object constructor cref callable param guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_constructor_callable_param(
            state.tmp_path / "type-object-constructor-tuple-callable-param",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Speaker:\n                    @interface\n "
                + "                   def speak(self) -> int64: ...\n\n                class "
                + "Dog:\n                    funcs: tuple[callable[[int64], int64]]\n\n  "
                + "                  def __init__(self, funcs: tuple[callable[[int64], int64]]):\n "
                + "                       self.funcs = funcs\n\n                    "
                + "def speak(self) "
                + "-> int64:\n                        return self.funcs[0](41)\n\n       "
                + "         def make(t: type[Speaker]) -> variant[Dog]:\n                "
                + "    return t((inc,))\n\n                def main() -> int64:\n        "
                + "            t: type[Speaker] = Dog\n                    value = make(t)\n "
                + "                   if isinstance(value, Dog):\n                       "
                + " return value.speak()\n                    return 0\n                "
            ),
            target=state.type_object_constructor_tuple_callable_param_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"type-object constructor tuple callable param guard failed: {type(exc).__name__}: "
            + f"{exc}"
        )
    try:
        state.check_type_object_constructor_callable_param(
            state.tmp_path / "type-object-constructor-list-callable-param",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Speaker:\n                    @interface\n "
                + "                   def speak(self) -> int64: ...\n\n                class "
                + "Dog:\n                    funcs: list[callable[[int64], int64]]\n\n   "
                + "                 def __init__(self, funcs: list[callable[[int64], int64]]):\n "
                + "                       self.funcs = funcs\n\n                    "
                + "def speak(self) "
                + "-> int64:\n                        return self.funcs[0](41)\n\n       "
                + "         def make(t: type[Speaker]) -> variant[Dog]:\n                "
                + "    funcs: list[callable[[int64], int64]] = [inc]\n                   "
                + " return t(funcs)\n\n                def main() -> int64:\n            "
                + "        t: type[Speaker] = Dog\n                    value = make(t)\n "
                + "                   if isinstance(value, Dog):\n                       "
                + " return value.speak()\n                    return 0\n                "
            ),
            target=state.type_object_constructor_list_callable_param_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object constructor list callable param guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_constructor_callable_param(
            state.tmp_path / "type-object-constructor-dict-callable-param",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Speaker:\n                    @interface\n "
                + "                   def speak(self) -> int64: ...\n\n                class "
                + "Dog:\n                    funcs: dict[int64, callable[[int64], int64]]\n\n "
                + "                   def __init__(self, funcs: dict[int64, callable[[int64], "
                + "int64]]):\n                        self.funcs = funcs\n\n             "
                + "       def speak(self) -> int64:\n           "
                + "             return self.funcs[1](41)\n\n "
                + ""
                + "               def make(t: type[Speaker]) -> variant[Dog]:\n          "
                + "          funcs: dict[int64, callable[[int64], int64]] = {1: inc}\n   "
                + "                 return t(funcs)\n\n                def main() -> int64:\n "
                + "                   t: type[Speaker] = Dog\n                    value = "
                + "make(t)\n                    if isinstance(value, Dog):\n             "
                + "           return value.speak()\n                    return 0\n       "
                + "         "
            ),
            target=state.type_object_constructor_dict_callable_param_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "type-object constructor dict callable param guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_constructor_callable_param(
            state.tmp_path / "type-object-constructor-array-callable-param",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class Speaker:\n                    @interface\n "
                + "                   def speak(self) -> int64: ...\n\n                class "
                + "Dog:\n                    funcs: array[callable[[int64], int64], 1]\n\n "
                + "                   def __init__(self, funcs: array[callable[[int64], int64], "
                + "1]):\n                        self.funcs = funcs\n\n                  "
                + "  def speak(self) -> int64:\n                        return "
                + "self.funcs[0](41)\n\n "
                + "               def make(t: type[Speaker]) -> variant[Dog]:\n          "
                + "          funcs: array[callable[[int64], int64], 1] = array[callable[[int64], "
                + "int64], 1]([inc])\n                    return t(funcs)\n\n            "
                + "    def main() -> int64:\n                    t: type[Speaker] = Dog\n "
                + "                   value = make(t)\n                    if isinstance(value, "
                + "Dog):\n                        return value.speak()\n                 "
                + "   return 0\n                "
            ),
            target=state.type_object_constructor_array_callable_param_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"type-object constructor array callable param guard failed: {type(exc).__name__}: "
            + f"{exc}"
        )
